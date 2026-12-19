#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Local bridge: one Xiaohongshu search, then stop."""
from __future__ import annotations

import argparse
import json
import signal
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlparse

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from search_query import (  # noqa: E402
    ChromeError,
    library_keyword,
    normalize_library_tab,
    parse_likes_count,
    plan_retrieval,
)
from note_urls import publicize_payload, resolve_go_location, use_go_store  # noqa: E402
from platform_host import current_state_dir, focus_companion, grok_bot_pid, host_has_quit  # noqa: E402
from rate_limit import (  # noqa: E402
    RateLimitError,
    consume_search,
    release_search,
    set_cli_dev,
    status_payload,
)
from windows_browser import _port_is_open, debugger_has_page, present_retrieved_notes  # noqa: E402

if sys.platform == "win32":
    from windows_browser import WindowsChromeSession as ChromeSession  # noqa: E402
else:
    from chrome_session import ChromeSession  # noqa: E402

SERVICE_HOST = "127.0.0.1"
SERVICE_PORT = 18765
IDLE_EXIT_SECONDS = 5 * 60
# A QR or SMS sign-in can sit there for minutes. Past this, nobody is
# coming back, so the browser is released instead of running all day.
SIGN_IN_EXIT_SECONDS = 15 * 60
HISTORY_CAP = 20
_AWAKE_PATHS = {"/search", "/browse", "/library", "/go", "/clear-results", "/clear-records"}
ROOT = SRC_DIR.parent
AVATAR_DIR = ROOT / "avatar"
_MEDIA = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
}

_lock = threading.Lock()
_session = ChromeSession()
_activity_lock = threading.Lock()
_touch_lock = threading.Lock()
_hold_lock = threading.Lock()
_stop_lock = threading.Lock()
_last_touch = 0.0
_login_hold = False
_note_hold = False
_sign_in_since = 0.0
_host_pid = 0
_stopped = False
_force_stop = False
_inflight_lock = threading.Lock()
_inflight = 0
_activity: Optional[str] = None
_activity_keyword = ""
_error_lock = threading.Lock()
_last_error = ""
_results_lock = threading.Lock()
_records: list[dict] = []
_last_results = {
    "ok": True,
    "revision": 0,
    "query": "",
    "keyword": "",
    "count": 0,
    "notes": [],
}


def note_request(now: Optional[float] = None) -> None:
    global _last_touch
    with _touch_lock:
        _last_touch = time.monotonic() if now is None else now


def _last_request_at() -> float:
    with _touch_lock:
        return _last_touch


def _is_busy() -> bool:
    with _activity_lock:
        return _activity is not None


def _set_login_hold(holding: bool) -> None:
    global _login_hold, _sign_in_since
    with _hold_lock:
        _login_hold = holding
        # A new search that is still on the sign-in page means the user
        # is still there, so the abandon clock starts over.
        _sign_in_since = time.monotonic() if holding else 0.0


def _login_holding() -> bool:
    with _hold_lock:
        return _login_hold


def _set_note_hold(holding: bool) -> None:
    global _note_hold
    with _hold_lock:
        _note_hold = holding


def _note_holding() -> bool:
    with _hold_lock:
        return _note_hold


def _sign_in_age(now: float) -> float:
    with _hold_lock:
        if not _login_hold or _sign_in_since <= 0:
            return 0.0
        return now - _sign_in_since


def keeps_service_awake(target: str) -> bool:
    """Search and note clicks are work. Status polls are not.

    The companion asks for /status several times a second. Counting that
    as work would leave the service running after the user has stopped.
    """
    path = urlparse(target).path.rstrip("/") or "/"
    return path in _AWAKE_PATHS


def service_should_exit(
    now: float,
    last_touch: float,
    busy: bool,
    idle_after: float,
    open_requests: int = 0,
    signing_in: bool = False,
    sign_in_for: float = 0.0,
    sign_in_limit: float = SIGN_IN_EXIT_SECONDS,
    reading: bool = False,
    host_alive: bool = False,
) -> bool:
    """True when nobody is searching and no sign-in or note window is in use.

    While Grok Bot itself is still open, stay up. A note link in that chat
    is clicked later, and nothing else is listening for it.
    """
    if busy or open_requests > 0:
        return False
    if reading:
        return False
    if host_alive:
        return False
    if signing_in:
        return sign_in_for >= sign_in_limit
    return (now - last_touch) >= idle_after


