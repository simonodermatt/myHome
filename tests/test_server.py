#!/usr/bin/env python3
"""Comprehensive unit, security, PWA, and live integration tests for myHome."""

from __future__ import annotations

import http.client
import json
import os
import re
import socket
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from PIL import Image

import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "server"))

import app as myhome_app  # noqa: E402


class MockTargetHandler(BaseHTTPRequestHandler):
    status_code = 200
    delay_sec = 0.0

    def log_message(self, format, *args):  # noqa: A002
        return

    def _reply(self, head_only: bool) -> None:
        if self.delay_sec > 0:
            time.sleep(self.delay_sec)
        body = b"ok"
        self.send_response(self.status_code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not head_only:
            self.wfile.write(body)

    def do_HEAD(self) -> None:  # noqa: N802
        self._reply(head_only=True)

    def do_GET(self) -> None:  # noqa: N802
        self._reply(head_only=False)


def start_mock_http(status_code: int = 200, delay_sec: float = 0.0) -> tuple[HTTPServer, int]:
    class CustomHandler(MockTargetHandler):
        pass

    CustomHandler.status_code = status_code
    CustomHandler.delay_sec = delay_sec
    srv = HTTPServer(("127.0.0.1", 0), CustomHandler)
    port = srv.server_address[1]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    return srv, port


def find_unused_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ConfigValidationTests(unittest.TestCase):
    def test_production_config_is_valid(self) -> None:
        cfg = myhome_app.load_config(ROOT_DIR / "config" / "services.json")
        self.assertEqual(cfg["server"]["host"], "192.168.0.165")
        ids = [s["id"] for s in cfg["services"]]
        self.assertEqual(ids, ["cockpit", "my-music", "kunst-fileshare", "kunst-archiv", "dozzle", "scan-studio"])
        urls = {s["id"]: s["url"] for s in cfg["services"]}
        self.assertEqual(urls["my-music"], "https://192.168.0.165:3443")
        self.assertEqual(urls["kunst-fileshare"], "https://192.168.0.165:8443")
        self.assertEqual(urls["kunst-archiv"], "https://192.168.0.165:8444")
        self.assertEqual(urls["dozzle"], "https://192.168.0.165:8445")
        self.assertEqual(urls["scan-studio"], "https://192.168.0.165:8446")

    def test_public_payload_strips_internal_check_config(self) -> None:
        cfg = myhome_app.load_config(ROOT_DIR / "config" / "services.json")
        public = myhome_app.public_config_payload(cfg)
        for svc in public["services"]:
            self.assertNotIn("check", svc)
            self.assertIn("url", svc)
            self.assertIn("port", svc)

    def test_rejects_duplicate_service_ids(self) -> None:
        bad = {
            "server": {"host": "192.168.0.165"},
            "services": [
                {"id": "dup", "name": "A", "url": "http://x", "protocol": "http", "port": 80},
                {"id": "dup", "name": "B", "url": "http://y", "protocol": "http", "port": 81},
            ],
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(bad, f)
            tmp_path = Path(f.name)
        try:
            with self.assertRaises(ValueError):
                myhome_app.load_config(tmp_path)
        finally:
            tmp_path.unlink(missing_ok=True)

    def test_rejects_missing_host(self) -> None:
        bad = {"server": {}, "services": []}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(bad, f)
            tmp_path = Path(f.name)
        try:
            with self.assertRaises(ValueError):
                myhome_app.load_config(tmp_path)
        finally:
            tmp_path.unlink(missing_ok=True)


class HealthCheckTests(unittest.TestCase):
    def test_http_online_200_and_301_and_401(self) -> None:
        for code in (200, 301, 401):
            srv, port = start_mock_http(status_code=code)
            try:
                res = myhome_app.check_service(
                    {
                        "id": f"svc-{code}",
                        "protocol": "http",
                        "port": port,
                        "url": f"http://127.0.0.1:{port}/",
                        "check": {"type": "http", "url": f"http://127.0.0.1:{port}/", "timeoutMs": 1000},
                    }
                )
                self.assertEqual(res["status"], "online", f"Expected HTTP {code} to be online")
                self.assertEqual(res["httpStatus"], code)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_http_500_is_offline(self) -> None:
        srv, port = start_mock_http(status_code=503)
        try:
            res = myhome_app.check_service(
                {
                    "id": "svc-503",
                    "protocol": "http",
                    "port": port,
                    "url": f"http://127.0.0.1:{port}/",
                    "check": {"type": "http", "url": f"http://127.0.0.1:{port}/", "timeoutMs": 1000},
                }
            )
            self.assertEqual(res["status"], "offline")
            self.assertEqual(res["httpStatus"], 503)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_closed_port_is_offline_fast(self) -> None:
        dead_port = find_unused_port()
        started = time.perf_counter()
        res = myhome_app.check_service(
            {
                "id": "dead",
                "protocol": "http",
                "port": dead_port,
                "url": f"http://127.0.0.1:{dead_port}/",
                "check": {"type": "http", "url": f"http://127.0.0.1:{dead_port}/", "timeoutMs": 1000},
            }
        )
        elapsed = time.perf_counter() - started
        self.assertEqual(res["status"], "offline")
        self.assertLess(elapsed, 0.5)

    def test_slow_service_respects_timeout(self) -> None:
        srv, port = start_mock_http(status_code=200, delay_sec=1.5)
        try:
            started = time.perf_counter()
            res = myhome_app.check_service(
                {
                    "id": "slow",
                    "protocol": "http",
                    "port": port,
                    "url": f"http://127.0.0.1:{port}/",
                    "check": {"type": "http", "url": f"http://127.0.0.1:{port}/", "timeoutMs": 250},
                }
            )
            elapsed = time.perf_counter() - started
            self.assertEqual(res["status"], "offline")
            self.assertLess(elapsed, 0.8)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_tcp_check_online_and_offline(self) -> None:
        srv, port = start_mock_http(status_code=200)
        dead_port = find_unused_port()
        try:
            res_ok = myhome_app.check_service(
                {
                    "id": "tcp-ok",
                    "protocol": "tcp",
                    "port": port,
                    "url": f"http://127.0.0.1:{port}",
                    "check": {"type": "tcp", "host": "127.0.0.1", "port": port, "timeoutMs": 500},
                }
            )
            res_bad = myhome_app.check_service(
                {
                    "id": "tcp-bad",
                    "protocol": "tcp",
                    "port": dead_port,
                    "url": f"http://127.0.0.1:{dead_port}",
                    "check": {"type": "tcp", "host": "127.0.0.1", "port": dead_port, "timeoutMs": 500},
                }
            )
            self.assertEqual(res_ok["status"], "online")
            self.assertEqual(res_bad["status"], "offline")
        finally:
            srv.shutdown()
            srv.server_close()


class HttpServerAndSecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ["MYHOME_QUIET"] = "1"
        cls.ok_mock, cls.ok_port = start_mock_http(status_code=200)
        cls.dead_port = find_unused_port()
        cls.tmp_cfg = Path(tempfile.mktemp(suffix=".json"))
        cls.tmp_cfg.write_text(
            json.dumps(
                {
                    "server": {
                        "name": "sdev",
                        "displayName": "sDev",
                        "subtitle": "Heimserver · sdev",
                        "host": "192.168.0.165",
                    },
                    "pollIntervalMs": 15000,
                    "services": [
                        {
                            "id": "up-svc",
                            "name": "Up",
                            "description": "Running",
                            "url": f"http://127.0.0.1:{cls.ok_port}",
                            "protocol": "http",
                            "port": cls.ok_port,
                            "check": {
                                "type": "http",
                                "url": f"http://127.0.0.1:{cls.ok_port}/",
                                "timeoutMs": 500,
                            },
                        },
                        {
                            "id": "down-svc",
                            "name": "Down",
                            "description": "Stopped",
                            "url": f"http://127.0.0.1:{cls.dead_port}",
                            "protocol": "http",
                            "port": cls.dead_port,
                            "check": {
                                "type": "http",
                                "url": f"http://127.0.0.1:{cls.dead_port}/",
                                "timeoutMs": 500,
                            },
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )
        cls.server = myhome_app.create_server(
            host="127.0.0.1",
            port=0,
            public_dir=ROOT_DIR / "public",
            config_path=cls.tmp_cfg,
        )
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.ok_mock.shutdown()
        cls.ok_mock.server_close()
        cls.tmp_cfg.unlink(missing_ok=True)

    def _request(self, method: str, path: str) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            conn.request(method, path)
            resp = conn.getresponse()
            body = resp.read()
            headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, headers, body
        finally:
            conn.close()

    def test_root_and_headers(self) -> None:
        status, headers, body = self._request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers["content-type"])
        self.assertIn("no-cache", headers["cache-control"])
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(headers.get("referrer-policy"), "no-referrer")
        self.assertIn(b"myHome", body)

        head_status, _, head_body = self._request("HEAD", "/")
        self.assertEqual(head_status, 200)
        self.assertEqual(head_body, b"")

        for asset_path in ("/app.js", "/styles.css"):
            st, hdrs, _ = self._request("GET", asset_path)
            self.assertEqual(st, 200)
            self.assertIn("no-cache", hdrs["cache-control"])

    def test_api_status_mixed_online_and_offline(self) -> None:
        status, headers, body = self._request("GET", "/api/status")
        self.assertEqual(status, 200)
        self.assertIn("no-store", headers["cache-control"])
        data = json.loads(body)
        self.assertEqual(data["server"]["status"], "online")
        self.assertEqual(data["services"]["up-svc"]["status"], "online")
        self.assertEqual(data["services"]["down-svc"]["status"], "offline")

    def test_api_health_and_services(self) -> None:
        status, _, body = self._request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"status": "ok"})

        status, headers, body = self._request("GET", "/api/services")
        self.assertEqual(status, 200)
        self.assertIn("no-store", headers["cache-control"])
        data = json.loads(body)
        self.assertEqual(len(data["services"]), 2)
        self.assertNotIn("check", data["services"][0])

    def test_path_traversal_blocked(self) -> None:
        for path in ("/../config/services.json", "/../../etc/passwd", "/icons/../../server/app.py"):
            status, _, _ = self._request("GET", path)
            self.assertIn(status, (403, 404), f"Traversal path {path} must be blocked")

    def test_manifest_icons_and_sw_integrity(self) -> None:
        status, headers, body = self._request("GET", "/manifest.webmanifest")
        self.assertEqual(status, 200)
        self.assertIn("manifest+json", headers["content-type"])
        manifest = json.loads(body)
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["lang"], "de")

        for icon in manifest["icons"]:
            icon_rel = icon["src"].lstrip("./")
            st, _, img_bytes = self._request("GET", f"/{icon_rel}")
            self.assertEqual(st, 200)
            if icon.get("type") == "image/png":
                w_exp, h_exp = map(int, icon["sizes"].split("x"))
                with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
                    tf.write(img_bytes)
                    img_path = Path(tf.name)
                try:
                    with Image.open(img_path) as im:
                        self.assertEqual(im.size, (w_exp, h_exp))
                finally:
                    img_path.unlink(missing_ok=True)
            else:
                self.assertIn(b"<svg", img_bytes)

        # Verify every precached SW asset actually exists and returns 200
        sw_status, sw_headers, sw_body = self._request("GET", "/sw.js")
        self.assertEqual(sw_status, 200)
        self.assertIn("no-cache", sw_headers["cache-control"])
        sw_text = sw_body.decode("utf-8")
        assets_block = re.search(r"APP_SHELL_ASSETS\s*=\s*\[(.*?)\];", sw_text, re.S)
        self.assertIsNotNone(assets_block)
        for asset in re.findall(r'"([^"]+)"', assets_block.group(1)):
            route = "/" if asset == "./" else "/" + asset.lstrip("./")
            st, _, _ = self._request("GET", route)
            self.assertEqual(st, 200, f"SW asset {asset} ({route}) must return 200")


class LiveDeploymentIntegrationTests(unittest.TestCase):
    """Verify the actual running Docker container on 192.168.0.165:80."""

    def test_live_container_on_lan_ip_port_80(self) -> None:
        conn = http.client.HTTPConnection("192.168.0.165", 80, timeout=5)
        try:
            conn.request("GET", "/")
            resp = conn.getresponse()
            html = resp.read().decode("utf-8")
            self.assertEqual(resp.status, 200)
            self.assertIn("myHome", html)
            # Zero external CDN/font requests
            self.assertNotIn("fonts.googleapis.com", html)
            self.assertNotIn("cdn.", html)

            conn.request("GET", "/api/status")
            resp = conn.getresponse()
            data = json.loads(resp.read())
            self.assertEqual(resp.status, 200)
            self.assertEqual(data["server"]["status"], "online")
            self.assertEqual(data["services"]["cockpit"]["status"], "online")
            self.assertEqual(data["services"]["my-music"]["status"], "online")
            self.assertEqual(data["services"]["kunst-fileshare"]["status"], "online")
            self.assertEqual(data["services"]["kunst-archiv"]["status"], "online")
            self.assertEqual(data["services"]["dozzle"]["status"], "online")
            self.assertEqual(data["services"]["scan-studio"]["status"], "online")
            self.assertLess(data["services"]["cockpit"]["latencyMs"], 1000)
            self.assertLess(data["services"]["my-music"]["latencyMs"], 1000)
            self.assertLess(data["services"]["kunst-fileshare"]["latencyMs"], 1000)
            self.assertLess(data["services"]["kunst-archiv"]["latencyMs"], 1000)
            self.assertLess(data["services"]["dozzle"]["latencyMs"], 1000)
            self.assertLess(data["services"]["scan-studio"]["latencyMs"], 1000)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
