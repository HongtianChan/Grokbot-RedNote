#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Drive the already-logged-in Google Chrome session via AppleScript.

Read-only: open a dedicated window, run one search, extract the visible notes.
Never reads cookie files, never touches the official Xiaohongshu app,
never posts or likes.
"""
from __future__ import annotations

import json
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
JS_SEARCH = ROOT / "js" / "extract_search.js"
JS_APPLY_SEARCH_SORT = ROOT / "js" / "apply_search_sort.js"
STATE_DIR = Path.home() / "Library" / "Application Support" / "Grokbot-RedNote"
WINDOW_STATE = STATE_DIR / "chrome_window.json"

SEARCH_URL = (
    "https://www.rednote.com/search_result?keyword={keyword}"
    "&source=web_search_result_notes"
)
SEARCH_SORT_LIKES_PARAM = "popularity_descending"
_LIKES_SORT_ALIASES = {
    "likes",
    "most_liked",
    "most-liked",
    "mostliked",
    "popularity",
    "popular",
    "最多点赞",
    "最热",
}
_COMPREHENSIVE_SORT_ALIASES = {"comprehensive", "综合", "general", "comp"}
SEARCH_READY_TIMEOUT = 25
SEARCH_SORT_SETTLE = 1.8


class ChromeError(RuntimeError):
    pass


def normalize_search_sort(value: Optional[str] = None) -> Optional[str]:
    """Map request aliases to an internal sort key. Default is likes (最多点赞)."""
    if value is None:
        return "likes"
    raw = str(value).strip()
    if not raw:
        return "likes"
    lowered = raw.lower()
    if raw in _COMPREHENSIVE_SORT_ALIASES or lowered in _COMPREHENSIVE_SORT_ALIASES:
        return None
    if raw in _LIKES_SORT_ALIASES or lowered in _LIKES_SORT_ALIASES:
        return "likes"
    return "likes"


def prepare_search_request(keyword: str, sort: Optional[str] = None) -> tuple[str, Optional[str]]:
    """Return (search text, sort key). Default sort is likes unless Comprehensive is explicit."""
    return (keyword or "").strip(), normalize_search_sort(sort)


def build_search_url(keyword: str, sort: Optional[str] = None) -> str:
    url = SEARCH_URL.format(keyword=quote(keyword, safe=""))
    if normalize_search_sort(sort) == "likes":
        return url + "&sort=" + SEARCH_SORT_LIKES_PARAM
    return url


def parse_likes_count(value) -> Optional[int]:
    """Turn a card label such as ``12``, ``1.2万``, or ``3k`` into an integer."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(round(value))
    text = str(value or "").strip().replace(",", "").replace(" ", "")
    for prefix in ("点赞", "赞"):
        if text.startswith(prefix):
            text = text[len(prefix):].strip()
    if not text:
        return None
    mult = 1
    suffix = text[-1]
    if suffix in ("万", "w", "W"):
        mult = 10000
        text = text[:-1]
    elif suffix in ("k", "K"):
        mult = 1000
        text = text[:-1]
    text = text.rstrip("+")
    try:
        return int(round(float(text) * mult))
    except ValueError:
        return None


def attach_likes_count(notes: list) -> list:
    for note in notes:
        if not isinstance(note, dict) or note.get("likes_count") is not None:
            continue
        parsed = parse_likes_count(note.get("likes"))
        if parsed is not None:
            note["likes_count"] = parsed
    return notes


def sort_notes_by_likes(notes: list) -> list:
    """Stable descending like-count order; notes without a count go last."""
    items = [item for item in notes if isinstance(item, dict)]
    indexed = list(enumerate(items))
    indexed.sort(
        key=lambda pair: (
            pair[1].get("likes_count") is None,
            -(pair[1].get("likes_count") or 0),
            pair[0],
        )
    )
    return [item for _, item in indexed]


def _script(*lines: str) -> str:
    return "\n".join(lines)


