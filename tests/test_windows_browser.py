#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Windows browser choice and DevTools session. Does not launch a browser."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import windows_browser as browser
from account import remember_account  # noqa: E402
from search_query import ChromeError  # noqa: E402
from windows_browser import (  # noqa: E402
    DEBUG_PORT,
    _profile_id,
    STRUCTURE_MESSAGE,
    WindowsChromeSession,
    browser_profile_dir,
    choose_browser,
    choose_origin,
    chrome_candidates,
    cookie_sites,
    decode_server_frames,
    decide_launch,
    edge_candidates,
    encode_client_frame,
    interpret_retrieval,
    logged_in_cookie,
    pick_existing_page,
    progid_kind,
    value_from_evaluate,
)


class BrowserChoiceTests(unittest.TestCase):
    def test_progid_kinds(self):
        self.assertEqual(progid_kind("ChromeHTML"), "chrome")
        self.assertEqual(progid_kind("ChromeBHTML"), "chrome")
        self.assertEqual(progid_kind("MSEdgeHTM"), "edge")
        self.assertEqual(progid_kind("FirefoxURL-308046B0AF4A39CB"), "")

    def test_prefers_the_default_when_it_is_installed(self):
        self.assertEqual(choose_browser("MSEdgeHTM", {"chrome", "edge"}), "edge")
        self.assertEqual(choose_browser("ChromeHTML", {"chrome", "edge"}), "chrome")

    def test_falls_back_to_chrome_then_edge(self):
        self.assertEqual(choose_browser("FirefoxURL", {"chrome", "edge"}), "chrome")
        self.assertEqual(choose_browser("", {"edge"}), "edge")

    def test_refuses_when_neither_browser_is_installed(self):
        with self.assertRaises(ChromeError) as caught:
            choose_browser("ChromeHTML", set())
        self.assertIn("Chrome", str(caught.exception))
        self.assertIn("Edge", str(caught.exception))

    def test_candidate_paths_are_not_the_everyday_profile(self):
        env = {
            "LOCALAPPDATA": "C:\\Users\\ada\\AppData\\Local",
            "PROGRAMFILES": "C:\\Program Files",
            "PROGRAMFILES(X86)": "C:\\Program Files (x86)",
        }
        chrome = chrome_candidates(env)
        edge = edge_candidates(env)
        self.assertIn(
            Path("C:/Program Files/Google/Chrome/Application/chrome.exe"),
            chrome,
        )
        self.assertIn(
            Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"),
            edge,
        )
        joined = " ".join(str(path) for path in chrome + edge).casefold()
        self.assertNotIn("user data", joined)

    def test_profile_lives_under_the_windows_state_dir(self):
        state = Path("C:/Users/ada/AppData/Local/Grokbot-RedNote")
        profile = browser_profile_dir("chrome", state)
        self.assertEqual(profile, state / "Browser" / "Chrome")
        self.assertNotIn("google", str(profile).casefold())


class LaunchDecisionTests(unittest.TestCase):
    def test_windows_listener_must_own_profile_and_port(self):
        exe = r"C:\Program Files\Edge\msedge.exe"
        profile = r"C:\User Data\Browser\Edge"
        cmd = subprocess.list2cmdline(browser.launch_args(exe, profile))
        with mock.patch.object(sys, "platform", "win32"), mock.patch.object(subprocess, "check_output") as output:
            for line in (cmd, cmd.replace(profile, profile + "2"), cmd.replace("18766", "18767"),
                         cmd + " --type=renderer", cmd + " --user-data-dir=other", ""):
                output.return_value = json.dumps(dict(ProcessId=42, ExecutablePath=exe, CommandLine=line))
                if line == cmd:
                    self.assertEqual(decide_launch(True, [], profile), "attach")
                else:
                    with self.assertRaisesRegex(ChromeError, "Cannot verify"):
                        decide_launch(True, [cmd], profile)

    def test_mac_listener_uses_only_listening_pid(self):
        profile = "/Users/test/Library/Application Support/Grokbot-RedNote/Browser/Chrome"
        cmd = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome "
               "--user-data-dir=" + profile + " --remote-debugging-port=18766 --no-first-run")
        with mock.patch.object(sys, "platform", "darwin"), mock.patch.object(subprocess, "check_output") as output:
            output.side_effect = ["42", cmd]
            self.assertEqual(decide_launch(True, [], profile), "attach")
            self.assertIn("42", output.call_args.args[0])
            for rows in (["42", cmd.replace(profile, profile + " old")], ["42", cmd.replace("Google Chrome", "Other")],
                         ["42\n43"], [OSError()]):
                output.side_effect = rows
                with self.assertRaisesRegex(ChromeError, "Cannot verify"):
                    decide_launch(True, [cmd], profile)

    def test_debugger_url_cannot_redirect_to_another_listener(self):
        with mock.patch("socket.create_connection") as connect:
            for url in ("ws://127.0.0.1:9222/page", "ws://example.org:18766/page"):
                with self.assertRaises(ChromeError):
                    browser.WsClient(url)
            connect.assert_not_called()

    def test_unknown_listener_blocks_cleanup(self):
        from chrome_session import MacConnector
        for connector in (browser.LiveConnector(), MacConnector()):
            connector.profile = "/dedicated"
            with mock.patch.object(browser, "_listener_process", side_effect=OSError()), \
                    mock.patch.object(connector, "close") as close, mock.patch("os.kill") as kill:
                connector.quit_browser()
                close.assert_not_called()
                kill.assert_not_called()

    def test_busy_when_the_profile_is_open_without_the_port(self):
        self.assertEqual(
            decide_launch(False, ["chrome.exe --user-data-dir=C:\\Profile"], "c:\\profile"),
            "busy",
        )

    def test_launch_when_nothing_owns_the_profile(self):
        self.assertEqual(
            decide_launch(False, ["chrome.exe --user-data-dir=C:\\Everyday"], "C:\\profile"),
            "launch",
        )


