"""Live Activity Dashboard server — loopback-only FastAPI + WebSocket (127.0.0.1:8088).

Streams real events from DevEventBus, live CPU/RAM/IDE/server telemetry, 8-agent
status, interactive Pause/Resume/Stop/Mode controls, and real Checkpoint Diff +
Restore endpoints. Zero fake data.
"""

from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path
from typing import Any

from core.checkpoint_manager import CHECKPOINT_MANAGER
from core.dev_event_bus import EVENT_BUS
from core.ide_adapters import IDEIntegrationManager
from core.multi_agent_orchestrator import ORCHESTRATOR
from core.runtime_paths import BASE_DIR
from core.security_manager import SecurityManager
from core.terminal_manager import TERMINAL_MANAGER

try:
    from fastapi import Request as _FastAPIRequest
except ImportError:
    _FastAPIRequest = Any  # type: ignore

STATIC_HTML = BASE_DIR / "dashboard" / "static" / "activity.html"
DEFAULT_PORT = 8088

_IDE = IDEIntegrationManager(EVENT_BUS)
_SEC = SecurityManager()


def build_state_payload() -> dict[str, Any]:
    import psutil
    return {
        "bus": EVENT_BUS.snapshot(),
        "orchestrator": ORCHESTRATOR.snapshot(),
        "ides": _IDE.status_all(),
        "servers": TERMINAL_MANAGER.list_servers(),
        "terminal_history": TERMINAL_MANAGER.history(20),
        "checkpoints": CHECKPOINT_MANAGER.list_checkpoints(20),
        "system": {
            "cpu_percent": psutil.cpu_percent(interval=None),
            **_SEC.resource_budget(),
        },
    }


