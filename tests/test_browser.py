#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Hidden macOS browser launch. Does not launch a browser."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from chrome_session import (  # noqa: E402
    ChromeSession,
    background_target_params,
    choose_mac_browser,
    hidden_open_command,
    installed_mac_browsers,
    process_visibility_script,
)
from search_query import ChromeError  # noqa: E402
from windows_browser import DEBUG_PORT, pid_from_command_lines, should_quit_search_browser  # noqa: E402


class ChooseMacBrowserTests(unittest.TestCase):
    def test_prefers_chrome_then_edge(self):
        self.assertEqual(choose_mac_browser({"chrome", "edge"}), "chrome")
        self.assertEqual(choose_mac_browser({"edge"}), "edge")

    def test_refuses_safari_only(self):
        with self.assertRaises(ChromeError) as caught:
            choose_mac_browser(set())
        self.assertIn("Chrome", str(caught.exception))
        self.assertIn("Edge", str(caught.exception))

    def test_finds_apps_by_bundle_name(self):
        root = Path("/Applications")
        found = installed_mac_browsers([root])
        if (root / "Google Chrome.app").exists():
            self.assertIn("chrome", found)
        self.assertNotIn("safari", found)


class HiddenLaunchTests(unittest.TestCase):
    def test_open_stays_in_the_background(self):
        profile = "/Users/ada/Library/Application Support/Grokbot-RedNote/Browser/Chrome"
        command = hidden_open_command("Google Chrome", profile, DEBUG_PORT)
        self.assertEqual(command[:6], ["open", "-n", "-j", "-g", "-a", "Google Chrome"])
        joined = " ".join(command)
        self.assertIn("--no-startup-window", command)
        self.assertIn("--remote-debugging-port=%d" % DEBUG_PORT, command)
        self.assertIn("--user-data-dir=%s" % profile, command)
        self.assertNotIn("--headless", joined)
        self.assertNotIn("activate", joined)
        self.assertNotIn("--window-position", joined)

    def test_new_page_is_created_in_the_background(self):
        params = background_target_params()
        self.assertTrue(params["background"])
        self.assertTrue(params["newWindow"])
        self.assertEqual(params["url"], "about:blank")

    def test_visibility_script_targets_one_pid(self):
        hidden = process_visibility_script(4321, False)
        shown = process_visibility_script(4321, True)
        self.assertIn("4321", hidden)
        self.assertIn("set visible of p to false", hidden)
        self.assertNotIn("frontmost", hidden)
        self.assertNotIn("activate", hidden)
        self.assertNotIn("Google Chrome", hidden)
        self.assertIn("set visible of p to true", shown)
        self.assertIn("set frontmost of p to true", shown)
        self.assertNotIn("activate", shown)

    def test_pid_matches_only_the_dedicated_browser(self):
        profile = "/Users/ada/Library/Application Support/Grokbot-RedNote/Browser/Chrome"
        lines = [
            "10 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "20 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome --type=renderer --user-data-dir=%s" % profile,
            "30 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome --user-data-dir=%s --remote-debugging-port=18766" % profile,
        ]
        self.assertEqual(pid_from_command_lines(lines, profile), 30)
        self.assertEqual(pid_from_command_lines(lines, ""), 0)

    def test_sign_in_is_the_only_browser_left_open(self):
        self.assertTrue(should_quit_search_browser({"ok": True, "notes": []}))
        self.assertFalse(should_quit_search_browser({"ok": True, "loginWall": True}))


class _Page:
    def __init__(self, payload, cookies=None):
        self.calls = []
        self.payload = payload
        self.cookies = cookies

    def call(self, method, params=None, timeout=30):
        params = params or {}
        self.calls.append((method, params))
        if method == "Network.getCookies":
            return {"cookies": self.cookies or []}
        if method == "Runtime.evaluate":
            expr = params.get("expression") or ""
            if expr == "document.readyState":
                return {"result": {"type": "string", "value": "complete"}}
            if "window.scrollTo" in expr:
                return {"result": {"type": "boolean", "value": True}}
            return {"result": {"type": "string", "value": json.dumps(self.payload)}}
        if method == "Browser.getWindowForTarget":
            return {"windowId": 7}
        return {}


