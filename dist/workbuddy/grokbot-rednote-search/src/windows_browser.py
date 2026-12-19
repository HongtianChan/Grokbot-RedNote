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
import ntpath
import os
import re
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

from account import load_account, merge_account, parse_profile_href, remember_account
from search_query import (
    ChromeError,
    DOMESTIC_ORIGIN,
    INTERNATIONAL_ORIGIN,
    JS_APPLY_SEARCH_SORT,
    JS_OPEN_LIBRARY_TAB,
    JS_READ_ACCOUNT,
    JS_SEARCH,
    SEARCH_READY_TIMEOUT,
    SEARCH_SORT_SETTLE,
    attach_likes_count,
    plan_retrieval,
    sort_notes_by_likes,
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


def _listener_process() -> tuple:
    """Look up only the IPv4 loopback listener. Reject ambiguous owners."""
    def output(*args):
        return subprocess.check_output(args, stderr=subprocess.DEVNULL,
                                       encoding="utf-8", timeout=8).strip()

    if sys.platform == "darwin":
        pid = int(output("/usr/sbin/lsof", "-nP", "-t", "-a",
                         "-i4TCP@127.0.0.1:%d" % DEBUG_PORT, "-sTCP:LISTEN"))
        command = output("/bin/ps", "-ww", "-p", str(pid), "-o", "command=")
        return pid, command.partition(" --")[0], command
    if sys.platform == "win32":
        script = (
            "$ErrorActionPreference='Stop'; "
            "[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false); "
            "$owners=@(Get-NetTCPConnection -LocalAddress 127.0.0.1 "
            "-LocalPort %d -State Listen | Select-Object -ExpandProperty OwningProcess -Unique); "
            "if ($owners.Count -ne 1) { exit 1 }; "
            'Get-CimInstance Win32_Process -Filter "ProcessId=$($owners[0])" | '
            "Select-Object ProcessId,ExecutablePath,CommandLine | ConvertTo-Json -Compress"
        ) % DEBUG_PORT
        row = json.loads(output("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script))
        return int(row["ProcessId"]), row["ExecutablePath"], row["CommandLine"]
    raise ValueError("Unsupported platform")


def verified_listener(profile: str) -> int:
    """Accept the exact argument forms emitted by our two launchers."""
    try:
        pid, exe, command = _listener_process()
        if pid <= 0 or not profile or not exe or not command:
            return 0
        edge = ntpath.basename(profile) == "Edge"
        if sys.platform == "win32":
            if ntpath.basename(exe).lower() != ("msedge.exe" if edge else "chrome.exe"):
                return 0
            prefix = subprocess.list2cmdline(launch_args(exe, profile)[:3])
            if not (command + " ").startswith(prefix + " "):
                return 0
        elif sys.platform == "darwin":
            name = "Microsoft Edge" if edge else "Google Chrome"
            if not exe.endswith("/%s.app/Contents/MacOS/%s" % (name, name)):
                return 0
            args = command.split(" --")[1:]
            if "user-data-dir=" + profile not in args or "remote-debugging-port=%d" % DEBUG_PORT not in args:
                return 0
        else:
            return 0
        # Reject helper processes and duplicate switches overriding the launch flags.
        for flag, expected in (("user-data-dir", 1), ("remote-debugging-port", 1), ("type", 0)):
            pattern = r'(?:^|[\s"])[-/]{1,2}' + flag + r'(?:=|\s|$)'
            if len(re.findall(pattern, command, re.I)) != expected:
                return 0
        return pid
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
        return 0


def require_listener(profile: str) -> int:
    pid = verified_listener(profile)
    if not pid:
        raise ChromeError(
            "Cannot verify port %d belongs to the dedicated Grokbot-RedNote browser. "
            "No browser was attached or closed. Leave your everyday browser open." % DEBUG_PORT
        )
    return pid


def decide_launch(port_open: bool, command_lines: list, profile: str) -> str:
    """Return 'attach', 'busy', or 'launch'."""
    if port_open:
        require_listener(profile)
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


def should_quit_search_browser(data: dict) -> bool:
    """A sign-in window stays. A profile waiting for a hand-clicked tab stays too."""
    if data.get("loginWall") or data.get("needsTab"):
        return False
    return True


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
    try:
        page.call("Page.bringToFront")
    except ChromeError:
        pass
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
        if parsed.scheme != "ws" or parsed.hostname != "127.0.0.1" or parsed.port != DEBUG_PORT:
            raise ChromeError("Debugger URL does not match the local browser port")
        port = DEBUG_PORT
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
        pid = verified_listener(self.profile) if self.profile else 0
        if pid:
            self.close()
            if verified_listener(self.profile) == pid:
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
                require_listener(self.profile)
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


def execute_expression(page: Any, expression: str) -> Any:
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


def execute_js_file(page: Any, js_path: Path, *, library: bool = False) -> Any:
    if not js_path.is_file():
        raise ChromeError("Missing extractor: %s" % js_path)
    source = js_path.read_text(encoding="utf-8")
    if js_path == JS_SEARCH:
        source = "((libraryRead) => { return " + source + "\n})(" + json.dumps(library) + ")"
    return execute_expression(page, source)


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

    A cookie with no domain still counts as signed in and is treated as
    domestic for classification. rednote.com is recorded only from its
    own domain. Which origin to open is decided by choose_origin.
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


def origin_from_hint(url: str) -> Optional[str]:
    """Map a saved profile or page URL to a site origin, or None."""
    host = (urlparse((url or "").strip()).hostname or "").lower()
    if host == "rednote.com" or host.endswith(".rednote.com"):
        return INTERNATIONAL_ORIGIN
    if host == "xiaohongshu.com" or host.endswith(".xiaohongshu.com"):
        return DOMESTIC_ORIGIN
    return None


def choose_origin(sites: set, profile_url: str = "", page_url: str = "") -> str:
    """Follow the site this profile is signed into.

    One cookie site wins. When both domestic and international sessions
    exist, prefer the saved account profile host, then the current page
    host. Fall back to domestic only when neither hint names a site.
    """
    has_domestic = "domestic" in sites
    has_international = "international" in sites
    if has_international and not has_domestic:
        return INTERNATIONAL_ORIGIN
    if has_domestic and not has_international:
        return DOMESTIC_ORIGIN
    if has_domestic and has_international:
        for hint in (profile_url, page_url):
            picked = origin_from_hint(hint)
            if picked:
                return picked
        return DOMESTIC_ORIGIN
    return DOMESTIC_ORIGIN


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
    if plan.get("mode") == "library" and plan.get("tab"):
        data["library"] = plan["tab"]
    if data.get("loginWall"):
        data["sign_in"] = _SIGN_IN
    return data


def _mark_unparsed(data: dict) -> dict:
    data["ok"] = False
    data["structureChanged"] = True
    data["structureMessage"] = STRUCTURE_MESSAGE
    data["completed"] = False
    data["notes"] = []
    data["count"] = 0
    return data


def _recognized_count(data: dict) -> int:
    notes = data.get("notes")
    return len(notes) if isinstance(notes, list) else 0


def _library_incomplete(data: dict) -> bool:
    """True when the page still shows more note cards than we could read.

    A single missing distinct id is meaningful. Card counts can include
    a duplicate, and raw anchors are only a fallback for older extractors.
    """
    recognized = _recognized_count(data)
    if recognized <= 0:
        return False
    cards = data.get("cardCount")
    if isinstance(cards, int) and cards >= recognized + 2:
        return True
    linked = data.get("linkedNoteCount")
    if isinstance(linked, int):
        return linked > recognized
    anchors = data.get("noteAnchorCount")
    if isinstance(anchors, int) and anchors >= recognized * 4 and anchors >= recognized + 8:
        return True
    return False


def _mark_partial(data: dict) -> dict:
    recognized = _recognized_count(data)
    cards = data.get("cardCount")
    linked = data.get("linkedNoteCount")
    shown = max(cards if isinstance(cards, int) else 0, linked if isinstance(linked, int) else 0)
    data["recognized"] = recognized
    data["partial"] = True
    data["completed"] = False
    data["hint"] = "页上有 %s 张卡片，只认出 %s 条" % (shown, recognized)
    data["hint_en"] = (
        "The page shows %s cards and only %s were recognized." % (shown, recognized)
    )
    return data


def finish_library_read(data: dict, tab_applied: bool) -> dict:
    """An open tab with no cards is empty. Cards we cannot read are not.

    Profile pages do not use the discover feed markers, so an empty tab would
    otherwise look like a page this reader can no longer parse. Visible cards
    with no recognizable note link are a structure change, not an empty collection.
    """
    if not isinstance(data, dict):
        data = {}
    interpreted = interpret_retrieval(data)
    if interpreted.get("loginWall"):
        return interpreted
    if not tab_applied:
        return _mark_unparsed(interpreted)
    if interpreted.get("notes"):
        if _library_incomplete(interpreted):
            return _mark_partial(interpreted)
        interpreted["recognized"] = _recognized_count(interpreted)
        return interpreted
    cards = interpreted.get("cardCount")
    if isinstance(cards, int) and cards > 0:
        return _mark_unparsed(interpreted)
    anchors = interpreted.get("noteAnchorCount")
    if isinstance(anchors, int) and anchors > 0:
        return interpreted
    if not isinstance(anchors, int):
        return interpreted
    interpreted["ok"] = True
    interpreted["structureChanged"] = False
    interpreted.pop("structureMessage", None)
    interpreted["completed"] = True
    interpreted["notes"] = []
    interpreted["count"] = 0
    return interpreted


def _read_account(page: Any) -> dict:
    try:
        data = execute_js_file(page, JS_READ_ACCOUNT)
    except ChromeError:
        return {}
    return data if isinstance(data, dict) else {}


def _capture_account(page: Any, directory: Path) -> None:
    """Remember a newer profile link when the signed-in page is already showing one."""
    seen = _read_account(page)
    if not seen or seen.get("loginWall"):
        return
    saved = load_account(directory)
    merged = merge_account(saved, seen)
    if not merged.get("user_id") or not merged.get("profile_url"):
        return
    if merged == saved:
        return
    remember_account(merged, directory)


_TAB_NAMES = {
    "collects": ("收藏", "Saves", "Saved"),
    "likes": ("点赞", "喜欢", "赞过", "Likes", "Liked"),
}
_NOTE_TAB_NAMES = ("笔记", "Notes", "Posts")


def _profile_id(url: str) -> str:
    return parse_profile_href(url).get("user_id", "")


def _page_url(page: Any) -> str:
    try:
        value = execute_expression(page, "JSON.stringify(location.href)")
    except ChromeError:
        return ""
    return value if isinstance(value, str) else ""


def _landed_on_user(seen: dict, user_id: str) -> bool:
    if not seen or not user_id:
        return False
    if str(seen.get("pageUserId") or "") == user_id:
        return True
    return _profile_id(str(seen.get("pageUrl") or "")) == user_id


def _on_saved_profile(page: Any, seen: dict, user_id: str, active_origin: Optional[str]) -> bool:
    """True when this window is already that person's profile.

    The collects tab does not change the address, so a reload always
    puts 笔记 back in front. Stay when either the page script or the
    address bar already shows this user.
    """
    if _landed_on_user(seen, user_id):
        return True
    url = _page_url(page)
    if active_origin and origin_from_hint(url) != active_origin:
        return False
    return bool(user_id) and _profile_id(url) == user_id


def _pin_top(page: Any) -> None:
    """Put the page back at its first card. Never scroll it downward."""
    try:
        page.call("Runtime.evaluate", {
            "expression": "window.scrollTo(0, 0); true;",
            "returnByValue": True,
        })
    except ChromeError:
        pass


def _screen_signature(data: dict) -> tuple:
    notes = data.get("notes") if isinstance(data.get("notes"), list) else []
    identity = []
    for note in notes:
        if isinstance(note, dict):
            identity.append(str(note.get("id") or note.get("url") or note.get("title") or ""))
    return tuple(identity)


def _read_library_top(page: Any, sleep: Any) -> dict:
    """Read the first screen of a likes or collects tab from the top.

    Those lists are newest-first and virtualized. Scrolling down drops the
    newest cards out of the DOM, so this path stays at scroll 0. Two matching
    reads mean the top cards have settled. A list that never changes still
    waits long enough for the tab paint to replace the previous one.
    """
    _pin_top(page)
    previous = None
    latest = None
    changed = False
    for attempt in range(6):
        sleep(0.35)
        _pin_top(page)
        try:
            data = execute_js_file(page, JS_SEARCH, library=True)
        except ChromeError:
            continue
        if not isinstance(data, dict):
            continue
        latest = data
        signature = _screen_signature(data)
        if previous is not None and signature != previous:
            changed = True
        stable = previous is not None and signature == previous
        previous = signature
        if stable and signature and (changed or attempt >= 4):
            return data
        if stable and not signature and attempt >= 4:
            return data
    if isinstance(latest, dict):
        return latest
    raise ChromeError("Unexpected library result")


def present_retrieved_notes(data: dict, plan: dict) -> dict:
    """Keep library order. Rank a likes search. A short library read stays short."""
    notes = data.get("notes") if isinstance(data.get("notes"), list) else []
    notes = attach_likes_count(notes)
    sort_key = plan.get("sort")
    if sort_key == "likes" and plan.get("mode") != "library":
        notes = sort_notes_by_likes(notes)
    data["notes"] = notes
    data["count"] = len(notes)
    data["stopped"] = True
    if data.get("partial"):
        data["recognized"] = len(notes)
        data["stop"] = "partial_screen"
        data["completed"] = False
    else:
        data["stop"] = "first_screen"
        data["completed"] = True
    if sort_key and plan.get("mode") != "library":
        data["sort"] = sort_key
    return data


_LIBRARY_HINTS = {
    "collects": (
        "个人主页已经打开了。请在那个窗口里点一下「收藏」，点好后再跟我说一次。",
        "The profile window is open. Click 收藏 there, then ask again.",
    ),
    "likes": (
        "个人主页已经打开了。请在那个窗口里点一下「点赞」或「喜欢」，点好后再跟我说一次。",
        "The profile window is open. Click 点赞 or 喜欢 there, then ask again.",
    ),
}


def _public_selected(state: dict) -> str:
    name = str((state or {}).get("selected") or "").strip()
    allowed = set(_NOTE_TAB_NAMES)
    for names in _TAB_NAMES.values():
        allowed.update(names)
    return name if name in allowed else ""


def _tab_ready(state: dict, tab: str) -> bool:
    """A collection is real only when that tab itself is the selected one."""
    return _public_selected(state) in _TAB_NAMES.get(tab, ())


def read_library_tab(page: Any, tab: str, act: str = "read") -> dict:
    """Read the profile tab. `click` presses that tab once, never a note button."""
    if tab not in _LIBRARY_HINTS:
        return {"ok": False, "applied": False, "selected": "", "clicked": ""}
    if act not in ("read", "click"):
        act = "read"
    if not JS_OPEN_LIBRARY_TAB.is_file():
        return {
            "ok": False,
            "applied": False,
            "selected": "",
            "clicked": "",
            "error": "Missing library tab script",
        }
    expression = (
        JS_OPEN_LIBRARY_TAB.read_text(encoding="utf-8")
        .replace("__LIBRARY_TAB__", tab)
        .replace("__LIBRARY_ACT__", act)
    )
    if "__LIBRARY_TAB__" in expression or "__LIBRARY_ACT__" in expression:
        return {"ok": False, "applied": False, "selected": "", "clicked": ""}
    try:
        result = execute_expression(page, expression)
    except ChromeError as exc:
        return {"ok": False, "applied": False, "selected": "", "clicked": "", "error": str(exc)}
    if isinstance(result, dict):
        result["selected"] = _public_selected(result)
        return result
    return {"ok": False, "applied": False, "selected": "", "clicked": ""}


def _needs_tab(plan: dict, selected: str = "") -> dict:
    hint, hint_en = _LIBRARY_HINTS.get(plan.get("tab") or "", ("", ""))
    return {
        "ok": False,
        "needsTab": True,
        "completed": False,
        "notes": [],
        "count": 0,
        "stop": "needs_tab",
        "hint": hint,
        "hint_en": hint_en,
        "selected": _public_selected({"selected": selected}),
    }


def _account_unknown(_plan: dict) -> dict:
    return {
        "ok": False,
        "accountUnknown": True,
        "completed": False,
        "notes": [],
        "count": 0,
        "stop": "account_unknown",
    }


def _library_account(page: Any, active_origin: Optional[str]) -> dict:
    seen = _read_account(page)
    if active_origin:
        if origin_from_hint(seen.get("profileUrl") or "") != active_origin:
            seen["profileUrl"] = ""
        if origin_from_hint(seen.get("pageUrl") or "") != active_origin:
            seen["pageUrl"] = ""
            seen["pageUserId"] = ""
    return seen


def _open_saved_profile(page: Any, record: dict, origin: str, sleep: Any, directory: Path, active_origin: Optional[str]) -> tuple:
    """Open the remembered profile. One refresh if a stale token leaves that page."""
    target = record.get("profile_url") or ""
    user_id = record.get("user_id") or ""
    page.call("Page.navigate", {"url": target})
    wait_until_ready(page, SEARCH_READY_TIMEOUT, 1.0, sleep)
    seen = _library_account(page, active_origin)
    if seen.get("loginWall"):
        return merge_account(record, seen), seen
    merged = merge_account(record, seen)
    if _landed_on_user(seen, user_id):
        if merged.get("profile_url"):
            remember_account(merged, directory)
        return merged, seen
    page.call("Page.navigate", {"url": origin + "/explore"})
    wait_until_ready(page, SEARCH_READY_TIMEOUT, 1.0, sleep)
    seen = _library_account(page, active_origin)
    if seen.get("loginWall"):
        return merge_account(record, seen), seen
    merged = merge_account(record, seen)
    refreshed = merged.get("profile_url") or ""
    if not refreshed or refreshed == target:
        return merged, seen
    remember_account(merged, directory)
    page.call("Page.navigate", {"url": refreshed})
    wait_until_ready(page, SEARCH_READY_TIMEOUT, 1.0, sleep)
    seen = _library_account(page, active_origin)
    merged = merge_account(merged, seen)
    if merged.get("profile_url"):
        remember_account(merged, directory)
    return merged, seen


def _open_library_tab(page: Any, tab: str, sleep: Any) -> dict:
    """Click the requested profile tab once, then wait until it is selected.

    笔记 stays the default after a reload, and the address does not change
    when the tab does. An unconfirmed tab is not an empty collection.
    """
    state = read_library_tab(page, tab, "read")
    if _tab_ready(state, tab):
        return state
    clicked = read_library_tab(page, tab, "click")
    if not clicked.get("clicked"):
        return state if state.get("selected") else clicked
    for _attempt in range(4):
        sleep(0.45)
        state = read_library_tab(page, tab, "read")
        if _tab_ready(state, tab):
            return state
    return state


def run_page_library(page: Any, plan: dict, sites: set, sleep: Any, place: Any, directory: Path) -> dict:
    """Open the remembered profile and read the collects or likes tab.

    The service clicks that profile tab once. It does not click a note's
    收藏 button. If the tab cannot be confirmed, the window stays so the
    user can click it. A page already on this profile is not reloaded.
    The read goes back to the top of that list and does not scroll down.
    """
    place(page, visible=False)
    saved = load_account(directory)
    origin = choose_origin(sites, saved.get("profile_url") or "", _page_url(page))
    active_origin = origin if len(sites) == 1 else None
    if active_origin and saved and origin_from_hint(saved["profile_url"]) != active_origin:
        # Ignore even a login wall or self link left on the stale site.
        saved = {}
        seen = {}
    else:
        seen = _library_account(page, active_origin)
    if seen.get("loginWall"):
        return _require_sign_in(page, plan, sleep, place, directory, active_origin)
    merged = merge_account(saved, seen)
    if merged.get("profile_url") and merged != saved:
        remember_account(merged, directory)
    if not merged.get("profile_url"):
        page.call("Page.navigate", {"url": origin + "/explore"})
        wait_until_ready(page, SEARCH_READY_TIMEOUT, 1.0, sleep)
        seen = _library_account(page, active_origin)
        if seen.get("loginWall"):
            return _require_sign_in(page, plan, sleep, place, directory, active_origin)
        merged = merge_account(merged, seen)
        if merged.get("profile_url"):
            remember_account(merged, directory)
    if not merged.get("profile_url"):
        return _describe(_account_unknown(plan), plan)
    user_id = merged.get("user_id") or ""
    if not _on_saved_profile(page, seen, user_id, active_origin):
        merged, seen = _open_saved_profile(page, merged, origin, sleep, directory, active_origin)
        if seen.get("loginWall"):
            return _require_sign_in(page, plan, sleep, place, directory, active_origin)
        if not _on_saved_profile(page, seen, merged.get("user_id") or "", active_origin):
            missed = finish_library_read({"ok": False, "notes": [], "expectedFeed": False}, False)
            return _describe(missed, plan)
    tab = plan.get("tab") or ""
    state = _open_library_tab(page, tab, sleep)
    if not _tab_ready(state, tab):
        place(page, visible=True)
        return _describe(_needs_tab(plan, _public_selected(state)), plan)
    data = _read_library_top(page, sleep)
    data = finish_library_read(data, True)
    data["selected"] = _public_selected(state)
    place(page, visible=bool(data.get("loginWall")))
    return _describe(data, plan)


def _require_sign_in(page: Any, plan: dict, sleep: Any, place: Any, state_dir: Optional[Path] = None,
                     active_origin: Optional[str] = None) -> dict:
    """Not signed in. One page, then stop. This is not a completed read.

    A sign-in wall already on screen stays put. Otherwise open the site that
    matches a saved account when one exists, else the domestic site, so they
    can sign in. The search itself waits until the next call.
    """
    current = _page_snapshot(page)
    if not current.get("loginWall"):
        directory = Path(state_dir) if state_dir is not None else current_state_dir()
        saved = load_account(directory)
        start = active_origin or origin_from_hint(saved.get("profile_url") or "") or DOMESTIC_ORIGIN
        page.call("Page.navigate", {"url": start + "/"})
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


def run_page_search(
    page: Any,
    keyword: str,
    sort: Optional[str],
    sleep: Any,
    place: Any,
    state_dir: Optional[Path] = None,
) -> dict:
    """One retrieval on an already connected page. `place` shows or hides that window.

    A page that is still on the sign-in wall stays where it is. Navigating
    it away, or hiding it, drops the sign-in the user just finished.
    Search does not start until this profile has a sign-in cookie.
    """
    directory = Path(state_dir) if state_dir is not None else current_state_dir()
    sites = read_cookie_sites(page)
    saved = load_account(directory)
    plan = plan_retrieval(
        keyword,
        sort,
        choose_origin(sites, saved.get("profile_url") or "", _page_url(page)),
    )
    if plan["mode"] == "search" and not plan["keyword"]:
        raise ChromeError("Type a keyword first")
    try:
        page.call("Page.enable")
    except ChromeError:
        pass
    if not sites:
        return _require_sign_in(page, plan, sleep, place, directory)
    if plan["mode"] == "library":
        return run_page_library(page, plan, sites, sleep, place, directory)
    url = plan["url"]
    sort = plan["sort"]
    place(page, visible=False)
    page.call("Page.navigate", {"url": url})
    wait_until_ready(page, SEARCH_READY_TIMEOUT, 2.0, sleep)
    _capture_account(page, directory)
    sort_filter = None
    if plan["mode"] == "search" and sort == "likes":
        sort_filter = apply_search_sort(page)
        sleep(SEARCH_SORT_SETTLE)
    _pin_top(page)
    # Allow in-view lazy cards to paint without requesting another screen.
    sleep(1.4)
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
        self._note_page = page
        open_note_page(page, url, place_browser_window)

    def focus_browser(self) -> None:
        """Bring this profile's note window forward. Not the everyday browser."""
        page = getattr(self, "_note_page", None)
        if page is None:
            return
        try:
            page.call("Page.bringToFront")
        except ChromeError:
            pass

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
