#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Drive Chrome or Edge on Windows through the DevTools protocol.

Chrome refuses a debugging port on the everyday profile, so this uses a
separate profile under LocalAppData\\Grokbot-RedNote. The window stays
off-screen during a search, then the process is quit. It is moved
on-screen only when Xiaohongshu asks for sign-in, and that window stays.
The DevTools client is shared. macOS launches its own hidden Chrome in
chrome_session.py and does not use this Windows profile.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import signal
import socket
import struct
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from search_query import (
    ChromeError,
    DOMESTIC_ORIGIN,
    INTERNATIONAL_ORIGIN,
    JS_APPLY_SEARCH_SORT,
    JS_SEARCH,
    SEARCH_READY_TIMEOUT,
    SEARCH_SORT_SETTLE,
    plan_retrieval,
)
from platform_host import current_state_dir, read_https_progid, service_log_path

DEBUG_PORT = 18766
_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_PAGE_STATE = "browser_page.json"


def progid_kind(progid: str) -> str:
    key = (progid or "").strip().casefold()
    if key.startswith("chrome"):
        return "chrome"
    if key.startswith("msedge"):
        return "edge"
    return ""


def choose_browser(progid: str, available: set) -> str:
    installed = set(available)
    preferred = progid_kind(progid)
    if preferred in installed:
        return preferred
    if "chrome" in installed:
        return "chrome"
    if "edge" in installed:
        return "edge"
    raise ChromeError(
        "Install Google Chrome or Microsoft Edge. "
        "The Windows service opens its own window for Xiaohongshu; sign in once there."
    )


def chrome_candidates(environ: dict) -> list[Path]:
    roots = [
        environ.get("LOCALAPPDATA") or "",
        environ.get("PROGRAMFILES") or "",
        environ.get("PROGRAMFILES(X86)") or "",
    ]
    return [
        Path(str(root).replace("\\", "/")) / "Google" / "Chrome" / "Application" / "chrome.exe"
        for root in roots
        if root
    ]


def edge_candidates(environ: dict) -> list[Path]:
    roots = [
        environ.get("PROGRAMFILES(X86)") or "",
        environ.get("PROGRAMFILES") or "",
    ]
    return [
        Path(str(root).replace("\\", "/")) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
        for root in roots
        if root
    ]


def browser_profile_dir(kind: str, state: Path) -> Path:
    folder = {"chrome": "Chrome", "edge": "Edge"}.get(kind)
    if not folder:
        raise ChromeError("Unsupported browser")
    return Path(state) / "Browser" / folder


def decide_launch(port_open: bool, command_lines: list, profile: str) -> str:
    """Return 'attach', 'busy', or 'launch'."""
    if port_open:
        return "attach"
    raw = profile or ""
    needles = {
        raw.casefold(),
        raw.replace("\\", "/").casefold(),
        raw.replace("/", "\\").casefold(),
    }
    needles.discard("")
    if needles:
        for line in command_lines:
            folded = (line or "").casefold()
            if "remote-debugging-port" in folded:
                continue
            if any(needle in folded for needle in needles):
                return "busy"
    return "launch"


def pid_from_command_lines(lines: list, profile: str) -> int:
    """Pid of the dedicated browser, ignoring its helper processes."""
    if not profile:
        return 0
    for line in lines:
        text = (line or "").strip()
        if not text or profile not in text or "--type=" in text:
            continue
        pid_text = text.split(None, 1)[0]
        if pid_text.isdigit():
            return int(pid_text)
    return 0


def terminate_pid(pid: int) -> None:
    """Stop one browser process. SIGTERM first, then SIGKILL if it stays up.

    Chrome on macOS keeps running after its last window closes, and this
    copy has no Dock icon of its own, so the user cannot quit it by hand.
    """
    if pid <= 0:
        return
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return
    deadline = time.time() + 2
    while time.time() < deadline:
        try:
            os.kill(pid, 0)
        except OSError:
            return
        time.sleep(0.1)
    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass


