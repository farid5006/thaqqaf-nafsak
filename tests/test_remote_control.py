"""اختبارات آلية شاملة لميزة التحكيم المساعد عن بُعد (Remote Co-Host Control v6.0)."""
import json
import os
import sys
import unittest
import urllib.error
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from server import MatchServer


class _FakeTunnelManager:
    """بديل خفيف للنفق لاختبار الأمان ودورة الحياة دون اتصال إنترنت خارجي."""

    def __init__(self) -> None:
        self.active = False
        self.token = ""
        self.base_url = ""
        self.stop_calls = 0

    def start(self, port: int):
        self.active = True
        self.token = "secret_test_token_123"
        self.base_url = f"https://mock-{port}.trycloudflare.com"
        return self.get_status()

    def stop(self):
        self.stop_calls += 1
        self.active = False
        self.token = ""
        self.base_url = ""
        return self.get_status()

    def verify_token(self, token):
        return self.active and bool(token) and token == self.token

    def get_status(self):
        url = f"{self.base_url}/?remote=1&token={self.token}" if self.active else ""
        return {
            "active": self.active,
            "status": "active" if self.active else "idle",
            "url": url,
            "error": "",
            "binary_ready": True,
        }


class TestRemoteControl(unittest.TestCase):
    def setUp(self) -> None:
        self.tunnel = _FakeTunnelManager()
        self.actions_received = []

        def on_action(action, body, state):
            self.actions_received.append((action, body))
            state["last_action"] = action

        self.server = MatchServer(
            state={"phase": "round_1", "team_a": "الفرسان", "team_b": "سيلفر بوليت"},
            on_action=on_action,
            port=18865,
            tunnel_manager=self.tunnel,
        )
        self.base = self.server.start()
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def tearDown(self) -> None:
        self.server.stop()

    def _req(self, path, method="GET", body=None, headers=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        hdrs = dict(headers or {})
        if data is not None:
            hdrs["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, headers=hdrs, method=method)
        try:
            with self.opener.open(req, timeout=5) as resp:
                return resp.status, dict(resp.headers), resp.read().decode("utf-8")
        except urllib.error.HTTPError as err:
            with err:
                return err.code, dict(err.headers), err.read().decode("utf-8")

    def test_local_requests_work_without_token(self):
        code, _, raw = self._req("/api/state")
        self.assertEqual(code, 200)
        data = json.loads(raw)
        self.assertEqual(data["phase"], "round_1")
        self.assertEqual(data["_state_version"], 1)

    def test_remote_blocked_without_valid_token(self):
        remote_hdr = {"CF-Connecting-IP": "198.51.100.10"}
        for path in ("/", "/api/state"):
            code, _, _ = self._req(path, headers=remote_hdr)
            self.assertEqual(code, 403)
        code, _, _ = self._req("/api/action", method="POST", body={"action": "correct"}, headers=remote_hdr)
        self.assertEqual(code, 403)
        code, _, _ = self._req("/api/remote/signal", method="POST", body={"signal": "timer_toggle"}, headers=remote_hdr)
        self.assertEqual(code, 403)

    def test_remote_lifecycle_auth_and_events(self):
        # 1. Start tunnel locally
        code, _, raw = self._req("/api/remote/start", method="POST")
        self.assertEqual(code, 200)
        st = json.loads(raw)
        self.assertTrue(st["active"])
        self.assertIn("token=secret_test_token_123", st["url"])

        # 2. Remote client cannot access host-only tunnel management even with valid token
        remote_auth = {"CF-Connecting-IP": "198.51.100.10", "X-Remote-Token": "secret_test_token_123"}
        for ep, m in (("/api/remote/status", "GET"), ("/api/remote/start", "POST"), ("/api/remote/stop", "POST")):
            code, _, _ = self._req(ep, method=m, headers=remote_auth)
            self.assertEqual(code, 403)

        # 3. Initial GET /?remote=1&token=... succeeds and sets session cookie
        code, hdrs, html = self._req("/?remote=1&token=secret_test_token_123", headers={"CF-Connecting-IP": "198.51.100.10"})
        self.assertEqual(code, 200)
        self.assertIn("thaqqaf_token=secret_test_token_123", hdrs.get("Set-Cookie", ""))
        self.assertIn("وضع التحكيم المساعد عن بُعد", html)

        # 4. Cookie-based remote GET /api/state works
        code, _, raw = self._req("/api/state", headers={"CF-Connecting-IP": "198.51.100.10", "Cookie": "thaqqaf_token=secret_test_token_123"})
        self.assertEqual(code, 200)

        # 5. Remote POST /api/action records _remote_event and bumps _state_version
        code, _, raw = self._req("/api/action", method="POST", body={"action": "correct", "team": "الفرسان"}, headers=remote_auth)
        self.assertEqual(code, 200)
        data = json.loads(raw)
        self.assertEqual(data["last_action"], "correct")
        self.assertEqual(data["_remote_event"]["kind"], "action")
        self.assertEqual(data["_remote_event"]["action"], "correct")

        # 6. Remote signal (timer_toggle) records signal event; unknown signal returns 400
        code, _, raw = self._req("/api/remote/signal", method="POST", body={"signal": "timer_toggle"}, headers=remote_auth)
        self.assertEqual(code, 200)
        sig_data = json.loads(raw)
        self.assertEqual(sig_data["_remote_event"]["kind"], "signal")
        self.assertEqual(sig_data["_remote_event"]["signal"], "timer_toggle")

        code, _, _ = self._req("/api/remote/signal", method="POST", body={"signal": "bad_sig"}, headers=remote_auth)
        self.assertEqual(code, 400)

        # 7. Local stop invalidates token immediately
        code, _, raw = self._req("/api/remote/stop", method="POST")
        self.assertEqual(code, 200)
        self.assertFalse(json.loads(raw)["active"])
        code, _, _ = self._req("/api/state", headers=remote_auth)
        self.assertEqual(code, 403)

    def test_server_stop_closes_tunnel(self):
        self._req("/api/remote/start", method="POST")
        self.server.stop()
        self.assertGreaterEqual(self.tunnel.stop_calls, 1)
        self.assertFalse(self.tunnel.active)

    def test_index_html_has_remote_ui_and_ctrl_l(self):
        with open(os.path.join(SRC, "web", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()
        for marker in ("btn-remote-toggle", "remote-client-banner", "KeyL", "activateOrCopyRemoteLink", "handleIncomingRemoteEvent", "setRemoteConnectionStatus"):
            self.assertIn(marker, html)
        self.assertNotIn("تم إرسال أمر تشغيل أو إيقاف المؤقت إلى شاشة المضيف.", html)


if __name__ == "__main__":
    unittest.main()