def create_app():
    from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
    from fastapi.responses import HTMLResponse, JSONResponse
    from pydantic import BaseModel

    app = FastAPI(title="SUKUNA Live Activity Dashboard", docs_url=None, redoc_url=None)

    class ModeReq(BaseModel):
        mode: str

    class RestoreReq(BaseModel):
        rel_file: str | None = None
        force: bool = False

    @app.get("/", response_class=HTMLResponse)
    async def index():
        if STATIC_HTML.exists():
            return HTMLResponse(STATIC_HTML.read_text(encoding="utf-8"))
        return HTMLResponse("<h1>SUKUNA Activity Dashboard HTML missing</h1>", status_code=500)

    @app.get("/api/state")
    async def api_state():
        return JSONResponse(build_state_payload())

    @app.get("/api/checkpoints")
    async def api_checkpoints(q: str = ""):
        return JSONResponse({"checkpoints": CHECKPOINT_MANAGER.list_checkpoints(40, query=q)})

    @app.get("/api/checkpoints/{cid}/diff")
    async def api_diff(cid: str, file: str | None = None):
        res = CHECKPOINT_MANAGER.diff_checkpoint(cid, rel_file=file)
        if not res.get("ok"):
            raise HTTPException(status_code=404, detail=res.get("error", "Not found"))
        return JSONResponse(res)

    @app.post("/api/checkpoints/{cid}/restore")
    async def api_restore(cid: str, body: RestoreReq):
        res = CHECKPOINT_MANAGER.restore_checkpoint(cid, rel_file=body.rel_file, force=body.force)
        return JSONResponse(res, status_code=200 if res.get("ok") else 409)

    @app.post("/api/agents/pause")
    async def api_pause():
        ORCHESTRATOR.pause()
        return {"ok": True, "paused": True}

    @app.post("/api/agents/resume")
    async def api_resume():
        ORCHESTRATOR.resume()
        return {"ok": True, "paused": False}

    @app.post("/api/agents/stop")
    async def api_stop():
        ORCHESTRATOR.stop_all()
        return {"ok": True, "stopped": True}

    @app.post("/api/agents/mode")
    async def api_mode(body: ModeReq):
        try:
            m = ORCHESTRATOR.set_mode(body.mode)
            return {"ok": True, "mode": m}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/telephony/incoming")
    async def api_telephony_incoming(request: _FastAPIRequest):
        import os
        from fastapi.responses import Response
        from actions.telephony_manager import handle_incoming_caller, verify_twilio_signature

        form = await request.form()
        params = {str(k): str(v) for k, v in form.items()}
        auth_tok = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
        if auth_tok:
            sig = request.headers.get("X-Twilio-Signature", "")
            public_url = os.environ.get("TWILIO_WEBHOOK_URL", str(request.url)).strip()
            if not verify_twilio_signature(public_url, params, sig, auth_tok):
                raise HTTPException(status_code=403, detail="Invalid Twilio signature")
        twiml = handle_incoming_caller(params.get("From", ""), interactive=True)
        return Response(content=twiml, media_type="application/xml")

    @app.post("/api/telephony/command")
    async def api_telephony_command(request: _FastAPIRequest):
        import os
        from fastapi.responses import Response
        from actions.telephony_manager import handle_voice_command, verify_twilio_signature

        form = await request.form()
        params = {str(k): str(v) for k, v in form.items()}
        auth_tok = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
        if auth_tok:
            sig = request.headers.get("X-Twilio-Signature", "")
            public_url = os.environ.get("TWILIO_WEBHOOK_URL", str(request.url)).strip()
            if not verify_twilio_signature(public_url, params, sig, auth_tok):
                # Allow Twilio POST to /command derived from base webhook URL
                alt_url = str(request.url)
                if public_url.endswith("/api/telephony/incoming"):
                    alt_url = public_url.rsplit("/api/telephony/incoming", 1)[0] + "/api/telephony/command"
                if not verify_twilio_signature(alt_url, params, sig, auth_tok):
                    raise HTTPException(status_code=403, detail="Invalid Twilio signature")
        twiml = handle_voice_command(params.get("From", ""), params.get("SpeechResult", ""))
        return Response(content=twiml, media_type="application/xml")

    @app.websocket("/ws/activity")
    async def ws_activity(ws: WebSocket):
        await ws.accept()
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)

        def _on_evt(evt: dict[str, Any]) -> None:
            def _push():
                try:
                    queue.put_nowait({"type": "event", "event": evt})
                except asyncio.QueueFull:
                    pass
            loop.call_soon_threadsafe(_push)

        EVENT_BUS.subscribe(_on_evt)
        try:
            await ws.send_json({"type": "snapshot", "data": build_state_payload()})
            while True:
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=2.0)
                    await ws.send_json(msg)
                except asyncio.TimeoutError:
                    await ws.send_json({"type": "heartbeat", "data": build_state_payload()})
        except WebSocketDisconnect:
            pass
        except Exception:
            pass
        finally:
            EVENT_BUS.unsubscribe(_on_evt)

    return app


class DashboardController:
    """Runs the Live Activity Dashboard cleanly in a background daemon thread."""

    def __init__(self, port: int = DEFAULT_PORT):
        self.port = int(port)
        self._server = None
        self._thread: threading.Thread | None = None
        self._running = False

    def start(self) -> dict[str, Any]:
        if self._running:
            return {"ok": True, "already_running": True, "url": f"http://127.0.0.1:{self.port}"}
        import uvicorn

        app = create_app()
        cfg = uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="warning")
        server = uvicorn.Server(cfg)
        self._server = server
        self._running = True

        def _serve():
            try:
                server.run()
            finally:
                self._running = False

        self._thread = threading.Thread(target=_serve, name="sukuna-dev-dashboard", daemon=True)
        self._thread.start()
        return {"ok": True, "url": f"http://127.0.0.1:{self.port}", "port": self.port}

    def stop(self) -> dict[str, Any]:
        if self._server is not None:
            self._server.should_exit = True
        self._running = False
        return {"ok": True}

    def status(self) -> dict[str, Any]:
        return {"running": self._running, "url": f"http://127.0.0.1:{self.port}", "port": self.port}


DASHBOARD = DashboardController()