def dedicated_browser_pid(lines: list) -> int:
    """Pid of this plugin's Chrome or Edge, not the everyday browser."""
    state = current_state_dir()
    for kind in ("chrome", "edge"):
        profile = str(browser_profile_dir(kind, state))
        pid = pid_from_command_lines(lines, profile)
        if pid:
            return pid
    return 0


def should_quit_search_browser(data: dict) -> bool:
    """A sign-in window stays. Every other search quits its browser."""
    return not bool(data.get("loginWall"))


def initial_page_failed(exc: BaseException) -> bool:
    """The first page is gone. Continuing the search would reuse a dead connection."""
    text = str(exc)
    return (
        text.startswith("Browser connection closed")
        or text.startswith("Browser command ")
        or text.startswith("The browser did not open a page")
    )


def with_browser_exit(message: str, exit_code: Optional[int]) -> str:
    if exit_code is None:
        return message
    return "%s The browser process exited with code %s." % (message, exit_code)


def _record_browser_phase(method: str, started: float, outcome: str) -> None:
    watched = method in ("Page.enable", "Page.navigate", "Runtime.evaluate", "handshake")
    if outcome == "ok" and not watched:
        return
    path = service_log_path(sys.platform, Path.home(), os.environ)
    line = "%s browser %s %s %.2fs\n" % (
        time.strftime("%Y-%m-%d %H:%M:%S"),
        outcome,
        method,
        time.perf_counter() - started,
    )
    try:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line)
    except OSError:
        pass


def launch_args(exe: str, profile: str) -> list[str]:
    return [
        exe,
        "--remote-debugging-port=%d" % DEBUG_PORT,
        "--user-data-dir=%s" % profile,
        "--window-position=-2400,-2400",
        "--window-size=1200,800",
        "--disable-backgrounding-occluded-windows",
        "--disable-renderer-backgrounding",
        "--no-first-run",
        "--no-default-browser-check",
        "about:blank",
    ]


def _window_id_from(result: dict) -> Optional[int]:
    value = result.get("windowId")
    if isinstance(value, int):
        return value
    return None


def open_note_page(page: Any, url: str, place: Any) -> None:
    """Show one note and leave that window on screen.

    The caller decides which browser profile `page` belongs to. Note
    viewing uses the profile that already holds the Xiaohongshu sign-in.
    """
    try:
        page.call("Page.enable")
    except ChromeError:
        pass
    page.call("Page.navigate", {"url": url})
    place(page, visible=True)


def place_browser_window(page: Any, *, visible: bool) -> None:
    """Move the automation window off-screen, or onto the screen for sign-in."""
    try:
        window_id = _window_id_from(page.call("Browser.getWindowForTarget"))
    except ChromeError:
        return
    if window_id is None:
        return
    if visible:
        bounds = {
            "left": 80,
            "top": 80,
            "width": 1100,
            "height": 800,
            "windowState": "normal",
        }
    else:
        bounds = {
            "left": -2400,
            "top": -2400,
            "width": 1200,
            "height": 800,
            "windowState": "normal",
        }
    try:
        page.call("Browser.setWindowBounds", {"windowId": window_id, "bounds": bounds})
    except ChromeError:
        pass


def encode_client_frame(text: str, mask: bytes) -> bytes:
    if len(mask) != 4:
        raise ChromeError("websocket mask must be 4 bytes")
    payload = text.encode("utf-8")
    masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    header = bytearray([0x81])
    length = len(payload)
    if length < 126:
        header.append(0x80 | length)
    elif length < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", length))
    return bytes(header) + mask + masked


