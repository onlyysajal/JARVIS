"""Authenticated localhost IPC bus for SUKUNA service <-> UI <-> launcher.

Security model:
  • Binds strictly to 127.0.0.1 on an ephemeral port (never exposed to LAN).
  • Every request must present the random per-session bearer token written to
    runtime/ipc.json (or a custom ipc_file path in tests).
  • Strictly allowlists safe lifecycle commands — NEVER accepts shell commands.
"""

from __future__ import annotations

import hmac
import json
import secrets
import socket
import threading
from pathlib import Path
from typing import Any, Callable

from core.runtime_paths import IPC_FILE

ALLOWED_COMMANDS = frozenset({
    "ping",
    "status",
    "show_ui",
    "hide_ui",
    "wake",
    "sleep",
    "mute_toggle",
    "restart_ui",
    "shutdown_all",
})


class IPCServer:
    """Lightweight threaded JSON-line server over loopback TCP."""

    def __init__(
        self,
        handler: Callable[[str, dict[str, Any]], dict[str, Any]],
        ipc_file: Path | None = None,
    ):
        self._handler = handler
        self._ipc_file = Path(ipc_file or IPC_FILE)
        self._token = secrets.token_hex(24)
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._running = False
        self.port: int = 0

    def start(self) -> int:
        if self._running:
            return self.port
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 0))
        sock.listen(16)
        sock.settimeout(0.5)
        self._sock = sock
        self.port = int(sock.getsockname()[1])
        self._running = True

        self._ipc_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._ipc_file.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps({"host": "127.0.0.1", "port": self.port, "token": self._token}),
            encoding="utf-8",
        )
        tmp.replace(self._ipc_file)

        self._thread = threading.Thread(target=self._accept_loop, name="sukuna-ipc", daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        self._running = False
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._ipc_file.exists():
            try:
                data = json.loads(self._ipc_file.read_text(encoding="utf-8"))
                if data.get("token") == self._token:
                    self._ipc_file.unlink()
            except Exception:
                pass

    def _accept_loop(self) -> None:
        assert self._sock is not None
        while self._running:
            try:
                conn, _addr = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            t = threading.Thread(target=self._serve_client, args=(conn,), daemon=True)
            t.start()

    def _serve_client(self, conn: socket.socket) -> None:
        try:
            conn.settimeout(3.0)
            chunks: list[bytes] = []
            while True:
                data = conn.recv(4096)
                if not data:
                    break
                chunks.append(data)
                if b"\n" in data or sum(len(c) for c in chunks) > 32768:
                    break
            raw = b"".join(chunks).split(b"\n", 1)[0].decode("utf-8", errors="replace").strip()
            if not raw:
                self._send(conn, {"ok": False, "error": "empty_request"})
                return
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                self._send(conn, {"ok": False, "error": "invalid_json"})
                return
            if not isinstance(msg, dict):
                self._send(conn, {"ok": False, "error": "invalid_payload"})
                return

            token = str(msg.get("token", ""))
            if not token or not hmac.compare_digest(token, self._token):
                self._send(conn, {"ok": False, "error": "unauthorized"})
                return

            cmd = str(msg.get("command", "")).strip().lower()
            if cmd not in ALLOWED_COMMANDS:
                self._send(conn, {"ok": False, "error": f"disallowed_command:{cmd}"})
                return

            payload = msg.get("payload")
            if not isinstance(payload, dict):
                payload = {}
            try:
                resp = self._handler(cmd, payload)
                if not isinstance(resp, dict):
                    resp = {"ok": True, "result": resp}
                resp.setdefault("ok", True)
            except Exception as exc:
                resp = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            self._send(conn, resp)
        finally:
            try:
                conn.close()
            except OSError:
                pass

    @staticmethod
    def _send(conn: socket.socket, payload: dict[str, Any]) -> None:
        try:
            conn.sendall((json.dumps(payload) + "\n").encode("utf-8"))
        except OSError:
            pass


def read_ipc_endpoint(ipc_file: Path | None = None) -> dict[str, Any] | None:
    target = Path(ipc_file or IPC_FILE)
    if not target.exists():
        return None
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("port") and data.get("token"):
            return data
    except Exception:
        return None
    return None


def send_ipc(
    command: str,
    payload: dict[str, Any] | None = None,
    *,
    timeout: float = 2.0,
    ipc_file: Path | None = None,
) -> dict[str, Any]:
    """Send an allowlisted authenticated command to the running SUKUNA service."""
    cmd = str(command or "").strip().lower()
    if cmd not in ALLOWED_COMMANDS:
        return {"ok": False, "error": f"disallowed_command:{cmd}"}
    ep = read_ipc_endpoint(ipc_file)
    if not ep:
        return {"ok": False, "error": "service_not_running"}

    req = {
        "token": ep["token"],
        "command": cmd,
        "payload": payload or {},
    }
    try:
        with socket.create_connection((ep.get("host", "127.0.0.1"), int(ep["port"])), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall((json.dumps(req) + "\n").encode("utf-8"))
            buf = b""
            while b"\n" not in buf and len(buf) < 65536:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                buf += chunk
        if not buf:
            return {"ok": False, "error": "empty_response"}
        return json.loads(buf.split(b"\n", 1)[0].decode("utf-8", errors="replace"))
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    except json.JSONDecodeError:
        return {"ok": False, "error": "invalid_response"}