def windowless_browser_should_quit(busy: bool, port_open: bool, has_page: bool) -> bool:
    """The last window is gone, but the dedicated browser process is still up."""
    if busy or not port_open:
        return False
    return not has_page


def host_quit_should_stop(host_quit: bool, reading: bool) -> bool:
    """Grok Bot leaving stops the service, unless a note window is still open."""
    if reading:
        return False
    return host_quit


def _begin_request() -> None:
    global _inflight
    with _inflight_lock:
        _inflight += 1


def _end_request() -> None:
    global _inflight
    with _inflight_lock:
        if _inflight > 0:
            _inflight -= 1


def _open_requests() -> int:
    with _inflight_lock:
        return _inflight


def _sign_in_browser_open() -> bool:
    try:
        return _port_is_open()
    except ChromeError:
        return False


def _page_still_open(port_open: bool) -> bool:
    """A failed lookup is treated as still open, so a blip does not kill the browser."""
    if not port_open:
        return False
    try:
        return debugger_has_page()
    except ChromeError:
        return True


def _release_owned_browser() -> None:
    """Quit the dedicated browser. Its sign-in stays in the profile directory.

    Leaving the process running after this service exits is what made the
    window unclosable: no window left, and no Dock icon of its own.
    """
    _session.quit_browser()


def _stop_service(server: ThreadingHTTPServer) -> None:
    global _stopped
    with _stop_lock:
        if _stopped:
            return
        _stopped = True
    _release_owned_browser()
    threading.Thread(target=server.shutdown, daemon=True).start()


def _process_lines() -> Optional[list]:
    """Running processes as 'pid command'. None when the listing failed."""
    if sys.platform == "win32":
        script = (
            "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); "
            "Get-CimInstance Win32_Process | "
            "ForEach-Object { \"$($_.ProcessId) $($_.ExecutablePath) $($_.CommandLine)\" }"
        )
        argv = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script]
    else:
        argv = ["ps", "-ax", "-o", "pid=,command="]
    try:
        result = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0 or result.stdout is None:
        return None
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def _capture_host() -> None:
    """Remember Grok Bot when it is already open. Quitting it ends this service."""
    global _host_pid
    lines = _process_lines()
    _host_pid = grok_bot_pid(lines or []) if lines is not None else 0


def _idle_watch(server: ThreadingHTTPServer) -> None:
    while True:
        time.sleep(1)
        now = time.monotonic()
        browser_open = _sign_in_browser_open()
        # Closing the window does not quit Chrome. Release that process.
        if windowless_browser_should_quit(_is_busy(), browser_open, _page_still_open(browser_open)):
            _set_login_hold(False)
            _set_note_hold(False)
            _session.quit_browser()
            browser_open = _sign_in_browser_open()
        # The user closed the window. Nothing is waiting on it.
        if _note_holding() and not browser_open:
            _set_note_hold(False)
        if _login_holding() and not browser_open:
            _set_login_hold(False)
        reading = _note_holding()
        if _host_pid <= 0:
            _capture_host()
        host_quit = _host_pid > 0 and host_has_quit(_host_pid, _process_lines())
        # Leaving Grok Bot stops the service. An open note stays up,
        # and this process stays with it until that window is closed.
        if host_quit_should_stop(host_quit, reading):
            _set_login_hold(False)
            _stop_service(server)
            return
        signing_in = _login_holding()
        age = _sign_in_age(now)
        host_alive = _host_pid > 0 and not host_quit
        # Grok Bot is still open, so chat links still need this port.
        # An abandoned sign-in window can close without stopping that.
        if host_alive and signing_in and age >= SIGN_IN_EXIT_SECONDS:
            _set_login_hold(False)
            _session.quit_browser()
            signing_in = False
        if _force_stop or service_should_exit(
            now,
            _last_request_at(),
            _is_busy(),
            IDLE_EXIT_SECONDS,
            _open_requests(),
            signing_in,
            age,
            reading=reading,
            host_alive=host_alive,
        ):
            # The sign-in was left open with nobody there. Release Chrome.
            if signing_in and age >= SIGN_IN_EXIT_SECONDS:
                _set_login_hold(False)
            _stop_service(server)
            return


