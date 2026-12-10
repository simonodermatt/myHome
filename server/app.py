#!/usr/bin/env python3
"""Zero-dependency HTTP server for myHome (sdev local dashboard & health API)."""

from __future__ import annotations

import concurrent.futures
import http.client
import json
import mimetypes
import os
import signal
import socket
import ssl
import sys
import threading
import time
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_PUBLIC_DIR = BASE_DIR / "public"
DEFAULT_CONFIG_PATH = BASE_DIR / "config" / "services.json"

mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("application/javascript; charset=utf-8", ".js")
mimetypes.add_type("text/css; charset=utf-8", ".css")


def load_config(config_path: Path) -> dict[str, Any]:
    """Load and validate services.json."""
    raw = config_path.read_text(encoding="utf-8")
    data = json.loads(raw)

    if not isinstance(data, dict):
        raise ValueError("Config root must be a JSON object")

    server = data.get("server")
    if not isinstance(server, dict) or not server.get("host"):
        raise ValueError("Config requires 'server.host'")

    services = data.get("services")
    if not isinstance(services, list):
        raise ValueError("Config requires 'services' list")

    seen_ids: set[str] = set()
    for idx, svc in enumerate(services):
        if not isinstance(svc, dict):
            raise ValueError(f"Service at index {idx} must be an object")
        for field in ("id", "name", "url", "protocol", "port"):
            if field not in svc or svc[field] in (None, ""):
                raise ValueError(f"Service at index {idx} missing required field '{field}'")
        svc_id = str(svc["id"])
        if svc_id in seen_ids:
            raise ValueError(f"Duplicate service id '{svc_id}'")
        seen_ids.add(svc_id)

    return data


def public_config_payload(config: dict[str, Any]) -> dict[str, Any]:
    """Return client-safe server metadata and service definitions."""
    services = [
        {
            "id": str(svc["id"]),
            "name": str(svc["name"]),
            "description": str(svc.get("description", "")),
            "url": str(svc["url"]),
            "protocol": str(svc["protocol"]),
            "port": int(svc["port"]),
        }
        for svc in config.get("services", [])
    ]
    return {
        "server": {
            "name": str(config["server"].get("name", "sdev")),
            "displayName": str(config["server"].get("displayName", "sDev")),
            "subtitle": str(config["server"].get("subtitle", "Heimserver · sdev")),
            "host": str(config["server"]["host"]),
        },
        "pollIntervalMs": int(config.get("pollIntervalMs", 15000)),
        "services": services,
    }


def check_service(service: dict[str, Any]) -> dict[str, Any]:
    """Perform a single fast local health check for a configured service."""
    svc_id = str(service["id"])
    check_cfg = service.get("check") or {}
    check_type = str(check_cfg.get("type", service.get("protocol", "http"))).lower()
    timeout_sec = max(0.2, min(10.0, float(check_cfg.get("timeoutMs", 1500)) / 1000.0))

    started = time.perf_counter()
    online = False
    http_status: int | None = None
    error: str | None = None

    try:
        if check_type == "tcp":
            host = str(check_cfg.get("host", "127.0.0.1"))
            port = int(check_cfg.get("port", service["port"]))
            with socket.create_connection((host, port), timeout=timeout_sec):
                online = True
        elif check_type in ("http", "https"):
            target_url = str(check_cfg.get("url") or service["url"])
            parsed = urlparse(target_url)
            host = parsed.hostname or "127.0.0.1"
            is_https = parsed.scheme == "https" or check_type == "https"
            port = parsed.port or (443 if is_https else 80)
            path = parsed.path or "/"
            if parsed.query:
                path = f"{path}?{parsed.query}"

            if is_https:
                ctx = ssl.create_default_context()
                if check_cfg.get("insecureSkipVerify", False):
                    ctx.check_hostname = False
                    ctx.verify_mode = ssl.CERT_NONE
                conn: http.client.HTTPConnection = http.client.HTTPSConnection(
                    host, port, timeout=timeout_sec, context=ctx
                )
            else:
                conn = http.client.HTTPConnection(host, port, timeout=timeout_sec)

            try:
                method = str(check_cfg.get("method", "HEAD")).upper()
                if method not in ("HEAD", "GET"):
                    method = "HEAD"
                conn.request(method, path, headers={"User-Agent": "myHome-healthcheck/1.0"})
                resp = conn.getresponse()
                resp.read(4096)
                http_status = resp.status
                # Any 2xx, 3xx, or 401/403 (auth required) means the service is up.
                online = (200 <= resp.status < 400) or resp.status in (401, 403, 405)
                if not online:
                    error = f"HTTP {resp.status}"
            finally:
                conn.close()
        else:
            error = f"Unsupported check type: {check_type}"
    except (OSError, http.client.HTTPException, ssl.SSLError, TimeoutError) as exc:
        online = False
        error = exc.__class__.__name__

    latency_ms = round((time.perf_counter() - started) * 1000)
    result: dict[str, Any] = {
        "id": svc_id,
        "status": "online" if online else "offline",
        "latencyMs": latency_ms,
    }
    if http_status is not None:
        result["httpStatus"] = http_status
    if error is not None:
        result["error"] = error
    return result


