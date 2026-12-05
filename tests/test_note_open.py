#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Opening a note stays in the signed-in profile, not the default browser."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from chrome_session import ChromeSession  # noqa: E402
from grokbot_rednote import deliver_note  # noqa: E402
from windows_browser import WindowsChromeSession, open_note_page  # noqa: E402


class _Page:
    def __init__(self):
        self.calls = []

    def call(self, method, params=None, timeout=30):
        params = params or {}
        self.calls.append((method, params))
        if method == "Browser.getWindowForTarget":
            return {"windowId": 7}
        return {}


class _Connector:
    def __init__(self):
        self.page = _Page()
        self.quit = False

    def connect(self):
        return self.page

    def quit_browser(self):
        self.quit = True


class OpenNoteTests(unittest.TestCase):
    def test_page_is_shown_on_the_note(self):
        page = _Page()
        shown = []
        open_note_page(
            page,
            "https://www.xiaohongshu.com/explore/abc?xsec_token=tok",
            lambda _page, visible: shown.append(visible),
        )
        navigations = [
            params.get("url")
            for method, params in page.calls
            if method == "Page.navigate"
        ]
        self.assertEqual(
            navigations,
            ["https://www.xiaohongshu.com/explore/abc?xsec_token=tok"],
        )
        self.assertEqual(shown, [True])

    def test_mac_session_keeps_the_browser_open(self):
        connector = _Connector()
        shown = []
        session = ChromeSession(
            connector=connector,
            sleep=lambda _seconds: None,
            hider=shown.append,
        )
        session.open_note("https://www.xiaohongshu.com/explore/abc?xsec_token=tok")
        self.assertEqual(shown, [True])
        self.assertFalse(connector.quit)

    def test_windows_session_keeps_the_browser_open(self):
        connector = _Connector()
        session = WindowsChromeSession(connector=connector, sleep=lambda _seconds: None)
        session.open_note("https://www.xiaohongshu.com/explore/abc?xsec_token=tok")
        bounds = [
            params.get("bounds") or {}
            for method, params in connector.page.calls
            if method == "Browser.setWindowBounds"
        ]
        self.assertTrue(bounds)
        self.assertGreaterEqual(bounds[-1].get("left"), 0)
        self.assertFalse(connector.quit)

    def test_go_does_not_redirect_the_callers_browser(self):
        opened = []
        result = deliver_note(
            "https://www.xiaohongshu.com/explore/abc?xsec_token=tok",
            opened.append,
        )
        self.assertEqual(
            opened,
            ["https://www.xiaohongshu.com/explore/abc?xsec_token=tok"],
        )
        self.assertEqual(result["status"], 200)
        self.assertNotIn("location", result)
        self.assertIn("text/html", result["content_type"])
        self.assertNotIn("xiaohongshu.com", result["body"])

    def test_skill_sends_the_signed_in_link(self):
        text = (ROOT / "skills" / "grokbot-rednote-search" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("the only clickable link", text)
        self.assertIn("Do not put `web_url` in the reply", text)
        self.assertIn("`web_url` is only for a phone", text)
        self.assertIn("页面结构可能变了", text)
        self.assertIn("login_required", text)
        self.assertIn("xsec_token", text)
        self.assertIn("everyday browser", text)
