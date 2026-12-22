"""Async-friendly HTTP retry, timeout, and bounded local fallback cache."""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from pathlib import Path

import requests


class NetworkResilience:
    def __init__(self, cache_path: Path | None = None, max_entries: int = 100):
        self.cache_path = cache_path
        self.max_entries = max_entries
        self._cache: dict[str, tuple[float, object]] = {}
        if cache_path and cache_path.exists():
            try:
                raw = json.loads(cache_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self._cache = {key: (float(value["time"]), value["value"])
                                    for key, value in raw.items()
                                    if isinstance(value, dict)}
            except Exception:
                self._cache = {}

    def _save(self) -> None:
        if not self.cache_path:
            return
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            entries = list(self._cache.items())[-self.max_entries:]
            raw = {key: {"time": timestamp, "value": value}
                   for key, (timestamp, value) in entries}
            self.cache_path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def _key(self, url: str, params: dict | None) -> str:
        return hashlib.sha256(
            json.dumps({"url": url, "params": params or {}}, sort_keys=True).encode("utf-8")
        ).hexdigest()

    def get(self, url: str, params: dict | None = None, timeout: float = 8.0,
            retries: int = 2, cache_ttl: float = 900.0,
            fallback=None):
        key = self._key(url, params)
        try:
            for attempt in range(retries + 1):
                try:
                    response = requests.get(url, params=params, timeout=timeout)
                    response.raise_for_status()
                    value = response.json() if "json" in response.headers.get("content-type", "").lower() else response.text
                    self._cache[key] = (time.time(), value)
                    self._save()
                    return value
                except requests.RequestException:
                    if attempt < retries:
                        time.sleep(0.25 * (attempt + 1))
        except Exception:
            pass
        cached = self._cache.get(key)
        if cached and time.time() - cached[0] <= cache_ttl:
            return cached[1]
        return fallback

    async def async_get(self, *args, **kwargs):
        return await asyncio.to_thread(self.get, *args, **kwargs)