class ChromeSession:
    def __init__(self) -> None:
        self.window_id: Optional[int] = None

    def _osascript(self, script: str, timeout: int = 60) -> str:
        result = subprocess.run(
            ["/usr/bin/osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if result.returncode != 0:
            err = (result.stderr or result.stdout or "osascript failed").strip()
            raise ChromeError(err)
        return (result.stdout or "").strip()

    def _window_exists(self, window_id: int) -> bool:
        exists = self._osascript(
            _script(
                'tell application "Google Chrome"',
                "    exists window id %d" % window_id,
                "end tell",
            )
        )
        return exists.lower() == "true"

    def _load_saved_window_id(self) -> Optional[int]:
        try:
            data = json.loads(WINDOW_STATE.read_text())
            return int(data["window_id"])
        except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
            return None

    def _save_window_id(self, window_id: Optional[int]) -> None:
        try:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            if window_id is None:
                if WINDOW_STATE.exists():
                    WINDOW_STATE.unlink()
                return
            WINDOW_STATE.write_text(
                json.dumps({"window_id": window_id}) + "\n",
                encoding="utf-8",
            )
        except OSError:
            pass

    def _attach_default_chrome(self) -> None:
        # Use the already-open Default-profile Chrome. Never launch a
        # separate Chrome with --user-data-dir or a fresh profile.
        self._osascript(
            _script(
                'tell application "Google Chrome"',
                "    if it is not running then launch",
                "end tell",
            )
        )

    def ensure_window(self) -> int:
        self._attach_default_chrome()
        candidates = []
        if self.window_id is not None:
            candidates.append(self.window_id)
        saved = self._load_saved_window_id()
        if saved is not None and saved not in candidates:
            candidates.append(saved)
        for window_id in candidates:
            if self._window_exists(window_id):
                self.window_id = window_id
                self._save_window_id(window_id)
                return window_id
        raw = self._osascript(
            _script(
                'tell application "Google Chrome"',
                "    set w to make new window",
                '    set URL of active tab of w to "about:blank"',
                "    return id of w",
                "end tell",
            )
        )
        try:
            self.window_id = int(raw)
        except ValueError as exc:
            raise ChromeError("Could not create a Chrome window: %s" % raw) from exc
        self._save_window_id(self.window_id)
        return self.window_id

    def close_window(self) -> None:
        if self.window_id is None:
            return
        try:
            self._osascript(
                _script(
                    'tell application "Google Chrome"',
                    "    if (exists window id %d) then close window id %d"
                    % (self.window_id, self.window_id),
                    "end tell",
                )
            )
        except ChromeError:
            pass
        self.window_id = None
        self._save_window_id(None)

    def current_url(self) -> str:
        self.ensure_window()
        return self._osascript(
            _script(
                'tell application "Google Chrome"',
                "    get URL of active tab of window id %d" % self.window_id,
                "end tell",
            )
        )

    def current_title(self) -> str:
        self.ensure_window()
        return self._osascript(
            _script(
                'tell application "Google Chrome"',
                "    get title of active tab of window id %d" % self.window_id,
                "end tell",
            )
        )

    def is_loading(self) -> bool:
        self.ensure_window()
        raw = self._osascript(
            _script(
                'tell application "Google Chrome"',
                "    get loading of active tab of window id %d" % self.window_id,
                "end tell",
            )
        )
        return raw.lower() == "true"

    def navigate(self, url: str) -> None:
        self.ensure_window()
        escaped = url.replace("\\", "\\\\").replace('"', '\\"')
        self._osascript(
            _script(
                'tell application "Google Chrome"',
                '    set URL of active tab of window id %d to "%s"'
                % (self.window_id, escaped),
                "end tell",
            )
        )

    def wait_ready(self, timeout: float, extra_settle: float = 1.6) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                loading = self.is_loading()
            except ChromeError:
                time.sleep(0.35)
                continue
            if not loading:
                time.sleep(extra_settle)
                if not self.is_loading():
                    return
            time.sleep(0.35)
        time.sleep(extra_settle)

    def execute_js_file(self, js_path: Path) -> Any:
        self.ensure_window()
        if not js_path.is_file():
            raise ChromeError("Missing extractor: %s" % js_path)
        with tempfile.NamedTemporaryFile(
            "w", suffix=".js", delete=False, encoding="utf-8"
        ) as handle:
            handle.write(js_path.read_text(encoding="utf-8"))
            tmp = handle.name
        try:
            raw = self._osascript(
                _script(
                    'set js to do shell script "/bin/cat " & quoted form of "%s"'
                    % tmp.replace("\\", "\\\\").replace('"', '\\"'),
                    'tell application "Google Chrome"',
                    '    if not (exists window id %d) then error "The reader window was closed"'
                    % self.window_id,
                    "    set theResult to execute active tab of window id %d javascript js"
                    % self.window_id,
                    '    if theResult is missing value then return ""',
                    "    return theResult as text",
                    "end tell",
                ),
                timeout=45,
            )
        finally:
            Path(tmp).unlink(missing_ok=True)
        if not raw:
            raise ChromeError("Chrome returned no data from the page script")
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ChromeError("Page script did not return JSON: %s" % raw[:400]) from exc

    def search(self, keyword: str, sort: Optional[str] = None) -> dict:
        keyword = (keyword or "").strip()
        if not keyword:
            raise ChromeError("Type a keyword first")
        sort = normalize_search_sort(sort)
        url = build_search_url(keyword, sort)
        self.navigate(url)
        self.wait_ready(SEARCH_READY_TIMEOUT, extra_settle=2.0)
        sort_filter = None
        if sort == "likes":
            sort_filter = self._apply_search_sort()
            time.sleep(SEARCH_SORT_SETTLE)
        try:
            self._osascript(
                _script(
                    'tell application "Google Chrome"',
                    '    execute active tab of window id %d javascript "window.scrollTo(0, 900); true;"'
                    % self.window_id,
                    "end tell",
                )
            )
            time.sleep(1.4)
        except ChromeError:
            pass
        data = self.execute_js_file(JS_SEARCH)
        if not isinstance(data, dict):
            raise ChromeError("Unexpected search result")
        data["keyword"] = keyword
        if sort:
            data["sort"] = sort
            if sort_filter is not None:
                data["sort_filter"] = sort_filter
        return data

    def _apply_search_sort(self) -> dict:
        """Select Xiaohongshu's on-page 最多点赞 filter. Never raises."""
        try:
            result = self.execute_js_file(JS_APPLY_SEARCH_SORT)
        except Exception as exc:
            return {"ok": False, "applied": False, "error": str(exc)}
        if isinstance(result, dict):
            return result
        return {"ok": False, "applied": False, "error": "Unexpected filter script result"}