class _SequencedPage(_Page):
    """First extract is the page already open. Later extracts follow navigation."""

    def __init__(self, payloads, cookies=None):
        super().__init__(payloads[0] if payloads else {})
        self._payloads = list(payloads)
        self._cookies = cookies or []

    def call(self, method, params=None, timeout=30):
        params = params or {}
        if method == "Network.getCookies":
            self.calls.append((method, params))
            return {"cookies": self._cookies}
        if method == "Runtime.evaluate":
            expr = params.get("expression") or ""
            if expr not in ("document.readyState",) and "scrollTo" not in expr and "最多点赞" not in expr:
                if self._payloads:
                    self.payload = self._payloads.pop(0)
        return super().call(method, params, timeout)


class _Connector:
    def __init__(self, payload=None, page=None, cookies=None):
        self.page = page if page is not None else _Page(payload, cookies=cookies)
        self.closed = False
        self.quit = False

    def connect(self):
        return self.page

    def close(self):
        self.closed = True

    def quit_browser(self):
        self.quit = True


class SessionTests(unittest.TestCase):
    def setUp(self):
        state = tempfile.TemporaryDirectory()
        self.addCleanup(state.cleanup)
        self.directory = Path(state.name)
        patch = mock.patch("windows_browser.current_state_dir", return_value=self.directory)
        patch.start()
        self.addCleanup(patch.stop)

    def test_search_hides_the_browser_and_skips_onscreen_bounds(self):
        connector = _Connector(
            {
                "ok": True,
                "notes": [{"title": "补光", "url": "https://www.rednote.com/explore/abc"}],
            },
            cookies=[{"name": "web_session", "value": "session-1", "domain": ".xiaohongshu.com"}],
        )
        shown = []
        session = ChromeSession(
            connector=connector,
            sleep=lambda _seconds: None,
            hider=shown.append,
        )
        data = session.search("补光", sort="likes")
        self.assertEqual(data["notes"][0]["title"], "补光")
        self.assertTrue(shown)
        self.assertFalse(shown[-1])
        self.assertTrue(connector.quit)
        methods = [method for method, _params in connector.page.calls]
        self.assertNotIn("Browser.setWindowBounds", methods)

    def test_login_wall_is_the_only_time_the_window_is_shown(self):
        connector = _Connector({"ok": True, "loginWall": True, "notes": []})
        shown = []
        session = ChromeSession(
            connector=connector,
            sleep=lambda _seconds: None,
            hider=shown.append,
        )
        data = session.search("补光")
        self.assertTrue(data["loginWall"])
        self.assertIn("already on screen", data["sign_in"])
        self.assertTrue(shown[-1])
        self.assertFalse(connector.quit)
        methods = [method for method, _params in connector.page.calls]
        self.assertNotIn("Page.navigate", methods)
        bounds = [
            params.get("bounds") or {}
            for method, params in connector.page.calls
            if method == "Browser.setWindowBounds"
        ]
        self.assertEqual(bounds[0].get("windowState"), "normal")
        self.assertGreaterEqual(bounds[0].get("left"), 0)

    def test_session_cookie_searches_the_open_window(self):
        page = _SequencedPage(
            [
                {"ok": True, "notes": [{"title": "补光", "url": "https://www.rednote.com/explore/abc"}]},
            ],
            cookies=[{"name": "web_session", "value": "session-1"}],
        )
        connector = _Connector(page=page)
        shown = []
        session = ChromeSession(connector=connector, sleep=lambda _seconds: None, hider=shown.append)
        data = session.search("补光")
        navigations = [method for method, _params in page.calls if method == "Page.navigate"]
        self.assertEqual(navigations, ["Page.navigate"])
        self.assertEqual(data["notes"][0]["title"], "补光")
        self.assertNotIn("loginWall", data)
        self.assertFalse(shown[-1])
        self.assertTrue(connector.quit)

    def test_close_window_closes_the_page(self):
        connector = _Connector({"ok": True, "notes": []})
        session = ChromeSession(connector=connector, sleep=lambda _seconds: None, hider=lambda _visible: None)
        session.close_window()
        self.assertTrue(connector.quit)
