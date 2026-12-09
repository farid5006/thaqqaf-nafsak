"""إدارة نفق Cloudflare المشفّر المؤقت لميزة التحكيم المساعد عن بُعد."""
import ctypes
import os
import re
import secrets
import subprocess
import threading
import urllib.request
from typing import Any, Dict, Optional

try:
    from . import bank_storage
except ImportError:
    import bank_storage

CLOUDFLARED_URL = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
_TRYCF_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def copy_to_windows_clipboard(text: str) -> bool:
    """ينسخ النص مباشرةً إلى حافظة ويندوز دون الاعتماد على مهلة المتصفح."""
    if not text:
        return False
    try:
        CF_UNICODETEXT = 13
        GMEM_MOVEABLE = 0x0002
        u32 = ctypes.windll.user32
        k32 = ctypes.windll.kernel32
        k32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
        k32.GlobalAlloc.restype = ctypes.c_void_p
        k32.GlobalLock.argtypes = [ctypes.c_void_p]
        k32.GlobalLock.restype = ctypes.c_void_p
        k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        u32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
        u32.SetClipboardData.restype = ctypes.c_void_p

        data = (text + "\0").encode("utf-16-le")
        if not u32.OpenClipboard(None):
            return False
        try:
            u32.EmptyClipboard()
            hmem = k32.GlobalAlloc(GMEM_MOVEABLE, len(data))
            if not hmem:
                return False
            ptr = k32.GlobalLock(hmem)
            if not ptr:
                return False
            try:
                ctypes.memmove(ptr, data, len(data))
            finally:
                k32.GlobalUnlock(hmem)
            return bool(u32.SetClipboardData(CF_UNICODETEXT, hmem))
        finally:
            u32.CloseClipboard()
    except Exception:
        return False


def get_cloudflared_path() -> str:
    return os.path.join(bank_storage.get_data_dir(), "bin", "cloudflared.exe")


class RemoteTunnelManager:
    """يدير تنزيل وتشغيل وإغلاق cloudflared.exe بأمان مع رمز جلسة سري متجدد."""

    def __init__(self, bin_path: Optional[str] = None) -> None:
        self._bin_path = bin_path or get_cloudflared_path()
        self._lock = threading.Lock()
        self._op_lock = threading.Lock()
        self._generation = 0
        self._proc: Optional[subprocess.Popen] = None
        self._base_url: Optional[str] = None
        self._token: Optional[str] = None
        self._status: str = "idle"
        self._error: str = ""

    def is_binary_ready(self) -> bool:
        return os.path.isfile(self._bin_path) and os.path.getsize(self._bin_path) > 1_000_000

    def ensure_binary(self) -> str:
        if self.is_binary_ready():
            return self._bin_path
        os.makedirs(os.path.dirname(self._bin_path), exist_ok=True)
        part_path = self._bin_path + ".part"
        req = urllib.request.Request(
            CLOUDFLARED_URL,
            headers={"User-Agent": "thaqqaf-nafsak-nvda-addon/6.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as resp, open(part_path, "wb") as out:
                while True:
                    chunk = resp.read(131072)
                    if not chunk:
                        break
                    out.write(chunk)
            if os.path.getsize(part_path) < 1_000_000:
                raise RuntimeError("ملف أداة النفق المُنزّل غير مكتمل.")
            os.replace(part_path, self._bin_path)
            return self._bin_path
        except Exception:
            if os.path.exists(part_path):
                try:
                    os.remove(part_path)
                except OSError:
                    pass
            raise

    def start(self, port: int, timeout: float = 20.0) -> Dict[str, Any]:
        with self._op_lock:
            with self._lock:
                if self._proc and self._proc.poll() is None and self._base_url and self._token:
                    return self._status_dict_unlocked()
                my_gen = self._generation
                self._error = ""
                self._status = "starting" if self.is_binary_ready() else "downloading"

            try:
                exe = self.ensure_binary()
            except Exception as err:
                with self._lock:
                    self._status = "error"
                    self._error = f"تعذّر تنزيل أداة النفق: {err}"
                raise RuntimeError(self._error) from err

            with self._lock:
                if self._generation != my_gen:
                    return self._status_dict_unlocked()

            token = secrets.token_urlsafe(16)
            found_event = threading.Event()
            found_url = {"url": ""}

            try:
                proc = subprocess.Popen(
                    [exe, "tunnel", "--url", f"http://127.0.0.1:{port}", "--no-autoupdate"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=_CREATE_NO_WINDOW,
                )
            except Exception as err:
                with self._lock:
                    self._status = "error"
                    self._error = f"تعذّر تشغيل أداة النفق: {err}"
                raise RuntimeError(self._error) from err

            def _reader() -> None:
                if not proc.stdout:
                    return
                for line in proc.stdout:
                    if not found_event.is_set():
                        m = _TRYCF_RE.search(line)
                        if m:
                            found_url["url"] = m.group(0)
                            found_event.set()

            threading.Thread(target=_reader, daemon=True).start()
            if not found_event.wait(timeout=timeout) or not found_url["url"]:
                self._terminate_proc(proc)
                with self._lock:
                    if self._generation == my_gen:
                        self._status = "error"
                        self._error = "انتهت مهلة فتح رابط النفق. تأكد من اتصال الإنترنت ثم أعد المحاولة."
                raise RuntimeError("انتهت مهلة فتح رابط النفق. تأكد من اتصال الإنترنت ثم أعد المحاولة.")

            with self._lock:
                if self._generation != my_gen:
                    self._terminate_proc(proc)
                    return self._status_dict_unlocked()
                self._proc = proc
                self._base_url = found_url["url"]
                self._token = token
                self._status = "active"
                self._error = ""
                res = self._status_dict_unlocked()
            res["copied"] = copy_to_windows_clipboard(res["url"])
            return res

    def stop(self) -> Dict[str, Any]:
        with self._lock:
            self._generation += 1
            proc = self._proc
            self._proc = None
            self._base_url = None
            self._token = None
            self._status = "idle"
            self._error = ""
            res = self._status_dict_unlocked()
        self._terminate_proc(proc)
        return res

    @staticmethod
    def _terminate_proc(proc: Optional[subprocess.Popen]) -> None:
        if not proc:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
        except Exception:
            pass

    def verify_token(self, token: Optional[str]) -> bool:
        with self._lock:
            active_token = self._token
        if not active_token or not token:
            return False
        return secrets.compare_digest(active_token, str(token))

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            if self._proc and self._proc.poll() is not None and self._status == "active":
                self._proc = None
                self._base_url = None
                self._token = None
                self._status = "idle"
            return self._status_dict_unlocked()

    def _status_dict_unlocked(self) -> Dict[str, Any]:
        full_url = f"{self._base_url}/?remote=1&token={self._token}" if (self._base_url and self._token) else ""
        return {
            "active": self._status == "active" and bool(full_url),
            "status": self._status,
            "url": full_url,
            "error": self._error,
            "binary_ready": self.is_binary_ready(),
        }