class FrameTests(unittest.TestCase):
    def test_client_frame_roundtrip(self):
        text = "你好" * 40
        frame = encode_client_frame(text, b"\x01\x02\x03\x04")
        opcode, payload = decode_server_frames(unmask_client_frame(frame))
        self.assertEqual(opcode, 0x1)
        self.assertEqual(payload.decode("utf-8"), text)


def unmask_client_frame(frame: bytes) -> bytes:
    """Turn a masked client frame into the unmasked frame a server would send back."""
    length = frame[1] & 0x7F
    offset = 2
    if length == 126:
        offset = 4
    elif length == 127:
        offset = 10
    mask = frame[offset:offset + 4]
    payload = bytes(b ^ mask[i % 4] for i, b in enumerate(frame[offset + 4:]))
    header = bytearray(frame[:offset])
    header[1] = header[1] & 0x7F
    return bytes(header) + payload


class EvaluateTests(unittest.TestCase):
    def test_reads_a_json_string(self):
        raw = value_from_evaluate({
            "result": {"type": "string", "value": "{\"ok\": true}"},
        })
        self.assertEqual(raw, "{\"ok\": true}")

    def test_exception_is_an_error(self):
        with self.assertRaises(ChromeError):
            value_from_evaluate({
                "exceptionDetails": {"text": "boom"},
                "result": {"type": "object", "subtype": "error"},
            })


class _Page:
    def __init__(self, cookies=None):
        self.calls = []
        if cookies is None:
            cookies = [{"name": "web_session", "value": "abc", "domain": ".xiaohongshu.com"}]
        self.cookies = cookies

    def call(self, method, params=None, timeout=30):
        params = params or {}
        self.calls.append((method, params))
        if method == "Network.getCookies":
            return {"cookies": self.cookies}
        if method == "Runtime.evaluate":
            expr = params.get("expression") or ""
            if expr == "document.readyState":
                return {"result": {"type": "string", "value": "complete"}}
            if "window.scrollTo" in expr:
                return {"result": {"type": "boolean", "value": True}}
            if "最多点赞" in expr:
                return {"result": {"type": "string", "value": json.dumps({
                    "ok": True, "applied": True, "clicked": "最多点赞",
                })}}
            return {"result": {"type": "string", "value": json.dumps({
                "ok": True,
                "notes": [{"title": "补光", "url": "https://www.rednote.com/explore/abc"}],
            })}}
        return {}


class _Connector:
    def __init__(self):
        self.page = _Page()
        self.closed = False
        self.quit = False

    def connect(self):
        return self.page

    def close(self):
        self.closed = True

    def quit_browser(self):
        self.quit = True
        self.closed = True