def _set_activity(kind: Optional[str], keyword: str = "") -> None:
    global _activity, _activity_keyword
    with _activity_lock:
        _activity = kind
        _activity_keyword = keyword or ""


def _activity_payload() -> dict:
    with _activity_lock:
        kind = _activity
        keyword = _activity_keyword
    return {
        "busy": kind is not None,
        "searching": kind == "search",
        "activity": kind,
        "keyword": keyword,
    }


def _set_error(message: str = "") -> None:
    global _last_error
    with _error_lock:
        _last_error = message or ""


def _error_payload() -> dict:
    with _error_lock:
        message = _last_error
    if not message:
        return {"error_state": False, "error": ""}
    return {
        "error_state": True,
        "error": message,
        "scene": "error",
        "status_text": "出错了",
    }


def _status_payload() -> dict:
    payload = {"ok": True, **_activity_payload(), **status_payload()}
    # A search in progress is not a failure. A leftover message must not
    # replace the searching pose with 出错了.
    if payload.get("busy"):
        payload["error_state"] = False
        payload["error"] = ""
        if payload.get("scene") == "error":
            payload["scene"] = ""
            payload["status_text"] = ""
        return payload
    error = _error_payload()
    if error.get("error_state") and not payload.get("limit_reached"):
        payload.update(error)
    return payload


def _history_note(raw: dict) -> dict:
    count = raw.get("likes_count")
    if count is None:
        count = parse_likes_count(raw.get("likes"))
    return {
        "title": raw.get("title") or "",
        "author": raw.get("author") or "",
        "url": raw.get("url") or "",
        "likes": raw.get("likes") or "",
        "likes_count": count,
    }


def _remember_results(data: dict) -> None:
    global _last_results
    notes = data.get("notes") if isinstance(data.get("notes"), list) else []
    history_notes = [_history_note(item) for item in notes if isinstance(item, dict)]
    with _results_lock:
        revision = int(_last_results.get("revision") or 0) + 1
        _last_results = {
            "ok": True,
            "revision": revision,
            "query": data.get("query") or "",
            "keyword": data.get("keyword") or "",
            "count": len(notes),
            "notes": notes,
            "stopped": True,
            "stop": data.get("stop") or "first_screen",
        }
        _records.insert(0, {
            "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
            "query": data.get("query") or data.get("keyword") or "",
            "count": len(history_notes),
            "notes": history_notes,
        })
        del _records[HISTORY_CAP:]


def _results_payload() -> dict:
    with _results_lock:
        return dict(_last_results)


def _clear_results() -> dict:
    global _last_results
    with _results_lock:
        revision = int(_last_results.get("revision") or 0) + 1
        _last_results = {
            "ok": True,
            "revision": revision,
            "query": "",
            "keyword": "",
            "count": 0,
            "notes": [],
            "cleared": True,
        }
        return dict(_last_results)


def _records_payload() -> dict:
    with _results_lock:
        return {"ok": True, "count": len(_records), "records": list(_records)}


def _clear_records() -> dict:
    with _results_lock:
        _records.clear()
        return {"ok": True, "cleared": True, "count": 0, "records": []}


def _avatar_file(url_path: str) -> Optional[Path]:
    relative = url_path[len("/avatar/"):].lstrip("/")
    if not relative or ".." in Path(relative).parts:
        return None
    candidate = (AVATAR_DIR / relative).resolve()
    root = AVATAR_DIR.resolve()
    if root not in candidate.parents and candidate != root:
        return None
    if not candidate.is_file():
        return None
    return candidate


def access_log_line(method: str, target: str) -> str:
    """Route only. The query string can contain the search words."""
    path = urlparse(target).path or "/"
    return "%s %s" % ((method or "GET").upper(), path)


def _bring_gui_forward() -> None:
    focus_companion(ROOT)


