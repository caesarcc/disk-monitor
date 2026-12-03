"""Small standard-library Chrome DevTools Protocol collector.

The collector only connects to an endpoint explicitly enabled by the user. It
does not launch Chrome or open a debugging port on its own.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import secrets
import socket
import struct
import time
from typing import Any
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen


@dataclass
class QuotaCollection:
    source: str
    paths: list[Path]
    errors: list[dict[str, Any]]
    cdp_url: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "paths": [str(path) for path in self.paths],
            "errors": self.errors,
            "cdp_url": self.cdp_url,
        }


def collect_quota_reports(
    *,
    cdp_url: str | None,
    fallback_dir: Path,
    explicit_reports: list[Path],
    automatic: bool = True,
) -> QuotaCollection:
    fallback_dir.mkdir(parents=True, exist_ok=True)
    errors: list[dict[str, Any]] = []
    if automatic:
        endpoint = cdp_url or "http://127.0.0.1:9222"
        try:
            html = collect_from_cdp(endpoint)
            timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            captured = fallback_dir / f"quota-internals-{timestamp}.html"
            captured.write_text(html, encoding="utf-8")
            return QuotaCollection("cdp", [captured], errors, endpoint)
        except Exception as error:  # fallback is expected when CDP is unavailable
            errors.append({
                "path": endpoint,
                "operation": "collect_quota_cdp",
                "kind": "unavailable",
                "message": str(error),
            })

    reports = [path for path in explicit_reports if path.exists()]
    if reports:
        return QuotaCollection("manual", reports, errors, cdp_url)
    missing = [path for path in explicit_reports if not path.exists()]
    for path in missing:
        errors.append({
            "path": str(path),
            "operation": "read_quota_report",
            "kind": "not_found",
            "message": "quota report was not found",
        })
    cached = sorted(fallback_dir.glob("*.html"), key=lambda path: path.stat().st_mtime, reverse=True)
    if cached:
        return QuotaCollection("cached/previous", [cached[0]], errors, cdp_url)
    return QuotaCollection("unavailable", [], errors, cdp_url)


def collect_from_cdp(endpoint: str, timeout: float = 3.0) -> str:
    base = endpoint.rstrip("/")
    with urlopen(f"{base}/json/list", timeout=timeout) as response:
        targets = json.loads(response.read().decode("utf-8"))
    target = next(
        (item for item in targets if item.get("type") == "page" and item.get("url") == "chrome://quota-internals"),
        None,
    )
    if target is None:
        target_url = f"{base}/json/new?{quote('chrome://quota-internals', safe=':/') }"
        request = Request(target_url, method="PUT")
        with urlopen(request, timeout=timeout) as response:
            target = json.loads(response.read().decode("utf-8"))
    websocket_url = target.get("webSocketDebuggerUrl")
    if not websocket_url:
        raise RuntimeError("CDP target has no webSocketDebuggerUrl")
    with _WebSocket(websocket_url, timeout=timeout) as websocket:
        websocket.call("Page.enable", {})
        websocket.call("Runtime.enable", {})
        navigation = websocket.call("Page.navigate", {"url": "chrome://quota-internals"})
        if navigation.get("errorText"):
            raise RuntimeError(navigation["errorText"])
        time.sleep(0.4)
        result = websocket.call(
            "Runtime.evaluate",
            {"expression": "document.documentElement.outerHTML", "returnByValue": True},
        )
    value = result.get("result", {}).get("value")
    if not isinstance(value, str) or not value.strip():
        raise RuntimeError("CDP returned an empty quota-internals document")
    return value


class _WebSocket:
    def __init__(self, url: str, timeout: float):
        self.url = url
        self.timeout = timeout
        self.socket: socket.socket | None = None
        self.next_id = 1

    def __enter__(self) -> "_WebSocket":
        parsed = urlparse(self.url)
        if parsed.scheme != "ws":
            raise RuntimeError("only ws:// CDP endpoints are supported")
        port = parsed.port or 80
        self.socket = socket.create_connection((parsed.hostname, port), timeout=self.timeout)
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        key = base64.b64encode(secrets.token_bytes(16)).decode("ascii")
        request = (
            f"GET {path} HTTP/1.1\r\nHost: {parsed.hostname}:{port}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        ).encode("ascii")
        self.socket.sendall(request)
        response = self._read_until(b"\r\n\r\n")
        if not response.startswith(b"HTTP/1.1 101"):
            raise RuntimeError(f"CDP websocket handshake failed: {response[:80]!r}")
        return self

    def __exit__(self, *_args: object) -> None:
        if self.socket is not None:
            try:
                self._send_frame(0x8, b"")
            except OSError:
                pass
            self.socket.close()
            self.socket = None

    def call(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        message_id = self.next_id
        self.next_id += 1
        self._send_frame(0x1, json.dumps({"id": message_id, "method": method, "params": params}).encode("utf-8"))
        while True:
            message = json.loads(self._read_message().decode("utf-8"))
            if message.get("id") != message_id:
                continue
            if "error" in message:
                raise RuntimeError(str(message["error"]))
            return message.get("result", {})

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        if self.socket is None:
            raise RuntimeError("websocket is not connected")
        length = len(payload)
        mask = secrets.token_bytes(4)
        masked = bytes(value ^ mask[index % 4] for index, value in enumerate(payload))
        if length < 126:
            header = struct.pack("!BB", 0x80 | opcode, 0x80 | length)
        elif length < 65536:
            header = struct.pack("!BBH", 0x80 | opcode, 0x80 | 126, length)
        else:
            header = struct.pack("!BBQ", 0x80 | opcode, 0x80 | 127, length)
        self.socket.sendall(header + mask + masked)

    def _read_message(self) -> bytes:
        fragments: list[bytes] = []
        while True:
            first, second = self._read_exact(2)
            opcode = first & 0x0F
            length = second & 0x7F
            masked = bool(second & 0x80)
            if length == 126:
                length = struct.unpack("!H", self._read_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._read_exact(8))[0]
            mask = self._read_exact(4) if masked else None
            payload = self._read_exact(length)
            if mask:
                payload = bytes(value ^ mask[index % 4] for index, value in enumerate(payload))
            if opcode == 0x8:
                raise RuntimeError("CDP websocket closed")
            if opcode == 0x9:
                self._send_frame(0xA, payload)
                continue
            if opcode in (0x1, 0x0):
                fragments.append(payload)
                if first & 0x80:
                    return b"".join(fragments)

    def _read_until(self, marker: bytes) -> bytes:
        data = bytearray()
        while marker not in data:
            data.extend(self._read_exact(1))
        return bytes(data)

    def _read_exact(self, size: int) -> bytes:
        if self.socket is None:
            raise RuntimeError("websocket is not connected")
        data = bytearray()
        while len(data) < size:
            chunk = self.socket.recv(size - len(data))
            if not chunk:
                raise RuntimeError("CDP websocket ended unexpectedly")
            data.extend(chunk)
        return bytes(data)