class SessionTests(unittest.TestCase):
    def setUp(self):
        state = tempfile.TemporaryDirectory()
        self.addCleanup(state.cleanup)
        self.directory = Path(state.name)
        patch = mock.patch("windows_browser.current_state_dir", return_value=self.directory)
        patch.start()
        self.addCleanup(patch.stop)

    def test_likes_search_navigates_and_returns_notes(self):
        connector = _Connector()
        session = WindowsChromeSession(connector=connector, sleep=lambda _seconds: None)
        data = session.search("补光", sort="likes")
        navigations = [
            params.get("url")
            for method, params in connector.page.calls
            if method == "Page.navigate"
        ]
        self.assertEqual(len(navigations), 1)
        self.assertTrue(navigations[0].startswith("https://www.xiaohongshu.com/search_result?"))
        self.assertIn("keyword=%E8%A1%A5%E5%85%89", navigations[0])
        self.assertIn("sort=popularity_descending", navigations[0])
        self.assertEqual(data["notes"][0]["title"], "补光")
        self.assertEqual(data["sort"], "likes")
        self.assertTrue(data["sort_filter"]["applied"])
        self.assertTrue(connector.quit)

    def test_hot_request_opens_the_discover_feed(self):
        connector = _Connector()
        session = WindowsChromeSession(connector=connector, sleep=lambda _seconds: None)
        data = session.search("今日热点")
        urls = [
            params.get("url")
            for method, params in connector.page.calls
            if method == "Page.navigate"
        ]
        expressions = [
            params.get("expression") or ""
            for method, params in connector.page.calls
            if method == "Runtime.evaluate"
        ]
        self.assertEqual(urls, ["https://www.xiaohongshu.com/explore"])
        self.assertEqual(data["retrieval"], "browse")
        self.assertFalse(any("最多点赞" in expr for expr in expressions))
        self.assertFalse(any("scrollTo(0, 900)" in expr for expr in expressions))

    def test_comprehensive_skips_the_likes_filter(self):
        connector = _Connector()
        session = WindowsChromeSession(connector=connector, sleep=lambda _seconds: None)
        session.search("补光", sort="comprehensive")
        urls = [
            params.get("url")
            for method, params in connector.page.calls
            if method == "Page.navigate"
        ]
        expressions = [
            params.get("expression") or ""
            for method, params in connector.page.calls
            if method == "Runtime.evaluate"
        ]
        self.assertNotIn("popularity_descending", urls[0])
        self.assertFalse(any("最多点赞" in expr for expr in expressions))

    def test_profile_route_excludes_notes(self):
        user = "a" * 24
        profile = "https://www.rednote.com/user/profile/" + user
        self.assertEqual(_profile_id(profile + "/?from=nav"), user)
        self.assertEqual(_profile_id(profile + "/" + "b" * 24), "")
        self.assertEqual(_profile_id("https://www.rednote.com/?next=" + profile), "")

    def test_missing_login_uses_saved_international_origin(self):
        remember_account({"profile_url": "https://www.rednote.com/user/profile/" + "a" * 24}, self.directory)
        connector = _Connector()
        connector.page = _Page(cookies=[])
        session = WindowsChromeSession(connector=connector, sleep=lambda _seconds: None)
        self.assertTrue(session.search("补光")["loginWall"])
        self.assertEqual([p["url"] for method, p in connector.page.calls if method == "Page.navigate"],
                         ["https://www.rednote.com/"])

    def test_missing_login_is_not_a_completed_read(self):
        connector = _Connector()
        connector.page = _Page(cookies=[])
        session = WindowsChromeSession(connector=connector, sleep=lambda _seconds: None)
        data = session.search("补光")
        self.assertTrue(data["loginWall"])
        self.assertFalse(data["completed"])
        self.assertIn("already on screen", data["sign_in"])
        self.assertEqual(data["notes"], [])
        self.assertFalse(connector.quit)
        navigations = [
            params.get("url")
            for method, params in connector.page.calls
            if method == "Page.navigate"
        ]
        self.assertEqual(navigations, ["https://www.xiaohongshu.com/"])

    def test_international_sign_in_is_reused(self):
        connector = _Connector()
        connector.page = _Page(cookies=[{"name": "web_session", "value": "abc", "domain": ".rednote.com"}])
        session = WindowsChromeSession(connector=connector, sleep=lambda _seconds: None)
        session.search("补光")
        navigations = [
            params.get("url")
            for method, params in connector.page.calls
            if method == "Page.navigate"
        ]
        self.assertTrue(navigations[0].startswith("https://www.rednote.com/search_result?"))

    def test_close_window_closes_the_page(self):
        connector = _Connector()
        session = WindowsChromeSession(connector=connector, sleep=lambda _seconds: None)
        session.close_window()
        self.assertTrue(connector.closed)