def opened_note_page() -> str:
    return (
        "<!doctype html><html lang=\"zh-CN\"><meta charset=\"utf-8\">"
        "<title>Grokbot-RedNote</title>"
        "<body style=\"font:16px/1.5 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;"
        "padding:32px;max-width:36em\">"
        "<p>笔记在已经登录的浏览器里打开了。这个页面不是笔记，可以关掉。</p>"
        "</body></html>"
    )


def _pull_note_forward() -> None:
    """Chat apps hand http links to the system browser. Bring our window back."""

    def later() -> None:
        time.sleep(1.2)
        try:
            focus = getattr(_session, "focus_browser", None)
            if focus is not None:
                focus()
        except Exception:
            pass

    threading.Thread(target=later, daemon=True).start()


def deliver_note(location: str, opener) -> dict:
    """Open a note in the signed-in profile. Do not redirect the caller.

    A 302 follows inside the browser that requested /go. That is the
    default browser, and it does not have the sign-in stored for search.
    """
    opener(location)
    return {
        "status": 200,
        "content_type": "text/html; charset=utf-8",
        "body": opened_note_page(),
    }


def _run_search(keyword: str, sort: Optional[str] = None) -> dict:
    original = (keyword or "").strip()
    plan = plan_retrieval(original, sort)
    if plan["mode"] == "search" and not plan["keyword"]:
        raise ValueError("Type a keyword first")
    _bring_gui_forward()
    _set_error("")
    _set_activity("search", original or plan["keyword"])
    data: dict = {}
    try:
        with _lock:
            data = _session.search(original, sort=sort)
    finally:
        _set_login_hold(bool(data.get("loginWall")))
        # A sign-in window was just brought forward. Leave it there.
        if not data.get("loginWall") and not data.get("needsTab"):
            _bring_gui_forward()
        _set_activity(None)
    data["query"] = original
    data["keyword"] = plan["keyword"]
    data["retrieval"] = plan["mode"]
    data = publicize_payload(data)
    if data.get("accountUnknown"):
        data["notes"] = []
        data["count"] = 0
        data["stopped"] = True
        data["completed"] = False
        data["stop"] = "account_unknown"
        data.pop("structureChanged", None)
        data.pop("structureMessage", None)
        return data
    if data.get("needsTab"):
        data["notes"] = []
        data["count"] = 0
        data["stopped"] = True
        data["completed"] = False
        data["stop"] = "needs_tab"
        data.pop("structureChanged", None)
        data.pop("structureMessage", None)
        return data
    if data.get("loginWall") or data.get("structureChanged"):
        data["notes"] = []
        data["count"] = 0
        data["stopped"] = True
        data["completed"] = False
        if data.get("loginWall"):
            data["stop"] = "login_required"
        else:
            data["stop"] = "page_structure"
            data["structureMessage"] = "页面结构可能变了"
        return data
    data = present_retrieved_notes(data, plan)
    _remember_results(data)
    return data


def _metered_search(keyword: str, sort: Optional[str] = None) -> dict:
    consume_search()
    charge = False
    try:
        data = _run_search(keyword, sort=sort)
        stop = data.get("stop")
        failed = (
            data.get("loginWall") or data.get("needsTab") or data.get("accountUnknown")
            or data.get("structureChanged")
            or stop in ("login_required", "needs_tab", "account_unknown", "page_structure")
        )
        charge = stop == "partial_screen" or not failed
        return data
    finally:
        if not charge:
            release_search()