def decode_server_frames(data: bytes) -> tuple[int, bytes]:
    if len(data) < 2:
        raise ChromeError("short websocket frame")
    opcode = data[0] & 0x0F
    marked = data[1] & 0x7F
    offset = 2
    if marked == 126:
        if len(data) < 4:
            raise ChromeError("short websocket frame")
        length = struct.unpack("!H", data[2:4])[0]
        offset = 4
    elif marked == 127:
        if len(data) < 10:
            raise ChromeError("short websocket frame")
        length = struct.unpack("!Q", data[2:10])[0]
        offset = 10
    else:
        length = marked
    if data[1] & 0x80:
        mask = data[offset:offset + 4]
        offset += 4
        payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(data[offset:offset + length]))
    else:
        payload = data[offset:offset + length]
    return opcode, payload


def value_from_evaluate(result: dict) -> str:
    if result.get("exceptionDetails"):
        details = result.get("exceptionDetails")
        text = ""
        if isinstance(details, dict):
            text = str(details.get("text") or details.get("exception") or "")
        raise ChromeError(text or "Page script failed")
    remote = result.get("result") or {}
    if not isinstance(remote, dict):
        remote = {}
    if remote.get("subtype") == "error":
        raise ChromeError(str(remote.get("description") or "Page script failed"))
    value = remote.get("value")
    if not isinstance(value, str) or not value.strip():
        raise ChromeError("The browser returned no data from the page script")
    return value


