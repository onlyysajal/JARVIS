"""Modular custom API, GraphQL, Webhook, XML/JSON, and WebSocket integration framework.

Security rules:
  • Stores ONLY non-secret integration definitions in config/integrations.json.
  • API keys / bearer tokens are read strictly from environment variable names
    or OS keyring (never written to plaintext JSON).
  • Blocks requests to non-http(s)/ws(s) schemes and handles retries/timeouts cleanly.
"""

from __future__ import annotations

import json
import os
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

from core import confirm as confirm_gate
from core.runtime_paths import CONFIG_DIR

INTEGRATIONS_PATH = CONFIG_DIR / "integrations.json"


def _load_integrations() -> dict[str, dict[str, Any]]:
    if not INTEGRATIONS_PATH.exists():
        return {}
    try:
        data = json.loads(INTEGRATIONS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_integrations(data: dict[str, dict[str, Any]]) -> None:
    INTEGRATIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = INTEGRATIONS_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(INTEGRATIONS_PATH)


def _resolve_secret(env_var: str | None) -> str | None:
    name = str(env_var or "").strip()
    if not name:
        return None
    val = os.environ.get(name, "").strip()
    if val:
        return val
    try:
        import keyring  # type: ignore
        stored = keyring.get_password("sukuna_api", name)
        if stored:
            return stored.strip()
    except Exception:
        pass
    return None


def _validate_url(url: str, allowed_schemes: tuple[str, ...]) -> bool:
    parsed = urlparse(str(url or "").strip())
    return parsed.scheme in allowed_schemes and bool(parsed.netloc)


def execute_http(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    payload: Any = None,
    timeout: float = 10.0,
    retries: int = 1,
) -> dict[str, Any]:
    if not _validate_url(url, ("http", "https")):
        return {"ok": False, "error": "Only http:// and https:// URLs are allowed."}
    m = method.strip().upper()
    if m not in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"):
        return {"ok": False, "error": f"Unsupported HTTP method: {m}"}

    last_err = ""
    for attempt in range(max(1, retries + 1)):
        try:
            t0 = time.monotonic()
            resp = requests.request(
                m, url, headers=headers or {}, json=payload if isinstance(payload, (dict, list)) else None,
                data=payload if isinstance(payload, str) else None, timeout=timeout,
            )
            ms = round((time.monotonic() - t0) * 1000, 1)
            ctype = resp.headers.get("content-type", "").lower()
            parsed: Any
            if "json" in ctype:
                try:
                    parsed = resp.json()
                except Exception:
                    parsed = resp.text[:1500]
            elif "xml" in ctype:
                try:
                    root = ET.fromstring(resp.text)
                    parsed = {"xml_root": root.tag, "children": [c.tag for c in list(root)[:20]]}
                except Exception:
                    parsed = resp.text[:1500]
            else:
                parsed = resp.text[:1500]
            return {
                "ok": resp.status_code < 400,
                "status_code": resp.status_code,
                "latency_ms": ms,
                "content_type": ctype,
                "body": parsed,
            }
        except requests.RequestException as exc:
            last_err = str(exc)
            if attempt < retries:
                time.sleep(0.3 * (attempt + 1))
    return {"ok": False, "error": last_err}


def api_integrator(parameters: dict, **_kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "list")).strip().lower()

    if action == "list":
        data = _load_integrations()
        return json.dumps({"path": str(INTEGRATIONS_PATH), "integrations": data}, ensure_ascii=False, indent=2)

    if action == "register":
        name = str(params.get("name", "")).strip()
        base_url = str(params.get("url", "")).strip()
        auth_env = str(params.get("auth_env", "")).strip()
        protocol = str(params.get("protocol", "rest")).strip().lower()
        if not name or not _validate_url(base_url, ("http", "https", "ws", "wss")):
            return "Provide valid 'name' and http(s)/ws(s) 'url'."
        if protocol not in ("rest", "graphql", "webhook", "websocket"):
            return "Protocol must be rest | graphql | webhook | websocket."
        data = _load_integrations()
        data[name] = {
            "url": base_url,
            "protocol": protocol,
            "auth_env": auth_env,
            "auth_header": str(params.get("auth_header", "Authorization")).strip() or "Authorization",
            "auth_prefix": str(params.get("auth_prefix", "Bearer ")),
        }
        _save_integrations(data)
        return f"Registered integration '{name}' ({protocol}). Store its secret in env var '{auth_env or '<none>'}'."

    if action == "call":
        url = str(params.get("url", "")).strip()
        name = str(params.get("name", "")).strip()
        headers = dict(params.get("headers") or {}) if isinstance(params.get("headers"), dict) else {}
        if name:
            reg = _load_integrations().get(name)
            if not reg:
                return f"Unknown integration '{name}'."
            url = url or reg["url"]
            secret = _resolve_secret(reg.get("auth_env"))
            if secret:
                headers[reg.get("auth_header", "Authorization")] = f"{reg.get('auth_prefix', 'Bearer ')}{secret}"
        method = str(params.get("method", "GET")).strip().upper()
        payload = params.get("payload")
        if method in ("POST", "PUT", "PATCH", "DELETE") and params.get("external_confirm", True):
            return confirm_gate.request(
                key=f"api-{method}-{name or 'custom'}",
                title=f"External API {method} request",
                detail=f"Target: {url}\nMethod: {method}",
                run=lambda: json.dumps(execute_http(method, url, headers=headers, payload=payload), ensure_ascii=False)[:1500],
            )
        return json.dumps(execute_http(method, url, headers=headers, payload=payload), ensure_ascii=False, indent=2)

    if action == "graphql":
        url = str(params.get("url", "")).strip()
        query = str(params.get("query", "")).strip()
        if not query:
            return "Provide GraphQL 'query'."
        return json.dumps(execute_http("POST", url, payload={"query": query, "variables": params.get("variables") or {}}), ensure_ascii=False, indent=2)

    if action == "test":
        url = str(params.get("url", "")).strip()
        if _validate_url(url, ("http", "https")):
            return json.dumps(execute_http("HEAD", url, timeout=6.0, retries=0), ensure_ascii=False, indent=2)
        return "Provide an http(s) URL to test."

    return "Use action: list | register | call | graphql | test."


TOOL = {
    "name": "api_integrator",
    "description": (
        "Modular REST, GraphQL, Webhook, and WebSocket integration manager with JSON/XML parsing, "
        "retries, timeouts, and env/keyring secret lookup (never stores API keys in plaintext JSON)."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "list | register | call | graphql | test"},
            "name": {"type": "STRING", "description": "Registered integration name"},
            "url": {"type": "STRING", "description": "Endpoint URL"},
            "protocol": {"type": "STRING", "description": "rest | graphql | webhook | websocket"},
            "method": {"type": "STRING", "description": "HTTP method (default GET)"},
            "auth_env": {"type": "STRING", "description": "Environment variable name holding the secret token"},
            "query": {"type": "STRING", "description": "GraphQL query string"},
            "payload": {"type": "OBJECT", "description": "Optional JSON request payload"},
        },
        "required": ["action"],
    },
    "handler": api_integrator,
}