class LocalHandler(BaseHTTPRequestHandler):
    # WebKit drops POST replies spoken as HTTP/1.0 and the clear button
    # then shows 清空失败. GET still works, so the list stays on screen.
    protocol_version = "HTTP/1.1"

    def log_request(self, _code: object = "-", _size: object = "-") -> None:
        if keeps_service_awake(self.path):
            note_request()
        sys.stderr.write("[Grokbot-RedNote] %s\n" % access_log_line(self.command, self.path))

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        sys.stderr.write("[Grokbot-RedNote] " + (fmt % args) + "\n")

    def _send(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, file_path: Path) -> None:
        body = file_path.read_bytes()
        media = _MEDIA.get(file_path.suffix.lower(), "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, body: str, content_type: str) -> None:
        raw = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _discard_body(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        if length > 0:
            self.rfile.read(length)

    def do_POST(self) -> None:  # noqa: N802
        _begin_request()
        try:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            self._discard_body()
            if path == "/shutdown":
                self._send(200, {"ok": True, "stopping": True})
                _stop_service(self.server)
                return None
            if path == "/clear-results":
                return self._send(200, _clear_results())
            if path == "/clear-records":
                return self._send(200, _clear_records())
            return self._send(404, {"ok": False, "error": "Unknown route"})
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            return self._send(500, {"ok": False, "error": str(exc)})
        finally:
            _end_request()

    def do_GET(self) -> None:  # noqa: N802
        _begin_request()
        try:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            query = parse_qs(parsed.query)
            if path in ("/", "/index.html", "/ui"):
                return self._send_file(AVATAR_DIR / "scene.html")
            if path.startswith("/avatar/"):
                file_path = _avatar_file(path)
                if file_path is None:
                    return self._send(404, {"ok": False, "error": "Unknown route"})
                return self._send_file(file_path)
            if path == "/health":
                return self._send(200, {
                    "ok": True,
                    "service": "Grokbot-RedNote",
                    "host": SERVICE_HOST,
                    **status_payload(),
                })
            if path == "/status":
                return self._send(200, _status_payload())
            if path == "/results":
                return self._send(200, _results_payload())
            if path == "/records":
                return self._send(200, _records_payload())
            if path == "/go":
                try:
                    location = resolve_go_location(query)
                except ValueError as exc:
                    return self._send(400, {"ok": False, "error": str(exc)})
                with _lock:
                    page = deliver_note(location, _session.open_note)
                _set_note_hold(True)
                _pull_note_forward()
                return self._send_html(page["body"], page["content_type"])
            if path == "/library":
                kind = normalize_library_tab((query.get("tab") or [""])[0])
                if not kind:
                    return self._send(400, {"ok": False, "error": "Choose collects or likes"})
                data = _metered_search(library_keyword(kind))
                _set_error("")
                return self._send(200, data)
            if path in ("/search", "/browse"):
                keyword = ""
                if path == "/search":
                    keyword = (query.get("q") or query.get("keyword") or [""])[0]
                raw_sort = (query.get("sort") or query.get("sort_by") or [None])[0]
                if isinstance(raw_sort, str):
                    raw_sort = raw_sort.strip() or None
                data = _metered_search(keyword, sort=raw_sort)
                _set_error("")
                return self._send(200, data)
            return self._send(404, {"ok": False, "error": "Unknown route"})
        except RateLimitError as exc:
            _set_activity(None)
            return self._send(429, {"ok": False, **exc.payload})
        except (ChromeError, ValueError) as exc:
            _set_activity(None)
            _set_error(str(exc))
            return self._send(400, {
                "ok": False,
                "error": str(exc),
                "error_state": True,
                "scene": "error",
                "status_text": "出错了",
            })
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            _set_activity(None)
            _set_error(str(exc))
            return self._send(500, {
                "ok": False,
                "error": str(exc),
                "error_state": True,
                "scene": "error",
                "status_text": "出错了",
            })
        finally:
            _end_request()


def _service_only() -> int:
    note_request()
    _capture_host()
    use_go_store(current_state_dir())
    server = ThreadingHTTPServer((SERVICE_HOST, SERVICE_PORT), LocalHandler)

    def _handle_sigterm(_signum: int, _frame: object) -> None:
        global _force_stop
        _force_stop = True

    signal.signal(signal.SIGTERM, _handle_sigterm)
    threading.Thread(target=_idle_watch, args=(server,), daemon=True).start()
    print(
        "Grokbot-RedNote service on http://%s:%d  (GET /health /browse /search /library)"
        % (SERVICE_HOST, SERVICE_PORT),
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.", flush=True)
    finally:
        _release_owned_browser()
        server.server_close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only Xiaohongshu bridge")
    parser.add_argument("--service", action="store_true", help="Run the localhost HTTP service")
    parser.add_argument(
        "--dev",
        action="store_true",
        help="Disable the daily search cap on this machine",
    )
    args = parser.parse_args()
    set_cli_dev(args.dev)
    return _service_only()


if __name__ == "__main__":
    sys.exit(main())
