import http.cookies, http.server, json, os, threading, urllib.parse
from typing import Any, Dict, Optional
try:
    from .audio_stream import send_file_stream
    from .remote_tunnel import RemoteTunnelManager
except ImportError:
    from audio_stream import send_file_stream
    from remote_tunnel import RemoteTunnelManager

MIME = {
    ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
    ".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg",
}
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
_PROXY_HEADERS = ("CF-Connecting-IP", "X-Forwarded-For", "X-Forwarded-Host", "CF-Ray")


class _ThreadedHTTPServer(http.server.ThreadingHTTPServer):
    daemon_threads, allow_reuse_address = True, True


class MatchServer:
    def __init__(self, state=None, web_dir=None, port=8765, on_action=None, tunnel_manager=None) -> None:
        self.web_dir = os.path.abspath(web_dir or os.path.join(os.path.dirname(__file__), "web"))
        self.lock, self.state = threading.Lock(), (state or {})
        self.on_action, self.port = on_action, port
        self._server, self._thread, self._cache = None, None, {}
        self._tunnel = tunnel_manager or RemoteTunnelManager()
        self._state_version = 1
        self._event_seq = 0
        self._last_event: Optional[Dict[str, Any]] = None

    def _read_asset(self, fpath: str) -> bytes:
        if fpath not in self._cache:
            with open(fpath, "rb") as f:
                self._cache[fpath] = f.read()
        return self._cache[fpath]

    def _state_payload_unlocked(self) -> bytes:
        out = dict(self.state)
        out["_state_version"] = self._state_version
        out["_remote_event"] = self._last_event
        return json.dumps(out).encode("utf-8")

    def _record_event_unlocked(self, kind: str, **data: Any) -> None:
        self._event_seq += 1
        self._state_version += 1
        ev = {"id": self._event_seq, "kind": kind}
        ev.update(data)
        self._last_event = ev

    def _make_handler(self):
        srv = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a) -> None:
                pass

            def _is_remote(self) -> bool:
                if any(self.headers.get(h) for h in _PROXY_HEADERS):
                    return True
                host = (self.headers.get("Host") or "").split(":")[0].strip("[]").lower()
                if host and host not in _LOCAL_HOSTS:
                    return True
                addr = self.client_address[0] if self.client_address else ""
                return bool(addr and addr not in _LOCAL_HOSTS)

            def _extract_token(self, parsed: urllib.parse.ParseResult) -> str:
                tok = (self.headers.get("X-Remote-Token") or "").strip()
                if tok:
                    return tok
                qs = urllib.parse.parse_qs(parsed.query)
                if qs.get("token"):
                    return qs["token"][0].strip()
                raw_cookie = self.headers.get("Cookie") or ""
                if raw_cookie:
                    jar = http.cookies.SimpleCookie()
                    try:
                        jar.load(raw_cookie)
                        if "thaqqaf_token" in jar:
                            return jar["thaqqaf_token"].value.strip()
                    except Exception:
                        pass
                return ""

            def _send(self, code: int, ctype: str, data: bytes, extra_headers: Optional[Dict[str, str]] = None) -> None:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
                self.send_header("Pragma", "no-cache")
                self.send_header("Expires", "0")
                if extra_headers:
                    for k, v in extra_headers.items():
                        self.send_header(k, v)
                self.end_headers()
                if data:
                    self.wfile.write(data)

            def _deny(self, msg: str = "غير مصرح بالوصول") -> None:
                self._send(403, MIME[".json"], json.dumps({"error": msg}).encode("utf-8"))

            def do_GET(self) -> None:
                parsed = urllib.parse.urlparse(self.path)
                path = urllib.parse.unquote(parsed.path)
                is_remote = self._is_remote()
                extra_headers: Dict[str, str] = {}

                if path == "/favicon.ico":
                    self.send_response(204)
                    self.end_headers()
                    return

                if path == "/api/remote/status":
                    if is_remote:
                        return self._deny("إدارة النفق متاحة على جهاز المضيف فقط")
                    return self._send(200, MIME[".json"], json.dumps(srv._tunnel.get_status()).encode("utf-8"))

                if is_remote:
                    tok = self._extract_token(parsed)
                    if not srv._tunnel.verify_token(tok):
                        return self._deny("رمز الجلسة غير صالح أو انتهت الجلسة")
                    if path == "/" and tok:
                        extra_headers["Set-Cookie"] = f"thaqqaf_token={tok}; Path=/; SameSite=Strict"

                if path == "/api/state":
                    with srv.lock:
                        payload = srv._state_payload_unlocked()
                    return self._send(200, MIME[".json"], payload, extra_headers)
                if path == "/api/report":
                    with srv.lock:
                        rep = srv.state.get("html_report") or "<h1>لا يوجد تقرير حالياً</h1>"
                    return self._send(200, MIME[".html"], rep.encode("utf-8"), extra_headers)

                fpath = os.path.abspath(os.path.join(srv.web_dir, "index.html" if path == "/" else path.lstrip("/")))
                if os.path.commonpath([srv.web_dir, fpath]) != srv.web_dir or not os.path.isfile(fpath):
                    return self.send_error(404)
                ext = os.path.splitext(fpath)[1].lower()
                ctype = MIME.get(ext, "application/octet-stream")
                if os.path.getsize(fpath) > 524288 or self.headers.get("Range"):
                    return send_file_stream(self, fpath, ctype)
                self._send(200, ctype, srv._read_asset(fpath), extra_headers)

            def do_POST(self) -> None:
                parsed = urllib.parse.urlparse(self.path)
                path = urllib.parse.unquote(parsed.path)
                is_remote = self._is_remote()

                if path in ("/api/remote/start", "/api/remote/stop"):
                    if is_remote:
                        return self._deny("إدارة النفق متاحة على جهاز المضيف فقط")
                    try:
                        res = srv._tunnel.start(srv.port) if path == "/api/remote/start" else srv._tunnel.stop()
                        return self._send(200, MIME[".json"], json.dumps(res).encode("utf-8"))
                    except Exception as err:
                        return self._send(500, MIME[".json"], json.dumps({"active": False, "error": str(err)}).encode("utf-8"))

                if is_remote and not srv._tunnel.verify_token(self._extract_token(parsed)):
                    return self._deny("رمز الجلسة غير صالح أو انتهت الجلسة")

                try:
                    ln = int(self.headers.get("Content-Length", 0))
                    body = json.loads(self.rfile.read(ln).decode("utf-8") or "{}")
                except Exception as err:
                    return self._send(400, MIME[".json"], json.dumps({"error": str(err)}).encode("utf-8"))

                if path == "/api/remote/signal":
                    sig = str(body.get("signal", "")).strip()
                    if sig not in ("timer_toggle", "rules_toggle", "rules_seek"):
                        return self._send(400, MIME[".json"], json.dumps({"error": "إشارة غير معروفة"}).encode("utf-8"))
                    with srv.lock:
                        srv._record_event_unlocked("signal", signal=sig, delta=body.get("delta", 0))
                        payload = srv._state_payload_unlocked()
                    return self._send(200, MIME[".json"], payload)

                if path != "/api/action":
                    return self.send_error(404)

                try:
                    action = body.get("action", "")
                    is_from_remote = is_remote or body.get("source") == "remote"
                    with srv.lock:
                        if srv.on_action:
                            srv.on_action(action, body, srv.state)
                        srv._state_version += 1
                        if is_from_remote:
                            srv._record_event_unlocked("action", action=action, team=body.get("team", ""))
                        payload = srv._state_payload_unlocked()
                    self._send(200, MIME[".json"], payload)
                except Exception as err:
                    self._send(500, MIME[".json"], json.dumps({"error": str(err)}).encode("utf-8"))

        return Handler

    def start(self) -> str:
        if self._server:
            return self.get_url()
        for p in range(self.port, self.port + 50):
            try:
                self._server, self.port = _ThreadedHTTPServer(("127.0.0.1", p), self._make_handler()), p
                break
            except OSError:
                continue
        if not self._server:
            raise OSError("No free port")
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self._thread.start()
        return self.get_url()

    def stop(self) -> None:
        try:
            self._tunnel.stop()
        except Exception:
            pass
        if self._server:
            try:
                self._server.shutdown()
                self._server.server_close()
            except Exception:
                pass
            self._server = None
        if self._thread:
            self._thread.join(timeout=0.3)
            self._thread = None

    def get_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"
