#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Opening a note stays in the signed-in profile, not the default browser."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from chrome_session import ChromeSession  # noqa: E402
from grokbot_rednote import deliver_note  # noqa: E402
from note_urls import (  # noqa: E402
    canonical_web_url,
    extract_note_id,
    publicize_payload,
    resolve_go_location,
    use_go_store,
)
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

    def test_page_is_brought_forward(self):
        page = _Page()
        open_note_page(page, "https://www.xiaohongshu.com/explore/abc", lambda _page, visible: None)
        methods = [method for method, _params in page.calls]
        self.assertIn("Page.bringToFront", methods)

    def test_chat_payload_has_no_official_note_url(self):
        data = publicize_payload({
            "pageUrl": "https://www.xiaohongshu.com/search_result?keyword=租房",
            "notes": [{
                "id": "abc123def4567890",
                "title": "避坑",
                "url": "https://www.xiaohongshu.com/explore/abc123def4567890?xsec_token=tok&xsec_source=pc_search",
            }],
        })
        self.assertNotIn("pageUrl", data)
        self.assertNotIn("web_url", data["notes"][0])
        self.assertNotIn("source_url", data["notes"][0])
        self.assertNotIn("id", data["notes"][0])
        link = data["notes"][0]["url"]
        self.assertTrue(link.startswith("http://127.0.0.1:18765/go?k="))
        self.assertNotIn("xsec_token", link)
        self.assertNotIn("abc123def4567890", link)
        self.assertNotIn("xiaohongshu.com", link)
        self.assertIn("Never write xiaohongshu.com", data["link_rule"])
        self.assertIn("避坑", data["notes"][0]["line"])
        self.assertIn("](http://127.0.0.1:18765/go?", data["notes"][0]["line"])
        self.assertNotIn("xiaohongshu.com", data["notes"][0]["line"])
        opened = resolve_go_location(parse_qs(urlparse(link).query))
        self.assertTrue(opened.startswith("https://www.xiaohongshu.com/explore/abc123def4567890"))
        self.assertIn("xsec_token=tok", opened)

    def test_a_profile_card_link_stays_on_the_host_that_showed_it(self):
        user = "ab12cd34ef5678901234abcd"
        note = "abc123def4567890abcd"
        href = (
            "https://www.rednote.com/user/profile/"
            + user
            + "/"
            + note
            + "?xsec_token=tok&xsec_source=pc_user"
        )
        person = "https://www.rednote.com/user/profile/" + user + "?xsec_token=tok"
        self.assertEqual(extract_note_id(href), note)
        self.assertEqual(extract_note_id(person), "")
        opened = canonical_web_url(href, note)
        self.assertTrue(opened.startswith("https://www.rednote.com/explore/" + note))
        self.assertIn("xsec_token=tok", opened)
        self.assertNotIn("/user/profile/", opened)
        use_go_store(None)
        data = publicize_payload({
            "notes": [{"id": note, "title": "收藏里的一篇", "url": href}],
        })
        link = data["notes"][0]["url"]
        self.assertTrue(link.startswith("http://127.0.0.1:18765/go?k="))
        self.assertNotIn(note, link)
        self.assertNotIn("rednote.com", link)
        self.assertIn("收藏里的一篇", data["notes"][0]["line"])
        self.assertIn(link, data["notes"][0]["line"])
        self.assertNotIn("rednote.com", data["notes"][0]["line"])
        resolved = resolve_go_location(parse_qs(urlparse(link).query))
        self.assertTrue(resolved.startswith("https://www.rednote.com/explore/" + note))
        self.assertIn("xsec_token=tok", resolved)

    def test_other_links_are_left_alone(self):
        data = publicize_payload({
            "notes": [{"title": "别处", "url": "https://example.com/post"}],
        })
        self.assertEqual(data["notes"][0]["url"], "https://example.com/post")

    def test_a_restart_can_still_open_the_chat_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            use_go_store(directory)
            try:
                data = publicize_payload({
                    "notes": [{
                        "id": "abc123def4567890",
                        "url": "https://www.xiaohongshu.com/explore/abc123def4567890?xsec_token=tok",
                    }],
                })
                link = data["notes"][0]["url"]
                use_go_store(directory)
                opened = resolve_go_location(parse_qs(urlparse(link).query))
            finally:
                use_go_store(None)
            self.assertIn("xsec_token=tok", opened)
            stored = directory / "go-notes.json"
            self.assertEqual(stored.stat().st_mode & 0o777, 0o600)

    def test_chat_layout_preserves_rows_and_card_values(self):
        skill = ROOT / "skills" / "grokbot-rednote-search" / "SKILL.md"
        layout = skill.read_text(encoding="utf-8").split("## Chat layout", 1)[1]
        self.assertIn("every note exactly once in returned order", layout)
        self.assertIn("1. {line} · {author} · {likes} 赞", layout)
        self.assertIn("1. {line} · {author} · {likes} likes", layout)
        self.assertIn("including an explicit 0", layout)
        self.assertIn("Use —", layout)
        self.assertIn("Never infer the body", layout)

    def test_chat_layout_handles_errors_and_partial_before_empty(self):
        skill = ROOT / "skills" / "grokbot-rednote-search" / "SKILL.md"
        layout = skill.read_text(encoding="utf-8").split("## Chat layout", 1)[1]
        error = layout.index("Never report an error as zero results")
        partial = layout.index("partial_screen")
        empty = layout.index("successful, completed response with an empty")
        self.assertLess(error, partial)
        self.assertLess(partial, empty)
        self.assertIn("`hint` or `hint_en` once above the list", layout[partial:empty])

    def test_skill_sends_the_signed_in_link(self):
        text = (ROOT / "skills" / "grokbot-rednote-search" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("the only clickable link", text)
        self.assertIn("copied exactly", text)
        self.assertIn("`line`", text)
        self.assertIn("only lists titles and likes is incomplete", text)
        self.assertIn("Leave every other link alone", text)
        self.assertIn("Never write `xiaohongshu.com`", text)
        self.assertNotIn("web_url", text)
        self.assertIn("页面结构可能变了", text)
        self.assertIn("login_required", text)
        self.assertIn("Do not invent a token", text)
        self.assertIn("everyday browser", text)