def check_all_services(config: dict[str, Any]) -> dict[str, Any]:
    """Run all service health checks in parallel and return aggregated payload."""
    services = config.get("services", [])
    results: dict[str, dict[str, Any]] = {}

    if services:
        max_workers = min(8, len(services))
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(check_service, svc) for svc in services]
            for fut in futures:
                res = fut.result()
                results[res["id"]] = res

    return {
        "server": {
            "name": str(config["server"].get("name", "sdev")),
            "host": str(config["server"]["host"]),
            "status": "online",
        },
        "checkedAt": datetime.now(timezone.utc).isoformat(),
        "services": results,
    }


def make_handler(public_dir: Path, config_path: Path) -> type[BaseHTTPRequestHandler]:
    """Build a request handler bound to public_dir and config_path."""
    resolved_public = public_dir.resolve()

    class MyHomeHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            if os.environ.get("MYHOME_QUIET") == "1":
                return
            sys.stderr.write(f"[myHome] {self.address_string()} - {format % args}\n")

        def _send_bytes(
            self,
            status: int,
            body: bytes,
            content_type: str,
            cache_control: str,
            head_only: bool = False,
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache_control)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            if not head_only:
                self.wfile.write(body)

        def _send_json(self, status: int, payload: dict[str, Any], head_only: bool = False) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._send_bytes(
                status=status,
                body=body,
                content_type="application/json; charset=utf-8",
                cache_control="no-store, no-cache, must-revalidate",
                head_only=head_only,
            )

        def _handle(self, head_only: bool = False) -> None:
            parsed = urlparse(self.path)
            path = parsed.path

            if path == "/api/health":
                self._send_json(HTTPStatus.OK, {"status": "ok"}, head_only=head_only)
                return

            if path == "/api/services":
                try:
                    cfg = load_config(config_path)
                    self._send_json(HTTPStatus.OK, public_config_payload(cfg), head_only=head_only)
                except Exception as exc:
                    self._send_json(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        {"error": "Configuration error", "detail": str(exc)},
                        head_only=head_only,
                    )
                return

            if path == "/api/status":
                try:
                    cfg = load_config(config_path)
                    self._send_json(HTTPStatus.OK, check_all_services(cfg), head_only=head_only)
                except Exception as exc:
                    self._send_json(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        {"error": "Status check failed", "detail": str(exc)},
                        head_only=head_only,
                    )
                return

            # Static file serving from public_dir
            rel_path = "index.html" if path in ("", "/") else path.lstrip("/")
            candidate = (resolved_public / rel_path).resolve()

            try:
                candidate.relative_to(resolved_public)
            except ValueError:
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Forbidden"}, head_only=head_only)
                return

            if candidate.is_dir():
                candidate = candidate / "index.html"

            if not candidate.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"}, head_only=head_only)
                return

            content_type, _ = mimetypes.guess_type(str(candidate))
            if not content_type:
                content_type = "application/octet-stream"
            elif content_type.startswith("text/") and "charset=" not in content_type:
                content_type = f"{content_type}; charset=utf-8"

            # Always revalidate HTML, JS, CSS, manifest, and Service Worker so updates apply immediately
            if candidate.suffix in (".html", ".js", ".css", ".webmanifest"):
                cache_control = "no-cache, must-revalidate"
            else:
                cache_control = "public, max-age=3600"

            body = candidate.read_bytes()
            self._send_bytes(
                status=HTTPStatus.OK,
                body=body,
                content_type=content_type,
                cache_control=cache_control,
                head_only=head_only,
            )

        def do_GET(self) -> None:  # noqa: N802
            self._handle(head_only=False)

        def do_HEAD(self) -> None:  # noqa: N802
            self._handle(head_only=True)

    return MyHomeHandler


def create_server(
    host: str = "0.0.0.0",
    port: int = 8080,
    public_dir: Path = DEFAULT_PUBLIC_DIR,
    config_path: Path = DEFAULT_CONFIG_PATH,
) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer instance."""
    handler_cls = make_handler(public_dir=public_dir, config_path=config_path)

    class ReusableThreadingHTTPServer(ThreadingHTTPServer):
        allow_reuse_address = True
        daemon_threads = True

        def handle_error(self, request: Any, client_address: Any) -> None:
            exc_type = sys.exc_info()[0]
            if exc_type in (ConnectionResetError, BrokenPipeError, TimeoutError):
                return
            super().handle_error(request, client_address)

    return ReusableThreadingHTTPServer((host, port), handler_cls)


def main() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8080"))
    public_dir = Path(os.environ.get("PUBLIC_DIR", str(DEFAULT_PUBLIC_DIR)))
    config_path = Path(os.environ.get("CONFIG_PATH", str(DEFAULT_CONFIG_PATH)))

    # Fail fast on startup if config is invalid
    load_config(config_path)

    server = create_server(host=host, port=port, public_dir=public_dir, config_path=config_path)

    def _handle_sigterm(_signum: int, _frame: Any) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _handle_sigterm)
    print(f"[myHome] Listening on http://{host}:{port} (config: {config_path})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