def _http_json(method: str, url: str, timeout: float = 5) -> Any:
    data = b"" if method in ("PUT", "POST") else None
    request = urllib.request.Request(url, data=data, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read().decode("utf-8", "replace")
    if not body.strip():
        return {}
    return json.loads(body)


def _debugger_is_chromium(info: dict) -> bool:
    browser = str(info.get("Browser") or "")
    return browser.startswith("Chrome/") or browser.startswith("Edg/") or "Edge" in browser


class WsClient:
    def __init__(self, url: str, timeout: float = 30) -> None:
        parsed = urlparse(url)
        if parsed.scheme != "ws" or not parsed.hostname:
            raise ChromeError("Browser did not provide a page debugger URL")
        port = parsed.port or 80
        path = parsed.path or "/"
        if parsed.query:
            path = path + "?" + parsed.query
        sock = socket.create_connection((parsed.hostname, port), timeout=timeout)
        sock.settimeout(timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (
            "GET %s HTTP/1.1\r\n"
            "Host: %s:%d\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            "Sec-WebSocket-Key: %s\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "\r\n"
        ) % (path, parsed.hostname, port, key)
        sock.sendall(request.encode("ascii"))
        raw = b""
        while b"\r\n\r\n" not in raw:
            chunk = sock.recv(4096)
            if not chunk:
                raise ChromeError("Debugger closed the connection")
            raw += chunk
            if len(raw) > 65536:
                raise ChromeError("Debugger handshake was too large")
        header, leftover = raw.split(b"\r\n\r\n", 1)
        text = header.decode("iso-8859-1", "replace")
        status_line = text.split("\r\n", 1)[0]
        if " 101 " not in status_line:
            raise ChromeError("Debugger refused the connection")
        accept = base64.b64encode(
            hashlib.sha1((key + _WS_GUID).encode("ascii")).digest()
        ).decode("ascii")
        if accept not in text:
            raise ChromeError("Debugger handshake did not match")
        self.sock = sock
        self._buf = leftover

    def send_text(self, text: str) -> None:
        self.sock.sendall(encode_client_frame(text, os.urandom(4)))

    def recv_text(self) -> str:
        while True:
            opcode, payload = self._read_frame()
            if opcode == 0x1:
                return payload.decode("utf-8")
            if opcode == 0x8:
                raise ChromeError("Debugger closed the page")
            if opcode == 0x9:
                self.sock.sendall(_pong_frame(payload))
                continue

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass

    def _read_exact(self, size: int) -> bytes:
        while len(self._buf) < size:
            chunk = self.sock.recv(max(4096, size - len(self._buf)))
            if not chunk:
                raise ChromeError("Debugger closed the connection")
            self._buf += chunk
        out, self._buf = self._buf[:size], self._buf[size:]
        return out

    def _read_frame(self) -> tuple[int, bytes]:
        header = self._read_exact(2)
        opcode = header[0] & 0x0F
        if header[1] & 0x80:
            raise ChromeError("Debugger sent a masked frame")
        length = header[1] & 0x7F
        if length == 126:
            length = struct.unpack("!H", self._read_exact(2))[0]
        elif length == 127:
            length = struct.unpack("!Q", self._read_exact(8))[0]
        payload = self._read_exact(length) if length else b""
        return opcode, payload


def _pong_frame(payload: bytes) -> bytes:
    header = bytearray([0x8A])
    length = len(payload)
    if length < 126:
        header.append(length)
    else:
        header.append(126)
        header.extend(struct.pack("!H", length))
    return bytes(header) + payload


class CdpPage:
    def __init__(self, ws: WsClient) -> None:
        self.ws = ws
        self._next = 0

    def call(self, method: str, params: Optional[dict] = None, timeout: int = 30) -> dict:
        started = time.perf_counter()
        outcome = "failed"
        try:
            result = self._invoke(method, params, timeout)
            outcome = "ok"
            return result
        finally:
            _record_browser_phase(method, started, outcome)

    def _invoke(self, method: str, params: Optional[dict], timeout: int) -> dict:
        self._next += 1
        message_id = self._next
        deadline = time.monotonic() + timeout
        self.ws.sock.settimeout(timeout)
        try:
            self.ws.send_text(json.dumps({
                "id": message_id,
                "method": method,
                "params": params or {},
            }))
        except (TimeoutError, socket.timeout) as exc:
            raise ChromeError("Browser command %s timed out while sending" % method) from exc
        except OSError as exc:
            raise ChromeError("Browser connection closed during %s" % method) from exc
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ChromeError("Browser command %s timed out after %ss" % (method, timeout))
            self.ws.sock.settimeout(remaining)
            try:
                message = json.loads(self.ws.recv_text())
            except (TimeoutError, socket.timeout) as exc:
                raise ChromeError("Browser command %s timed out after %ss" % (method, timeout)) from exc
            except OSError as exc:
                raise ChromeError("Browser connection closed during %s" % method) from exc
            if message.get("id") != message_id:
                continue
            if "error" in message:
                err = message["error"]
                text = err.get("message") if isinstance(err, dict) else str(err)
                raise ChromeError(text or "Browser command failed")
            result = message.get("result") or {}
            return result if isinstance(result, dict) else {}


class LiveConnector:
    """Launch or attach to the dedicated Chrome/Edge window."""

    def __init__(self) -> None:
        self.target_id = ""
        self.profile = ""
        self._ws: Optional[WsClient] = None
        self._browser: Optional[subprocess.Popen] = None
        self._browser_log: Optional[Any] = None

    def connect(self) -> CdpPage:
        self._ensure_browser()
        info = self._reuse_or_open_page()
        ws_url = str(info.get("webSocketDebuggerUrl") or "")
        if not ws_url.startswith("ws://"):
            raise ChromeError("Browser did not provide a page debugger URL")
        self.target_id = str(info.get("id") or "")
        self._save_target(self.target_id)
        started = time.perf_counter()
        try:
            self._ws = WsClient(ws_url)
        except ChromeError:
            _record_browser_phase("handshake", started, "failed")
            raise
        _record_browser_phase("handshake", started, "ok")
        return CdpPage(self._ws)

    def browser_exit_code(self) -> Optional[int]:
        process = self._browser
        if process is None:
            return None
        return process.poll()

    def close(self) -> None:
        target_id = self.target_id or self._load_target()
        if target_id:
            try:
                _http_json(
                    "GET",
                    "http://127.0.0.1:%d/json/close/%s" % (DEBUG_PORT, target_id),
                    timeout=2,
                )
            except (OSError, ValueError):
                pass
        if self._ws is not None:
            self._ws.close()
            self._ws = None
        self.target_id = ""
        self._save_target("")

    def quit_browser(self) -> None:
        """Close the page, then quit only the dedicated browser process."""
        self.close()
        profile = self.profile
        lines = _windows_pid_command_lines() if sys.platform == "win32" else []
        pid = pid_from_command_lines(lines, profile) if profile else 0
        if pid <= 0 and sys.platform == "win32":
            pid = dedicated_browser_pid(lines)
        terminate_pid(pid)
        log_file = self._browser_log
        self._browser_log = None
        if log_file is not None:
            try:
                log_file.close()
            except OSError:
                pass

    def _ensure_browser(self) -> None:
        kind, exe = _resolve_browser()
        profile = browser_profile_dir(kind, current_state_dir())
        self.profile = str(profile)
        decision = decide_launch(
            _port_is_open(),
            _profile_command_lines(),
            str(profile),
        )
        if decision == "busy":
            raise ChromeError(
                "The Grokbot-RedNote browser window is already open without a debugging port. "
                "Close that window, then search again. Your everyday Chrome or Edge window can stay open."
            )
        if decision == "attach":
            return
        profile.mkdir(parents=True, exist_ok=True)
        log_path = current_state_dir() / "browser.stderr.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_file = log_path.open("ab")
        kwargs = {
            "stdout": subprocess.DEVNULL,
            "stderr": log_file,
            "stdin": subprocess.DEVNULL,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = (
                subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            )
        else:
            kwargs["start_new_session"] = True
        try:
            self._browser = subprocess.Popen(launch_args(str(exe), str(profile)), **kwargs)
        except OSError:
            log_file.close()
            raise
        self._browser_log = log_file
        deadline = time.time() + 20
        while time.time() < deadline:
            if _port_is_open():
                return
            time.sleep(0.25)
        raise ChromeError(
            "Chrome or Edge did not open a debugging port. "
            "Close every Grokbot-RedNote browser window and search again."
        )

    def _reuse_or_open_page(self) -> dict:
        base = "http://127.0.0.1:%d" % DEBUG_PORT
        saved = self._load_target()
        try:
            pages = _http_json("GET", base + "/json/list", timeout=3)
        except (OSError, ValueError):
            pages = []
        chosen = pick_existing_page(pages, saved)
        if chosen is not None:
            return chosen
        try:
            created = _http_json("PUT", base + "/json/new?about:blank", timeout=5)
        except (OSError, ValueError) as exc:
            raise ChromeError("The browser did not open a page") from exc
        if isinstance(created, list):
            created = created[0] if created else {}
        if not isinstance(created, dict) or not created.get("webSocketDebuggerUrl"):
            raise ChromeError("The browser did not open a page")
        return created

    def _state_path(self) -> Path:
        return current_state_dir() / _PAGE_STATE

    def _load_target(self) -> str:
        try:
            data = json.loads(self._state_path().read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return ""
        if not isinstance(data, dict):
            return ""
        return str(data.get("target_id") or "")

    def _save_target(self, target_id: str) -> None:
        path = self._state_path()
        try:
            if not target_id:
                if path.exists():
                    path.unlink()
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps({"target_id": target_id}) + "\n",
                encoding="utf-8",
            )
        except OSError:
            pass


def _resolve_browser() -> tuple[str, Path]:
    environ = dict(os.environ)
    found: dict[str, Path] = {}
    groups = (
        ("chrome", chrome_candidates(environ)),
        ("edge", edge_candidates(environ)),
    )
    for kind, candidates in groups:
        for path in candidates:
            if path.is_file():
                found[kind] = path
                break
    kind = choose_browser(read_https_progid(), set(found))
    return kind, found[kind]


def _port_is_open() -> bool:
    try:
        info = _http_json("GET", "http://127.0.0.1:%d/json/version" % DEBUG_PORT, timeout=0.6)
    except (OSError, ValueError):
        return False
    if not isinstance(info, dict) or not _debugger_is_chromium(info):
        raise ChromeError(
            "Port %d is already in use by something other than Chrome or Edge." % DEBUG_PORT
        )
    return True


def debugger_has_page() -> bool:
    """True when the dedicated browser still has a window.

    An empty target list means the user already closed it. The process
    can still be listening. A failed lookup must not look like that.
    """
    try:
        pages = _http_json("GET", "http://127.0.0.1:%d/json/list" % DEBUG_PORT, timeout=0.6)
    except (OSError, ValueError):
        return True
    if not isinstance(pages, list):
        return True
    for page in pages:
        if isinstance(page, dict) and page.get("type") == "page":
            return True
    return False


def _profile_command_lines() -> list[str]:
    if sys.platform != "win32":
        return []
    script = (
        "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); "
        "Get-CimInstance Win32_Process | "
        "Where-Object { $_.Name -eq 'chrome.exe' -or $_.Name -eq 'msedge.exe' } | "
        "Select-Object -ExpandProperty CommandLine"
    )
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0:
        return []
    return [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]


def _windows_pid_command_lines() -> list[str]:
    script = (
        "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); "
        "Get-CimInstance Win32_Process | "
        "Where-Object { $_.Name -eq 'chrome.exe' -or $_.Name -eq 'msedge.exe' } | "
        "ForEach-Object { \"$($_.ProcessId) $($_.CommandLine)\" }"
    )
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0:
        return []
    return [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]


def wait_until_ready(page: Any, timeout: float, extra_settle: float, sleep: Any) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            loading = page_is_loading(page)
        except ChromeError:
            sleep(0.35)
            continue
        if not loading:
            sleep(extra_settle)
            try:
                if not page_is_loading(page):
                    return
            except ChromeError:
                pass
        sleep(0.35)
    sleep(extra_settle)


def page_is_loading(page: Any) -> bool:
    result = page.call("Runtime.evaluate", {
        "expression": "document.readyState",
        "returnByValue": True,
    })
    return (result.get("result") or {}).get("value") != "complete"


def execute_js_file(page: Any, js_path: Path) -> Any:
    if not js_path.is_file():
        raise ChromeError("Missing extractor: %s" % js_path)
    expression = js_path.read_text(encoding="utf-8")
    result = page.call(
        "Runtime.evaluate",
        {"expression": expression, "returnByValue": True},
        timeout=45,
    )
    raw = value_from_evaluate(result)
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ChromeError("Page script did not return JSON: %s" % raw[:400]) from exc


def apply_search_sort(page: Any) -> dict:
    try:
        result = execute_js_file(page, JS_APPLY_SEARCH_SORT)
    except Exception as exc:
        return {"ok": False, "applied": False, "error": str(exc)}
    if isinstance(result, dict):
        return result
    return {"ok": False, "applied": False, "error": "Unexpected filter script result"}


_SESSION_COOKIE = "web_session"
_SESSION_URLS = (
    "https://www.xiaohongshu.com/",
    "https://edith.xiaohongshu.com/",
    "https://www.rednote.com/",
)
_SIGN_IN = (
    "The sign-in window is already on screen. "
    "Finish signing in there. Do not open another window."
)


def pick_existing_page(pages: Any, saved_id: str) -> Optional[dict]:
    """Return a page already open in this profile, or None if there are none.

    A later search must keep the window the user signed in to. Opening a
    second window reads a page that does not have that sign-in.
    """
    if not isinstance(pages, list):
        return None
    candidates = []
    for page in pages:
        if not isinstance(page, dict):
            continue
        if page.get("type") != "page" or not page.get("webSocketDebuggerUrl"):
            continue
        candidates.append(page)
    if saved_id:
        for page in candidates:
            if page.get("id") == saved_id:
                return page
    if not candidates:
        return None

    def rank(page: dict) -> tuple:
        url = str(page.get("url") or "")
        login = "/login" in url or "login_mode=" in url or "passport.xiaohongshu" in url
        xhs = "xiaohongshu.com" in url or "rednote.com" in url
        if xhs and not login:
            return (0,)
        if xhs:
            return (1,)
        if url.startswith("http://") or url.startswith("https://"):
            return (2,)
        return (3,)

    candidates.sort(key=rank)
    return candidates[0]


def logged_in_cookie(cookies: Any) -> bool:
    """True when Xiaohongshu has stored a sign-in cookie in this profile."""
    return bool(cookie_sites(cookies))


def cookie_sites(cookies: Any) -> set:
    """Which sites already have a web_session in this profile.

    A cookie with no domain still counts as signed in. Domestic is preferred
    for that case. rednote.com is recorded only from its own domain.
    """
    sites = set()
    if not isinstance(cookies, list):
        return sites
    for cookie in cookies:
        if not isinstance(cookie, dict) or cookie.get("name") != _SESSION_COOKIE:
            continue
        if not str(cookie.get("value") or "").strip():
            continue
        domain = str(cookie.get("domain") or "").lower().lstrip(".")
        if "rednote.com" in domain:
            sites.add("international")
        else:
            sites.add("domestic")
    return sites


def choose_origin(sites: set) -> str:
    """Domestic first. The international site is the fallback for a sign-in that lives there."""
    if "domestic" in sites or "international" not in sites:
        return DOMESTIC_ORIGIN
    return INTERNATIONAL_ORIGIN


def read_cookie_sites(page: Any) -> set:
    try:
        result = page.call("Network.getCookies", {"urls": list(_SESSION_URLS)})
    except ChromeError:
        return set()
    if not isinstance(result, dict):
        return set()
    return cookie_sites(result.get("cookies"))


def has_login_session(page: Any) -> bool:
    return bool(read_cookie_sites(page))


STRUCTURE_MESSAGE = "页面结构可能变了"


def interpret_retrieval(data: dict) -> dict:
    """Separate a real empty screen from a page this reader can no longer parse.

    A sign-in wall is not a finished read. Notes collected before sign-in
    are dropped so they cannot be reported as a completed fetch.
    """
    if data.get("loginWall"):
        data["ok"] = False
        data["completed"] = False
        data["loginWall"] = True
        data["notes"] = []
        data["count"] = 0
        data.pop("structureChanged", None)
        data.pop("structureMessage", None)
        return data
    notes = data.get("notes") if isinstance(data.get("notes"), list) else []
    if notes:
        data["notes"] = notes
        data["count"] = len(notes)
        data["completed"] = True
        data["structureChanged"] = False
        return data
    if data.get("ok") is False or _page_unparsed(data):
        data["ok"] = False
        data["structureChanged"] = True
        data["structureMessage"] = STRUCTURE_MESSAGE
        data["completed"] = False
        data["notes"] = []
        data["count"] = 0
        return data
    data["notes"] = []
    data["count"] = 0
    data["completed"] = True
    data["structureChanged"] = False
    return data


def _page_unparsed(data: dict) -> bool:
    """True when an empty note list is not a feed this reader understands."""
    anchors = data.get("noteAnchorCount")
    if isinstance(anchors, int) and anchors > 0:
        return True
    expected = data.get("expectedFeed")
    if expected is False:
        return True
    # No feed marker at all: do not treat that silence as "nothing to show".
    return expected is None


def _page_snapshot(page: Any) -> dict:
    try:
        data = execute_js_file(page, JS_SEARCH)
    except ChromeError as exc:
        if initial_page_failed(exc):
            raise
        return {}
    return data if isinstance(data, dict) else {}


def _describe(data: dict, plan: dict, sort_filter: Optional[dict] = None) -> dict:
    data["keyword"] = plan["keyword"]
    data["retrieval"] = plan["mode"]
    sort = plan["sort"]
    if sort:
        data["sort"] = sort
        if sort_filter is not None:
            data["sort_filter"] = sort_filter
    if data.get("loginWall"):
        data["sign_in"] = _SIGN_IN
    return data


def _require_sign_in(page: Any, plan: dict, sleep: Any, place: Any) -> dict:
    """Not signed in. One page, then stop. This is not a completed read.

    A sign-in wall already on screen stays put. Otherwise open the domestic
    site so they can sign in. The search itself waits until the next call.
    """
    current = _page_snapshot(page)
    if not current.get("loginWall"):
        page.call("Page.navigate", {"url": DOMESTIC_ORIGIN + "/"})
        wait_until_ready(page, SEARCH_READY_TIMEOUT, 1.0, sleep)
        try:
            loaded = execute_js_file(page, JS_SEARCH)
        except ChromeError:
            loaded = {"ok": False}
        current = loaded if isinstance(loaded, dict) else {"ok": False}
    current["loginWall"] = True
    current = interpret_retrieval(current)
    place(page, visible=True)
    return _describe(current, plan)


def run_page_search(page: Any, keyword: str, sort: Optional[str], sleep: Any, place: Any) -> dict:
    """One retrieval on an already connected page. `place` shows or hides that window.

    A page that is still on the sign-in wall stays where it is. Navigating
    it away, or hiding it, drops the sign-in the user just finished.
    Search does not start until this profile has a sign-in cookie.
    """
    sites = read_cookie_sites(page)
    plan = plan_retrieval(keyword, sort, choose_origin(sites))
    if plan["mode"] == "search" and not plan["keyword"]:
        raise ChromeError("Type a keyword first")
    try:
        page.call("Page.enable")
    except ChromeError:
        pass
    if not sites:
        return _require_sign_in(page, plan, sleep, place)
    url = plan["url"]
    sort = plan["sort"]
    place(page, visible=False)
    page.call("Page.navigate", {"url": url})
    wait_until_ready(page, SEARCH_READY_TIMEOUT, 2.0, sleep)
    sort_filter = None
    if plan["mode"] == "search" and sort == "likes":
        sort_filter = apply_search_sort(page)
        sleep(SEARCH_SORT_SETTLE)
    try:
        page.call("Runtime.evaluate", {
            "expression": "window.scrollTo(0, 900); true;",
            "returnByValue": True,
        })
        sleep(1.4)
    except ChromeError:
        pass
    data = execute_js_file(page, JS_SEARCH)
    if not isinstance(data, dict):
        raise ChromeError("Unexpected search result")
    data = interpret_retrieval(data)
    place(page, visible=bool(data.get("loginWall")))
    return _describe(data, plan, sort_filter)


class WindowsChromeSession:
    def __init__(self, connector: Any = None, sleep: Any = None) -> None:
        self.connector = connector if connector is not None else LiveConnector()
        self._sleep = sleep or time.sleep

    def quit_browser(self) -> None:
        try:
            quitter = getattr(self.connector, "quit_browser", None)
            if quitter is not None:
                quitter()
                return
            self.connector.close()
        except Exception:
            pass

    def close_window(self) -> None:
        self.quit_browser()

    def open_note(self, url: str) -> None:
        """Open a note in this profile and leave the browser running.

        Search quits its window when it is done. A note the user is reading
        stays up, in the same profile, so the saved sign-in is the one they see.
        """
        page = self.connector.connect()
        open_note_page(page, url, place_browser_window)

    def search(self, keyword: str, sort: Optional[str] = None) -> dict:
        page = self.connector.connect()
        try:
            data = run_page_search(page, keyword, sort, self._sleep, place_browser_window)
        except Exception as exc:
            code = self.connector.browser_exit_code()
            self.quit_browser()
            if code is not None:
                raise ChromeError(with_browser_exit(str(exc), code)) from exc
            raise
        if should_quit_search_browser(data):
            self.quit_browser()
        return data
