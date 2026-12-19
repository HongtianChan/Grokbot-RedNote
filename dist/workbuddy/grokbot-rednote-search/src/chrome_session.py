#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Drive a hidden Chrome or Edge on macOS through the DevTools protocol.

The everyday browser cannot host this search. AppleScript creates a real
window, and macOS pulls off-screen bounds back onto the desktop, which also
brings the user's other windows forward. This launches a separate profile
with `open -j` (hidden) and creates the page in the background. The process
is quit when the search finishes. It is shown only when Xiaohongshu asks
for sign-in. That same window stays up until sign-in is finished. A later
search reuses it and does not open another one.
"""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path
from typing import Any, Optional

from platform_host import current_state_dir
from search_query import ChromeError
from windows_browser import (
    DEBUG_PORT,
    CdpPage,
    WsClient,
    _debugger_is_chromium,
    _http_json,
    _port_is_open,
    _window_id_from,
    browser_profile_dir,
    decide_launch,
    open_note_page,
    pick_existing_page,
    pid_from_command_lines,
    run_page_search,
    should_quit_search_browser,
    verified_listener,
    require_listener,
    terminate_pid,
)

STATE_DIR = current_state_dir()
PAGE_STATE = STATE_DIR / "browser_page.json"
_APP_NAMES = {"chrome": "Google Chrome", "edge": "Microsoft Edge"}
_APP_FILES = {"Google Chrome.app": "chrome", "Microsoft Edge.app": "edge"}


def installed_mac_browsers(app_dirs: list) -> set:
    found = set()
    for directory in app_dirs:
        root = Path(directory)
        for filename, kind in _APP_FILES.items():
            if (root / filename).exists():
                found.add(kind)
    return found


def choose_mac_browser(installed: set) -> str:
    if "chrome" in installed:
        return "chrome"
    if "edge" in installed:
        return "edge"
    raise ChromeError(
        "Install Google Chrome or Microsoft Edge. "
        "Search uses its own hidden window; sign in once there. "
        "Your everyday browser can stay open."
    )


def hidden_open_command(app_name: str, profile: str, port: int) -> list:
    """Launch a new browser instance without bringing it forward."""
    return [
        "open",
        "-n",
        "-j",
        "-g",
        "-a",
        app_name,
        "--args",
        "--user-data-dir=%s" % profile,
        "--remote-debugging-port=%d" % port,
        "--no-first-run",
        "--no-default-browser-check",
        "--no-startup-window",
        "--disable-backgrounding-occluded-windows",
        "--disable-renderer-backgrounding",
    ]


def background_target_params() -> dict:
    """A new window that Chrome must not bring on screen."""
    return {
        "url": "about:blank",
        "background": True,
        "newWindow": True,
    }


def process_visibility_script(pid: int, visible: bool) -> str:
    """Show or hide one process. Never activates every Chrome on the machine."""
    front = "            set frontmost of p to true\n" if visible else ""
    flag = "true" if visible else "false"
    return (
        'tell application "System Events"\n'
        "    repeat with p in every process\n"
        "        if (unix id of p) is %d then\n"
        "            set visible of p to %s\n"
        "%s"
        "        end if\n"
        "    end repeat\n"
        "end tell"
    ) % (int(pid), flag, front)


def mac_command_lines() -> list:
    try:
        result = subprocess.run(
            ["ps", "-ax", "-o", "command="],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def _mac_pid_lines() -> list:
    try:
        result = subprocess.run(
            ["ps", "-ax", "-o", "pid=,command="],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def browser_pid(profile: str) -> int:
    return pid_from_command_lines(_mac_pid_lines(), profile)


def show_browser_window(page: Any) -> None:
    """Put the hidden browser on screen. Used only for a Xiaohongshu sign-in."""
    try:
        window_id = _window_id_from(page.call("Browser.getWindowForTarget"))
    except ChromeError:
        return
    if window_id is None:
        return
    try:
        page.call("Browser.setWindowBounds", {
            "windowId": window_id,
            "bounds": {
                "left": 80,
                "top": 80,
                "width": 1100,
                "height": 800,
                "windowState": "normal",
            },
        })
    except ChromeError:
        pass


class MacConnector:
    """Launch or attach to the hidden macOS Chrome/Edge profile."""

    def __init__(self) -> None:
        self.target_id = ""
        self.pid = 0
        self.profile = ""
        self.reused_page = False
        self._ws: Optional[WsClient] = None

    def connect(self) -> CdpPage:
        self._ensure_browser()
        info = self._reuse_or_open_page()
        ws_url = str(info.get("webSocketDebuggerUrl") or "")
        if not ws_url.startswith("ws://"):
            raise ChromeError("Browser did not provide a page debugger URL")
        self.target_id = str(info.get("id") or "")
        self._save_target(self.target_id)
        self._ws = WsClient(ws_url)
        # A brand-new window starts hidden. A window the user is signing
        # in to stays where it is; hiding it here is what made the next
        # search look like a fresh login.
        if not self.reused_page:
            self.set_visible(False)
        return CdpPage(self._ws)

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
        """Close the page, then quit only this profile's browser.

        The sign-in stays in the profile directory. The process itself has
        to exit: after the last window closes, this Chrome has nothing the
        user can click to quit it.
        """
        pid = verified_listener(self.profile) if self.profile else 0
        self.pid = 0
        if pid:
            self.close()
            if verified_listener(self.profile) == pid:
                terminate_pid(pid)

    def set_visible(self, visible: bool) -> None:
        pid = self.pid or browser_pid(self.profile)
        if pid <= 0:
            if visible:
                return
            raise ChromeError("The search browser is not running")
        self.pid = pid
        self._osascript(process_visibility_script(pid, visible))

    def _ensure_browser(self) -> None:
        kind = choose_mac_browser(installed_mac_browsers([
            Path("/Applications"),
            Path.home() / "Applications",
        ]))
        app_name = _APP_NAMES[kind]
        profile = browser_profile_dir(kind, current_state_dir())
        self.profile = str(profile)
        decision = decide_launch(_port_is_open(), mac_command_lines(), self.profile)
        if decision == "busy":
            raise ChromeError(
                "The Grokbot-RedNote browser is already open without a debugging port. "
                "Quit that hidden browser and search again. Your everyday browser can stay open."
            )
        if decision == "launch":
            profile.mkdir(parents=True, exist_ok=True)
            try:
                subprocess.run(
                    hidden_open_command(app_name, self.profile, DEBUG_PORT),
                    check=True,
                    timeout=20,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
                raise ChromeError("Could not start a hidden browser") from exc
            deadline = time.time() + 20
            while time.time() < deadline:
                if _port_is_open():
                    break
                time.sleep(0.25)
            else:
                raise ChromeError(
                    "Chrome or Edge did not open a debugging port. "
                    "Quit every Grokbot-RedNote browser and search again."
                )
        self.pid = require_listener(self.profile)

    def _reuse_or_open_page(self) -> dict:
        base = "http://127.0.0.1:%d" % DEBUG_PORT
        saved = self._load_target()
        try:
            pages = _http_json("GET", base + "/json/list", timeout=3)
        except (OSError, ValueError):
            pages = []
        chosen = pick_existing_page(pages if isinstance(pages, list) else [], saved)
        if chosen is not None:
            self.reused_page = True
            return chosen
        self.reused_page = False
        return self._open_background_page(base)

    def _open_background_page(self, base: str) -> dict:
        try:
            version = _http_json("GET", base + "/json/version", timeout=3)
        except (OSError, ValueError) as exc:
            raise ChromeError("The browser did not open a page") from exc
        if not isinstance(version, dict) or not _debugger_is_chromium(version):
            raise ChromeError("The browser did not open a page")
        browser_ws = str(version.get("webSocketDebuggerUrl") or "")
        if not browser_ws.startswith("ws://"):
            raise ChromeError("The browser did not open a page")
        browser = CdpPage(WsClient(browser_ws))
        try:
            created = browser.call("Target.createTarget", background_target_params())
        finally:
            browser.ws.close()
        target_id = str(created.get("targetId") or "")
        if not target_id:
            raise ChromeError("The browser did not open a page")
        try:
            pages = _http_json("GET", base + "/json/list", timeout=3)
        except (OSError, ValueError) as exc:
            raise ChromeError("The browser did not open a page") from exc
        if isinstance(pages, list):
            for page in pages:
                if isinstance(page, dict) and page.get("id") == target_id and page.get("webSocketDebuggerUrl"):
                    return page
        raise ChromeError("The browser did not open a page")

    def _state_path(self) -> Path:
        return PAGE_STATE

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

    def _osascript(self, script: str) -> None:
        try:
            result = subprocess.run(
                ["/usr/bin/osascript", "-e", script],
                capture_output=True,
                text=True,
                timeout=20,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ChromeError("Could not hide the search browser") from exc
        if result.returncode != 0:
            err = (result.stderr or result.stdout or "osascript failed").strip()
            raise ChromeError(err)


class ChromeSession:
    def __init__(self, connector: Any = None, sleep: Any = None, hider: Any = None) -> None:
        self.connector = connector if connector is not None else MacConnector()
        self._sleep = sleep or time.sleep
        if hider is not None:
            self._hider = hider
        else:
            self._hider = self.connector.set_visible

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

        The default browser is a different profile and does not have this
        sign-in. Closing this browser keeps the cookies in its user-data-dir.
        """
        page = self.connector.connect()
        self._note_page = page
        open_note_page(page, url, self._place)

    def focus_browser(self) -> None:
        """Bring this profile forward. Does not activate any other Chrome."""
        self._hider(True)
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
            data = run_page_search(
                page,
                keyword,
                sort,
                self._sleep,
                self._place,
            )
        except Exception:
            self.quit_browser()
            raise
        if should_quit_search_browser(data):
            self.quit_browser()
        return data

    def _place(self, page: Any, *, visible: bool) -> None:
        if visible:
            show_browser_window(page)
            self._hider(True)
            return
        self._hider(False)
