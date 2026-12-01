#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Local bridge: one Xiaohongshu search, then stop."""
from __future__ import annotations

import argparse
import json
import sys
import threading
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
    attach_likes_count,
    parse_likes_count,
    plan_retrieval,
    sort_notes_by_likes,
)
from note_urls import publicize_payload, resolve_go_location  # noqa: E402
from platform_host import focus_companion  # noqa: E402
from rate_limit import RateLimitError, consume_search, set_cli_dev, status_payload  # noqa: E402

if sys.platform == "win32":
    from windows_browser import WindowsChromeSession as ChromeSession  # noqa: E402
else:
    from chrome_session import ChromeSession  # noqa: E402

SERVICE_HOST = "127.0.0.1"
SERVICE_PORT = 18765
SEARCH_NOTE_CAP = 20
HISTORY_CAP = 20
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
}

_lock = threading.Lock()
_session = ChromeSession()
_activity_lock = threading.Lock()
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


def _run_search(keyword: str, sort: Optional[str] = None) -> dict:
    original = (keyword or "").strip()
    plan = plan_retrieval(original, sort)
    sort_key = plan["sort"]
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
        # A sign-in window was just brought forward. Leave it there.
        if not data.get("loginWall"):
            _bring_gui_forward()
        _set_activity(None)
    data["query"] = original
    data["keyword"] = plan["keyword"]
    data["retrieval"] = plan["mode"]
    data["stopped"] = True
    data["stop"] = "first_screen"
    data["cap"] = SEARCH_NOTE_CAP
    data = publicize_payload(data)
    notes = data.get("notes") if isinstance(data.get("notes"), list) else []
    notes = attach_likes_count(notes)
    if sort_key == "likes":
        notes = sort_notes_by_likes(notes)
    data["notes"] = notes[:SEARCH_NOTE_CAP]
    data["count"] = len(data["notes"])
    if sort_key:
        data["sort"] = sort_key
    _remember_results(data)
    return data


class LocalHandler(BaseHTTPRequestHandler):
    def log_request(self, _code: object = "-", _size: object = "-") -> None:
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

    def _send_redirect(self, location: str) -> None:
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _discard_body(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        if length > 0:
            self.rfile.read(length)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        self._discard_body()
        try:
            if path == "/clear-results":
                return self._send(200, _clear_results())
            if path == "/clear-records":
                return self._send(200, _clear_records())
            return self._send(404, {"ok": False, "error": "Unknown route"})
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            return self._send(500, {"ok": False, "error": str(exc)})

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        query = parse_qs(parsed.query)
        try:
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
                    "search_note_cap": SEARCH_NOTE_CAP,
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
                return self._send_redirect(location)
            if path in ("/search", "/browse"):
                keyword = ""
                if path == "/search":
                    keyword = (query.get("q") or query.get("keyword") or [""])[0]
                raw_sort = (query.get("sort") or query.get("sort_by") or [None])[0]
                if isinstance(raw_sort, str):
                    raw_sort = raw_sort.strip() or None
                consume_search()
                data = _run_search(keyword, sort=raw_sort)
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


def _service_only() -> int:
    server = ThreadingHTTPServer((SERVICE_HOST, SERVICE_PORT), LocalHandler)
    print(
        "Grokbot-RedNote service on http://%s:%d  (GET /health /browse /search)"
        % (SERVICE_HOST, SERVICE_PORT),
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.", flush=True)
    finally:
        _session.close_window()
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