class OpenPageTests(unittest.TestCase):
    def test_saved_page_stays_when_it_is_still_open(self):
        pages = [
            {
                "type": "page",
                "id": "saved",
                "url": "https://www.xiaohongshu.com/login",
                "webSocketDebuggerUrl": "ws://saved",
            },
            {
                "type": "page",
                "id": "blank",
                "url": "about:blank",
                "webSocketDebuggerUrl": "ws://blank",
            },
        ]
        self.assertEqual(pick_existing_page(pages, "saved")["id"], "saved")

    def test_leftover_page_is_reused_instead_of_a_new_window(self):
        pages = [
            {
                "type": "page",
                "id": "blank",
                "url": "about:blank",
                "webSocketDebuggerUrl": "ws://blank",
            },
            {
                "type": "page",
                "id": "home",
                "url": "https://www.xiaohongshu.com/explore",
                "webSocketDebuggerUrl": "ws://home",
            },
        ]
        self.assertEqual(pick_existing_page(pages, "missing")["id"], "home")

    def test_ignores_targets_that_are_not_pages(self):
        pages = [
            {"type": "iframe", "id": "frame", "webSocketDebuggerUrl": "ws://frame"},
            {"type": "page", "id": "bare"},
        ]
        self.assertIsNone(pick_existing_page(pages, "bare"))
        self.assertIsNone(pick_existing_page([], ""))

    def test_login_cookie_is_web_session(self):
        self.assertTrue(logged_in_cookie([{"name": "web_session", "value": "abc"}]))
        self.assertFalse(logged_in_cookie([{"name": "web_session", "value": ""}]))
        self.assertFalse(logged_in_cookie([{"name": "a1", "value": "abc"}]))
        self.assertFalse(logged_in_cookie(None))

    def test_origin_follows_the_signed_in_site(self):
        self.assertEqual(cookie_sites([
            {"name": "web_session", "value": "abc", "domain": ".xiaohongshu.com"},
            {"name": "web_session", "value": "xyz", "domain": ".rednote.com"},
        ]), {"domestic", "international"})
        # One cookie site wins.
        self.assertEqual(choose_origin({"international"}), "https://www.rednote.com")
        self.assertEqual(choose_origin({"domestic"}), "https://www.xiaohongshu.com")
        self.assertEqual(choose_origin(set()), "https://www.xiaohongshu.com")
        # Both present: prefer saved profile host, then current page host.
        self.assertEqual(
            choose_origin(
                {"domestic", "international"},
                profile_url="https://www.rednote.com/user/profile/abc",
            ),
            "https://www.rednote.com",
        )
        self.assertEqual(
            choose_origin(
                {"domestic", "international"},
                profile_url="https://www.xiaohongshu.com/user/profile/abc",
            ),
            "https://www.xiaohongshu.com",
        )
        self.assertEqual(
            choose_origin(
                {"domestic", "international"},
                page_url="https://www.rednote.com/explore",
            ),
            "https://www.rednote.com",
        )
        # No hint when both exist: keep domestic as the last resort.
        self.assertEqual(choose_origin({"domestic", "international"}), "https://www.xiaohongshu.com")

    def test_empty_unparsed_page_is_not_an_empty_result(self):
        data = interpret_retrieval({"ok": True, "notes": [], "expectedFeed": False, "noteAnchorCount": 0})
        self.assertTrue(data["structureChanged"])
        self.assertEqual(data["structureMessage"], STRUCTURE_MESSAGE)
        self.assertFalse(data["completed"])
        self.assertEqual(data["notes"], [])

    def test_known_feed_with_no_cards_stays_empty(self):
        data = interpret_retrieval({"ok": True, "notes": [], "expectedFeed": True, "noteAnchorCount": 0})
        self.assertFalse(data["structureChanged"])
        self.assertTrue(data["completed"])
        self.assertEqual(data["count"], 0)

    def test_sign_in_wall_drops_any_notes(self):
        data = interpret_retrieval({
            "ok": True,
            "loginWall": True,
            "notes": [{"title": "补光"}],
        })
        self.assertTrue(data["loginWall"])
        self.assertFalse(data["completed"])
        self.assertEqual(data["notes"], [])


class LaunchArgsTests(unittest.TestCase):
    def test_spawn_uses_our_port_and_profile(self):
        from windows_browser import launch_args

        args = launch_args(
            "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
            "C:\\Users\\ada\\AppData\\Local\\Grokbot-RedNote\\Browser\\Chrome",
        )
        self.assertEqual(args[0], "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe")
        self.assertIn("--remote-debugging-port=%d" % DEBUG_PORT, args)
        self.assertIn(
            "--user-data-dir=C:\\Users\\ada\\AppData\\Local\\Grokbot-RedNote\\Browser\\Chrome",
            args,
        )
        self.assertIn("--window-position=-2400,-2400", args)
        self.assertNotIn("--headless", " ".join(args))
        self.assertEqual(DEBUG_PORT, 18766)
