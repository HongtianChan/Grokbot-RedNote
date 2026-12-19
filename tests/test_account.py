#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Own collects and likes. No browser, and no real account is written here."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from account import load_account, merge_account, parse_profile_href, remember_account  # noqa: E402
from note_urls import publicize_payload  # noqa: E402
from search_query import (  # noqa: E402
    library_keyword,
    library_kind,
    normalize_library_tab,
    plan_retrieval,
)
from windows_browser import finish_library_read, present_retrieved_notes, run_page_search  # noqa: E402

USER = "ab12cd34ef5678901234abcd"
OTHER = "cd34ef56ab7890123456cdef"
PROFILE = (
    "https://www.xiaohongshu.com/user/profile/"
    + USER
    + "?xsec_token=fresh&xsec_source=pc_user"
)
OLD = (
    "https://www.xiaohongshu.com/user/profile/"
    + USER
    + "?xsec_token=old&xsec_source=pc_user"
)


class PhraseTests(unittest.TestCase):
    def test_own_collects_and_likes_are_a_library_read(self):
        collects = (
            "我的收藏",
            "帮我看看我的收藏",
            "我想看我的收藏",
            "自己的收藏",
            "我收藏的笔记",
            "我的收藏夹",
            "my collections",
            "my saves",
        )
        likes = (
            "我的点赞",
            "我的喜欢",
            "自己的喜欢",
            "自己的点赞",
            "我赞过的笔记",
            "我点过赞",
            "我点的赞",
            "my likes",
            "看看我的收藏和点赞",
        )
        for text in collects:
            self.assertEqual(library_kind(text), "collects", msg=repr(text))
            plan = plan_retrieval(text)
            self.assertEqual(plan["mode"], "library", msg=repr(text))
            self.assertEqual(plan["tab"], "collects", msg=repr(text))
            self.assertEqual(plan["url"], "", msg=repr(text))
            self.assertIsNone(plan["sort"], msg=repr(text))
        for text in likes:
            self.assertEqual(library_kind(text), "likes" if "收藏" not in text else "collects", msg=repr(text))
            plan = plan_retrieval(text)
            self.assertEqual(plan["mode"], "library", msg=repr(text))
            self.assertIsNone(plan["sort"], msg=repr(text))

    def test_a_subject_that_mentions_collects_stays_a_search(self):
        for text in ("收藏", "点赞", "收藏夹收纳", "租房", "敏感肌 求推荐"):
            self.assertEqual(library_kind(text), "", msg=repr(text))
            self.assertEqual(plan_retrieval(text)["mode"], "search", msg=repr(text))
        self.assertEqual(plan_retrieval("今日热点")["mode"], "browse")
        self.assertEqual(plan_retrieval("帮我搜索补光")["mode"], "search")

    def test_tab_query_maps_without_a_profile_address(self):
        self.assertEqual(normalize_library_tab("收藏"), "collects")
        self.assertEqual(normalize_library_tab("喜欢"), "likes")
        self.assertEqual(normalize_library_tab("likes"), "likes")
        self.assertEqual(normalize_library_tab(""), "")
        self.assertEqual(library_keyword("collects"), "我的收藏")
        self.assertEqual(library_keyword("likes"), "我的点赞")
        self.assertEqual(library_keyword("other"), "")


class ProfileRecordTests(unittest.TestCase):
    def test_keeps_the_host_that_issued_the_token(self):
        href = (
            "https://www.rednote.com/user/profile/"
            + USER
            + "?xsec_token=abc&xsec_source=pc_user&channel=1"
        )
        parsed = parse_profile_href(href)
        self.assertTrue(parsed["profile_url"].startswith("https://www.rednote.com/user/profile/" + USER))
        self.assertIn("xsec_token=abc", parsed["profile_url"])
        self.assertIn("xsec_source=pc_user", parsed["profile_url"])
        self.assertNotIn("channel", parsed["profile_url"])

    def test_rejects_other_hosts_and_invented_shapes(self):
        self.assertEqual(parse_profile_href("javascript:alert(1)"), {})
        self.assertEqual(parse_profile_href("https://example.com/user/profile/" + USER), {})
        self.assertEqual(parse_profile_href("http://www.xiaohongshu.com/user/profile/" + USER), {})
        self.assertEqual(parse_profile_href("https://www.xiaohongshu.com/user/profile/short"), {})
        self.assertEqual(parse_profile_href("https://www.xiaohongshu.com/explore/" + USER), {})

    def test_a_different_signed_in_person_replaces_the_saved_one(self):
        saved = parse_profile_href("https://www.xiaohongshu.com/user/profile/" + OTHER)
        seen = {
            "profileUrl": PROFILE,
            "pageUrl": "https://www.xiaohongshu.com/user/profile/" + OTHER,
        }
        merged = merge_account(saved, seen)
        self.assertEqual(merged["user_id"], USER)
        self.assertIn("xsec_token=fresh", merged["profile_url"])

    def test_unknown_self_link_keeps_only_a_previously_saved_account(self):
        saved = parse_profile_href(OLD)
        seen = {"userId": "", "profileUrl": "", "pageUrl": "https://www.rednote.com/user/profile/" + OTHER}
        self.assertEqual(merge_account(saved, seen), saved)
        self.assertEqual(merge_account({}, seen), {})

    def test_tokenless_refresh_preserves_same_account_until_a_fresh_token_arrives(self):
        saved = parse_profile_href(OLD)
        bare = PROFILE.split("?")[0]
        for page in ("", bare):
            self.assertEqual(merge_account(saved, {"profileUrl": bare, "pageUrl": page}), saved)
        refreshed = merge_account(saved, {"profileUrl": bare, "pageUrl": PROFILE})
        self.assertEqual(refreshed, parse_profile_href(PROFILE))

    def test_tokenless_account_switch_never_inherits_the_previous_token(self):
        bare = "https://www.xiaohongshu.com/user/profile/" + OTHER
        seen = {"profileUrl": bare, "pageUrl": PROFILE}
        self.assertEqual(merge_account(parse_profile_href(OLD), seen), parse_profile_href(bare))

    def test_the_address_bar_refreshes_the_token_for_the_same_person(self):
        saved = parse_profile_href("https://www.xiaohongshu.com/user/profile/" + USER)
        seen = {"pageUrl": PROFILE}
        merged = merge_account(saved, seen)
        self.assertIn("xsec_token=fresh", merged["profile_url"])
        other_page = {
            "profileUrl": PROFILE,
            "pageUrl": "https://www.xiaohongshu.com/user/profile/" + OTHER + "?xsec_token=nope",
        }
        self.assertEqual(merge_account(saved, other_page)["user_id"], USER)
        self.assertNotIn("nope", merge_account(saved, other_page)["profile_url"])

    def test_roundtrip_stays_in_the_given_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            remember_account({"profile_url": PROFILE, "user_id": "ignored"}, directory)
            path = directory / "account.json"
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            loaded = load_account(directory)
            self.assertEqual(loaded["user_id"], USER)
            self.assertNotIn("channel", loaded["profile_url"])
            remember_account({"profile_url": "https://example.com/user/profile/" + USER}, directory)
            self.assertEqual(load_account(directory)["user_id"], USER)


class LibraryReadTests(unittest.TestCase):
    def test_an_empty_tab_is_empty(self):
        data = finish_library_read(
            {"ok": True, "notes": [], "noteAnchorCount": 0, "expectedFeed": False},
            True,
        )
        self.assertTrue(data["completed"])
        self.assertEqual(data["notes"], [])
        self.assertFalse(data["structureChanged"])

    def test_notes_that_could_not_be_parsed_stay_a_structure_change(self):
        data = finish_library_read(
            {"ok": True, "notes": [], "noteAnchorCount": 3, "expectedFeed": False},
            True,
        )
        self.assertTrue(data["structureChanged"])
        self.assertFalse(data["completed"])

    def test_visible_cards_without_a_note_link_are_not_an_empty_collection(self):
        data = finish_library_read(
            {
                "ok": True,
                "notes": [],
                "noteAnchorCount": 0,
                "cardCount": 4,
                "expectedFeed": True,
            },
            True,
        )
        self.assertTrue(data["structureChanged"])
        self.assertFalse(data["completed"])
        self.assertEqual(data["notes"], [])

    def test_a_tab_with_no_cards_stays_empty(self):
        data = finish_library_read(
            {
                "ok": True,
                "notes": [],
                "noteAnchorCount": 0,
                "cardCount": 0,
                "expectedFeed": True,
            },
            True,
        )
        self.assertTrue(data["completed"])
        self.assertFalse(data["structureChanged"])
        self.assertEqual(data["notes"], [])

    def test_a_missed_tab_does_not_return_the_notes_already_on_screen(self):
        data = finish_library_read(
            {"ok": True, "notes": [{"title": "posted"}], "noteAnchorCount": 1, "expectedFeed": True},
            False,
        )
        self.assertTrue(data["structureChanged"])
        self.assertEqual(data["notes"], [])

    def test_duplicate_links_on_a_full_screen_stay_complete(self):
        notes = [{"title": "n%d" % index, "id": "n%d" % index} for index in range(6)]
        data = finish_library_read(
            {
                "ok": True,
                "notes": notes,
                "noteAnchorCount": 18,
                "cardCount": 6,
                "linkedNoteCount": 6,
                "expectedFeed": True,
            },
            True,
        )
        self.assertTrue(data["completed"])
        self.assertFalse(data.get("partial"))
        self.assertEqual([item["title"] for item in data["notes"]], [item["title"] for item in notes])

    def test_one_missing_distinct_note_marks_the_screen_partial(self):
        for cards in (0, 2):
            data = finish_library_read({
                "ok": True, "notes": [{"id": "a", "title": "one"}],
                "noteAnchorCount": 3, "linkedNoteCount": 2, "cardCount": cards,
            }, True)
            result = present_retrieved_notes(data, plan_retrieval("我的收藏"))
            self.assertEqual(result["stop"], "partial_screen")
            self.assertFalse(result["completed"])
            self.assertEqual(result["recognized"], 1)
            self.assertIn("2", result["hint_en"])

    def test_many_duplicate_anchors_for_one_note_stay_complete(self):
        data = finish_library_read({
            "ok": True, "notes": [{"id": "a", "title": "one"}],
            "noteAnchorCount": 10, "linkedNoteCount": 1, "cardCount": 1,
        }, True)
        self.assertTrue(data["completed"])
        self.assertFalse(data.get("partial"))

    def test_a_short_library_read_is_not_a_complete_success(self):
        data = finish_library_read(
            {
                "ok": True,
                "notes": [{"title": "only one", "id": "a"}],
                "noteAnchorCount": 18,
                "cardCount": 12,
                "linkedNoteCount": 8,
                "expectedFeed": True,
            },
            True,
        )
        self.assertFalse(data["completed"])
        self.assertTrue(data["partial"])
        self.assertEqual(data["recognized"], 1)
        self.assertEqual(data["cardCount"], 12)
        self.assertEqual(data["notes"][0]["title"], "only one")
        self.assertIn("12", data["hint"])
        self.assertIn("1", data["hint"])

    def test_library_presentation_keeps_page_order(self):
        notes = [
            {"title": "最新的一条", "likes": "12", "author": "甲"},
            {"title": "更早但赞更多", "likes": "65.4万", "author": "乙"},
        ]
        shown = present_retrieved_notes(
            {"notes": [dict(item) for item in notes]},
            {"mode": "library", "sort": "likes", "keyword": "我的点赞"},
        )
        self.assertEqual(
            [item["title"] for item in shown["notes"]],
            ["最新的一条", "更早但赞更多"],
        )
        self.assertNotIn("sort", shown)
        self.assertEqual(shown["stop"], "first_screen")
        self.assertTrue(shown["completed"])
        short = present_retrieved_notes(
            {
                "notes": [dict(notes[0])],
                "partial": True,
                "cardCount": 12,
                "recognized": 1,
            },
            {"mode": "library", "sort": None, "keyword": "我的点赞"},
        )
        self.assertFalse(short["completed"])
        self.assertEqual(short["stop"], "partial_screen")
        self.assertEqual(short["notes"][0]["title"], "最新的一条")
        self.assertNotIn("sort", short)

    def test_a_likes_search_is_still_ranked_by_likes(self):
        shown = present_retrieved_notes(
            {"notes": [
                {"title": "low", "likes": "1"},
                {"title": "high", "likes": "100"},
            ]},
            {"mode": "search", "sort": "likes", "keyword": "补光"},
        )
        self.assertEqual([item["title"] for item in shown["notes"]], ["high", "low"])
        self.assertEqual(shown["sort"], "likes")
        self.assertEqual(shown["stop"], "first_screen")


class _Page:
    def __init__(self, mode="discover", cookies=None, notes=None, applied=True, profile=PROFILE):
        self.mode = mode
        self.url = "about:blank"
        self.calls = []
        self.stick = applied
        self.selected = "收藏" if applied else "笔记"
        self.profile = profile
        self.notes = notes if notes is not None else [{
            "id": "abc123def4567890",
            "title": "收藏里的一篇",
            "url": "https://www.xiaohongshu.com/explore/abc123def4567890?xsec_token=tok",
            "author": "某人",
            "likes": "3",
        }]
        if cookies is None:
            cookies = [{"name": "web_session", "value": "abc", "domain": ".xiaohongshu.com"}]
        self.cookies = cookies

    def call(self, method, params=None, timeout=30):
        params = params or {}
        self.calls.append((method, params))
        if method == "Page.navigate":
            self.url = str(params.get("url") or "")
            return {}
        if method == "Network.getCookies":
            return {"cookies": self.cookies}
        if method == "Runtime.evaluate":
            expr = params.get("expression") or ""
            if expr == "document.readyState":
                return {"result": {"type": "string", "value": "complete"}}
            if "window.scrollTo" in expr:
                return {"result": {"type": "boolean", "value": True}}
            if expr.strip() == "JSON.stringify(location.href)":
                return {"result": {"type": "string", "value": json.dumps(self.url)}}
            if "account-scan" in expr:
                return {"result": {"type": "string", "value": json.dumps(self._account())}}
            if 'const tab = "' in expr:
                wanted = "收藏" if 'const tab = "collects"' in expr else "点赞"
                clicked = ""
                if 'const act = "click"' in expr and self.stick:
                    self.selected = wanted
                    clicked = wanted
                body = {
                    "ok": True,
                    "applied": self.selected == wanted,
                    "selected": self.selected,
                    "clicked": clicked,
                    "found": True,
                }
                return {"result": {"type": "string", "value": json.dumps(body)}}
            if "noteAnchorCount" in expr:
                body = {
                    "ok": True,
                    "notes": self.notes,
                    "noteAnchorCount": 0 if not self.notes else len(self.notes),
                    "expectedFeed": False,
                    "pageUrl": self.url,
                }
                return {"result": {"type": "string", "value": json.dumps(body)}}
        return {}

    def _account(self):
        empty = {
            "ok": True,
            "loginWall": False,
            "userId": "",
            "profileUrl": "",
            "pageUrl": self.url,
            "pageUserId": "",
        }
        if self.mode in ("empty", "blind"):
            return empty
        if self.mode == "unlanded":
            return {
                "ok": True,
                "userId": USER,
                "profileUrl": self.profile,
                "pageUrl": "https://www.xiaohongshu.com/explore",
                "pageUserId": "",
            }
        if self.mode == "stale" and "xsec_token=old" in self.url:
            return {
                "ok": True,
                "userId": USER,
                "profileUrl": PROFILE,
                "pageUrl": "https://www.xiaohongshu.com/explore",
                "pageUserId": "",
            }
        on_profile = ("/user/profile/" + USER) in self.url
        on_home = "/explore" in self.url or self.url.rstrip("/").endswith(".com")
        if self.mode == "sidebar" or on_profile or on_home:
            return {
                "ok": True,
                "userId": USER,
                "profileUrl": self.url if on_profile else self.profile,
                "pageUrl": self.url,
                "pageUserId": USER if on_profile else "",
            }
        return empty


def _navigations(page: _Page) -> list:
    return [params.get("url") for method, params in page.calls if method == "Page.navigate"]


def _expressions(page: _Page) -> list:
    return [
        params.get("expression") or ""
        for method, params in page.calls
        if method == "Runtime.evaluate"
    ]


class LibraryFlowTests(unittest.TestCase):
    def test_a_saved_profile_opens_that_tab(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            remember_account({"profile_url": PROFILE}, directory)
            page = _Page()
            data = run_page_search(page, "我的收藏", None, lambda _seconds: None, lambda *_args, **_kwargs: None, directory)
            self.assertEqual(_navigations(page), [PROFILE])
            self.assertEqual(data["retrieval"], "library")
            self.assertEqual(data["library"], "collects")
            self.assertEqual(data["notes"][0]["title"], "收藏里的一篇")
            self.assertTrue(data["completed"])
            shown = publicize_payload(data)
            blob = json.dumps(shown, ensure_ascii=False)
            self.assertNotIn(USER, blob)
            self.assertNotIn("xsec_token=fresh", blob)
            self.assertNotIn("profile_url", shown)
            self.assertTrue(shown["notes"][0]["url"].startswith("http://127.0.0.1:18765/go?"))
            self.assertEqual(data["selected"], "收藏")

    def test_the_first_read_learns_the_link_from_the_signed_in_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            page = _Page()
            data = run_page_search(page, "帮我看看我的点赞", None, lambda _seconds: None, lambda *_args, **_kwargs: None, directory)
            self.assertEqual(_navigations(page)[0], "https://www.xiaohongshu.com/explore")
            self.assertEqual(_navigations(page)[1], PROFILE)
            self.assertEqual(data["library"], "likes")
            self.assertEqual(load_account(directory)["user_id"], USER)
            self.assertTrue(load_account(directory)["profile_url"].startswith("https://www.xiaohongshu.com/"))

    def test_a_search_remembers_the_sidebar_link_for_later(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            page = _Page(mode="sidebar")
            run_page_search(page, "补光", "likes", lambda _seconds: None, lambda *_args, **_kwargs: None, directory)
            self.assertEqual(len(_navigations(page)), 1)
            self.assertIn("search_result", _navigations(page)[0])
            self.assertEqual(load_account(directory)["user_id"], USER)

    def test_no_profile_link_is_not_an_empty_collection(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            page = _Page(mode="empty")
            data = run_page_search(page, "我的收藏", None, lambda _seconds: None, lambda *_args, **_kwargs: None, directory)
            self.assertTrue(data["accountUnknown"])
            self.assertEqual(data["stop"], "account_unknown")
            self.assertEqual(data["notes"], [])
            self.assertFalse(data.get("completed"))
            self.assertEqual(_navigations(page), ["https://www.xiaohongshu.com/explore"])
            self.assertFalse((directory / "account.json").exists())
            self.assertNotIn(USER, json.dumps(data))

    def test_a_stale_token_is_refreshed_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            remember_account({"profile_url": OLD}, directory)
            page = _Page(mode="stale")
            data = run_page_search(page, "我的收藏", None, lambda _seconds: None, lambda *_args, **_kwargs: None, directory)
            self.assertEqual(_navigations(page), [OLD, "https://www.xiaohongshu.com/explore", PROFILE])
            self.assertTrue(data["completed"])
            self.assertIn("xsec_token=fresh", load_account(directory)["profile_url"])

    def test_a_profile_that_never_opens_stops_after_one_refresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            remember_account({"profile_url": PROFILE}, directory)
            page = _Page(mode="unlanded")
            data = run_page_search(page, "我的收藏", None, lambda _seconds: None, lambda *_args, **_kwargs: None, directory)
            self.assertEqual(_navigations(page), [PROFILE, "https://www.xiaohongshu.com/explore"])
            self.assertTrue(data["structureChanged"])
            self.assertEqual(data["notes"], [])

    def test_a_closed_tab_asks_the_user_to_click_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            remember_account({"profile_url": PROFILE}, directory)
            page = _Page(applied=False)
            shown = []
            data = run_page_search(
                page,
                "我的收藏",
                None,
                lambda _seconds: None,
                lambda _page, visible: shown.append(visible),
                directory,
            )
            self.assertTrue(data["needsTab"])
            self.assertEqual(data["stop"], "needs_tab")
            self.assertFalse(data.get("structureChanged"))
            self.assertEqual(data["notes"], [])
            self.assertIn("收藏", data["hint"])
            self.assertNotIn(USER, data["hint"])
            self.assertEqual(data["selected"], "笔记")
            self.assertEqual(_navigations(page), [PROFILE])
            self.assertTrue(shown[-1])

    def test_a_profile_already_open_is_not_reloaded(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            remember_account({"profile_url": PROFILE}, directory)
            page = _Page(mode="blind")
            page.url = PROFILE
            data = run_page_search(page, "我的收藏", None, lambda _seconds: None, lambda *_args, **_kwargs: None, directory)
            self.assertEqual(_navigations(page), [])
            self.assertTrue(data["completed"])
            self.assertEqual(data["selected"], "收藏")
            self.assertEqual(data["notes"][0]["title"], "收藏里的一篇")

    def test_likes_stay_at_the_top_and_keep_page_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            remember_account({"profile_url": PROFILE}, directory)
            page = _Page(notes=[
                {
                    "id": "1111111111111111",
                    "title": "最新的一条",
                    "url": "https://www.xiaohongshu.com/explore/1111111111111111?xsec_token=tok",
                    "author": "甲",
                    "likes": "12",
                },
                {
                    "id": "2222222222222222",
                    "title": "更早但赞更多",
                    "url": "https://www.xiaohongshu.com/explore/2222222222222222?xsec_token=tok",
                    "author": "乙",
                    "likes": "65.4万",
                },
            ])
            data = run_page_search(
                page,
                "我的点赞",
                "likes",
                lambda _seconds: None,
                lambda *_args, **_kwargs: None,
                directory,
            )
            scrolls = [expr for expr in _expressions(page) if "scrollTo" in expr]
            self.assertTrue(scrolls)
            self.assertTrue(all("scrollTo(0, 0)" in expr for expr in scrolls))
            self.assertFalse(any("scrollTo(0, 900)" in expr for expr in _expressions(page)))
            self.assertEqual(
                [note["title"] for note in data["notes"]],
                ["最新的一条", "更早但赞更多"],
            )
            self.assertNotIn("sort", data)
            self.assertEqual(data["selected"], "点赞")
            self.assertTrue(data["completed"])

    def test_a_subject_search_stays_at_the_top(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            page = _Page(mode="sidebar")
            run_page_search(page, "补光", "likes", lambda _seconds: None, lambda *_args, **_kwargs: None, directory)
            self.assertFalse(any("scrollTo(0, 900)" in expr for expr in _expressions(page)))

    def test_an_empty_collection_stays_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            remember_account({"profile_url": PROFILE}, directory)
            page = _Page(notes=[])
            data = run_page_search(page, "我的喜欢", None, lambda _seconds: None, lambda *_args, **_kwargs: None, directory)
            self.assertTrue(data["completed"])
            self.assertEqual(data["notes"], [])
            self.assertFalse(data["structureChanged"])
            self.assertEqual(data["library"], "likes")
            self.assertEqual(data["selected"], "点赞")

    def test_signed_out_library_read_is_the_sign_in_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = _Page(cookies=[])
            data = run_page_search(page, "我的收藏", None, lambda _seconds: None, lambda *_args, **_kwargs: None, Path(tmp))
            self.assertTrue(data["loginWall"])
            self.assertEqual(data["notes"], [])
            self.assertEqual(_navigations(page), ["https://www.xiaohongshu.com/"])

    def test_only_signed_in_site_rediscovers_self_without_stale_token(self):
        for active, stale in (("rednote.com", "xiaohongshu.com"), ("xiaohongshu.com", "rednote.com")):
            with tempfile.TemporaryDirectory() as tmp:
                old = OLD.replace("xiaohongshu.com", stale)
                fresh = PROFILE.replace("xiaohongshu.com", active)
                remember_account({"profile_url": old}, Path(tmp))
                page = _Page(profile=fresh, cookies=[{"name": "web_session", "value": "abc", "domain": "." + active}])
                page.url = old
                run_page_search(page, "我的收藏", None, lambda _: None, lambda *a, **kw: None, Path(tmp))
                self.assertEqual(_navigations(page), ["https://www." + active + "/explore", fresh])
                self.assertEqual(load_account(Path(tmp))["profile_url"], fresh)

    def test_both_sessions_keep_saved_site(self):
        with tempfile.TemporaryDirectory() as tmp:
            remember_account({"profile_url": PROFILE}, Path(tmp))
            page = _Page()
            page.cookies.append({"name": "web_session", "value": "abc", "domain": ".rednote.com"})
            run_page_search(page, "我的喜欢", None, lambda _: None, lambda *a, **kw: None, Path(tmp))
            self.assertEqual(_navigations(page), [PROFILE])

    def test_an_international_sign_in_keeps_its_own_host(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            profile = "https://www.rednote.com/user/profile/" + USER + "?xsec_token=abc&xsec_source=pc_user"
            page = _Page(
                cookies=[{"name": "web_session", "value": "abc", "domain": ".rednote.com"}],
                profile=profile,
            )
            run_page_search(page, "我的收藏", None, lambda _seconds: None, lambda *_args, **_kwargs: None, directory)
            self.assertEqual(_navigations(page)[0], "https://www.rednote.com/explore")
            self.assertTrue(_navigations(page)[1].startswith("https://www.rednote.com/user/profile/" + USER))
            self.assertTrue(load_account(directory)["profile_url"].startswith("https://www.rednote.com/"))


class ContractTests(unittest.TestCase):
    def test_the_skill_sends_own_collects_to_library(self):
        text = (ROOT / "skills" / "grokbot-rednote-search" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("/library?tab=collects", text)
        self.assertIn("/library?tab=likes", text)
        self.assertIn("account_unknown", text)
        self.assertIn("needs_tab", text)
        self.assertIn("`hint`", text)
        self.assertIn("Do not invent a user id", text)
        self.assertIn("Do not write a profile URL", text)
        self.assertIn("Never write `xiaohongshu.com`", text)
        self.assertIn("`selected`", text)
        self.assertIn("does not click a note", text)
        self.assertIn("does not scroll down", text)
        self.assertIn("partial_screen", text)
        self.assertIn("does not rank that list by likes", text)
        self.assertNotIn("The service does not click", text)
        tab = (ROOT / "js" / "open_library_tab.js").read_text(encoding="utf-8")
        self.assertIn("__LIBRARY_TAB__", tab)
        self.assertIn("__LIBRARY_ACT__", tab)
        self.assertIn("收藏", tab)
        self.assertIn("点赞", tab)
        self.assertIn("note-item", tab)
        self.assertIn(".click()", tab)
        self.assertNotIn("dispatchEvent", tab)
        scan = (ROOT / "js" / "read_account.js").read_text(encoding="utf-8")
        self.assertIn("account-scan", scan)
        self.assertIn("note-item", scan)

    def test_a_counted_label_is_the_collects_tab_and_a_note_button_is_not(self):
        harness = r"""
const fs = require("fs");
const vm = require("vm");
const source = fs.readFileSync(process.argv[2], "utf8");
function make(text, opts) {
  const node = {
    innerText: text,
    textContent: text,
    className: opts.className || "",
    role: opts.role || "",
    attrs: opts.attrs || {},
    parentElement: opts.parent || null,
    clicked: false,
    getAttribute(name) {
      if (name === "role") return this.role || null;
      return this.attrs[name] || null;
    },
    closest(sel) {
      let current = this;
      while (current) {
        const cls = current.className || "";
        if (sel.indexOf("note-item") !== -1 && cls.indexOf("note-item") !== -1) return current;
        if (sel.indexOf("tablist") !== -1 && current.role === "tablist") return current;
        if (sel.indexOf('role="tab"') !== -1 && current.role === "tab") return current;
        if (sel.indexOf("tab") !== -1 && /tab/i.test(cls)) return current;
        current = current.parentElement;
      }
      return null;
    },
    click() { this.clicked = true; },
  };
  return node;
}
function run(act, marks) {
  const bar = make("", { className: "tabs", role: "tablist" });
  const notes = make("笔记", { className: marks.notes, parent: bar });
  const saves = make(marks.savesText, { className: marks.saves, parent: bar });
  const card = make("", { className: "note-item" });
  const noteSave = make("收藏", { className: "collect", parent: card });
  const document = { querySelectorAll() { return [notes, saves, noteSave, bar]; } };
  const code = source.replace("__LIBRARY_TAB__", "collects").replace("__LIBRARY_ACT__", act);
  const raw = vm.runInNewContext(code, { document });
  const data = JSON.parse(raw);
  data.noteClicked = noteSave.clicked;
  data.tabClicked = saves.clicked;
  return data;
}
const posted = run("read", { notes: "tab-item active", saves: "tab-item", savesText: "收藏 12" });
const pressed = run("click", { notes: "tab-item active", saves: "tab-item", savesText: "收藏 12" });
const open = run("read", { notes: "tab-item", saves: "tab-item active", savesText: "收藏12" });
const english = run("read", { notes: "tab-item", saves: "tab-item active", savesText: "Saves 3" });
process.stdout.write(JSON.stringify({ posted, pressed, open, english }));
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tabs.js"
            path.write_text(harness, encoding="utf-8")
            completed = subprocess.run(
                ["node", str(path), str(ROOT / "js" / "open_library_tab.js")],
                check=True,
                capture_output=True,
                text=True,
            )
        report = json.loads(completed.stdout)
        self.assertEqual(report["posted"]["selected"], "笔记")
        self.assertFalse(report["posted"]["applied"])
        self.assertFalse(report["posted"]["tabClicked"])
        self.assertEqual(report["pressed"]["clicked"], "收藏")
        self.assertTrue(report["pressed"]["tabClicked"])
        self.assertFalse(report["pressed"]["noteClicked"])
        self.assertFalse(report["pressed"]["applied"])
        self.assertEqual(report["open"]["selected"], "收藏")
        self.assertTrue(report["open"]["applied"])
        self.assertFalse(report["open"]["tabClicked"])
        self.assertEqual(report["english"]["selected"], "Saves")
        self.assertTrue(report["english"]["applied"])

    def test_a_profile_card_href_is_a_note_and_the_person_link_is_not(self):
        harness = r"""
const fs = require("fs");
const vm = require("vm");
const source = fs.readFileSync(process.argv[2], "utf8");
const user = "ab12cd34ef5678901234abcd";
const note = "abc123def4567890abcd";
const noteHref = "https://www.rednote.com/user/profile/" + user + "/" + note + "?xsec_token=tok&xsec_source=pc_user";
const personHref = "https://www.rednote.com/user/profile/" + user + "?xsec_token=tok&xsec_source=pc_user";
function make(tag, opts) {
  const node = {
    tag: tag,
    className: opts.className || "",
    href: opts.href || "",
    innerText: opts.text || "",
    textContent: opts.text || "",
    parentElement: opts.parent || null,
    children: [],
    getAttribute(name) {
      if (name === "href") return this.href || null;
      if (name === "title") return opts.title || null;
      return null;
    },
    closest(sel) {
      let current = this;
      while (current) {
        const cls = current.className || "";
        if (sel.indexOf("note-item") !== -1 && cls.indexOf("note-item") !== -1) return current;
        if (sel === "section" && current.tag === "section") return current;
        current = current.parentElement;
      }
      return null;
    },
    querySelector() { return null; },
  };
  if (node.parentElement) node.parentElement.children.push(node);
  return node;
}
const card = make("section", { className: "note-item", text: "收藏里的一篇\n某人" });
const cover = make("a", { className: "cover", href: noteHref, text: "收藏里的一篇", parent: card });
const author = make("a", { className: "author", href: personHref, text: "某人", parent: card });
const anchors = [cover, author];
const document = {
  title: "profile",
  body: { innerText: "收藏里的一篇" },
  querySelectorAll(sel) {
    if (sel === "a[href]") return anchors;
    if (sel.indexOf("note-item") !== -1 || sel.indexOf("a.cover") !== -1) return [card, cover];
    return [];
  },
  querySelector(sel) {
    const found = this.querySelectorAll(sel);
    return found.length ? found[0] : null;
  },
};
const location = { href: "https://www.rednote.com/user/profile/" + user };
const raw = vm.runInNewContext(source, { document, location, URL });
process.stdout.write(raw);
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "extract.js"
            path.write_text(harness, encoding="utf-8")
            completed = subprocess.run(
                ["node", str(path), str(ROOT / "js" / "extract_search.js")],
                check=True,
                capture_output=True,
                text=True,
            )
        report = json.loads(completed.stdout)
        self.assertTrue(report["ok"])
        self.assertFalse(report["loginWall"])
        self.assertEqual(len(report["notes"]), 1)
        self.assertEqual(report["notes"][0]["id"], "abc123def4567890abcd")
        self.assertIn("/user/profile/", report["notes"][0]["url"])
        self.assertIn("xsec_token=tok", report["notes"][0]["url"])
        self.assertGreaterEqual(report["noteAnchorCount"], 1)
        self.assertGreater(report["cardCount"], 0)

    def test_an_international_note_link_keeps_a_title_from_the_image(self):
        harness = r"""
const fs = require("fs");
const vm = require("vm");
const source = fs.readFileSync(process.argv[2], "utf8");
const note = "abc123def4567890abcd";
const noteHref = "https://www.rednote.com/note/" + note + "?xsec_token=tok&xsec_source=pc_feed";
function make(tag, opts) {
  const node = {
    tag: tag,
    className: opts.className || "",
    href: opts.href || "",
    innerText: opts.text || "",
    textContent: opts.text || "",
    parentElement: opts.parent || null,
    children: [],
    getAttribute(name) {
      if (name === "href") return this.href || null;
      if (name === "title") return opts.title || null;
      if (name === "alt") return opts.alt || null;
      if (name === "aria-label") return opts.aria || null;
      return null;
    },
    closest(sel) {
      let current = this;
      while (current) {
        const cls = current.className || "";
        if (sel.indexOf("note-item") !== -1 && cls.indexOf("note-item") !== -1) return current;
        if (sel === "section" && current.tag === "section") return current;
        current = current.parentElement;
      }
      return null;
    },
    querySelector(sel) {
      const found = this.querySelectorAll(sel);
      return found.length ? found[0] : null;
    },
    querySelectorAll(sel) {
      const out = [];
      const walk = (current) => {
        for (const child of current.children) {
          const cls = child.className || "";
          const tag = child.tag || "";
          const wantsImg = sel === "img" && tag === "img";
          const wantsTitle = sel.indexOf("title") !== -1 && cls.indexOf("title") !== -1;
          const wantsName = sel.indexOf("name") !== -1 && cls.indexOf("name") !== -1;
          const wantsCount = sel.indexOf("count") !== -1 && cls.indexOf("count") !== -1;
          if (wantsImg || wantsTitle || wantsName || wantsCount) out.push(child);
          walk(child);
        }
      };
      walk(this);
      return out;
    },
  };
  if (node.parentElement) node.parentElement.children.push(node);
  return node;
}
const card = make("section", { className: "note-item" });
const cover = make("a", { className: "cover", href: noteHref, parent: card });
const img = make("img", { alt: "国际站这条", parent: cover });
const anchors = [cover];
const document = {
  title: "profile",
  body: { innerText: "" },
  querySelectorAll(sel) {
    if (sel === "a[href]") return anchors;
    if (sel.indexOf("note-item") !== -1) return [card];
    if (sel.indexOf("a.cover") !== -1) return [cover];
    return [];
  },
  querySelector(sel) {
    const found = this.querySelectorAll(sel);
    return found.length ? found[0] : null;
  },
};
const location = { href: "https://www.rednote.com/user/profile/ab12cd34ef5678901234abcd" };
const raw = vm.runInNewContext(source, { document, location, URL });
process.stdout.write(raw);
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "extract-note.js"
            path.write_text(harness, encoding="utf-8")
            completed = subprocess.run(
                ["node", str(path), str(ROOT / "js" / "extract_search.js")],
                check=True,
                capture_output=True,
                text=True,
            )
        report = json.loads(completed.stdout)
        self.assertTrue(report["ok"])
        self.assertEqual(len(report["notes"]), 1)
        self.assertEqual(report["notes"][0]["id"], "abc123def4567890abcd")
        self.assertEqual(report["notes"][0]["title"], "国际站这条")
        self.assertIn("/note/", report["notes"][0]["url"])
        self.assertIn("xsec_token=tok", report["notes"][0]["url"])
        self.assertEqual(report["linkedNoteCount"], 1)
        self.assertEqual(report["cardCount"], 1)

    def test_this_profile_is_not_stored_in_the_project(self):
        user_id = "6aeffb57" + "00000000130223fd"
        token_prefix = "AB-LsSkl6b"
        token = token_prefix + "-hyfHpDhRIqB8FasbDqkkN_1y_PEy3NlFYk"
        suffixes = {".py", ".js", ".md", ".swift", ".cs", ".html", ".json", ".txt"}
        for path in ROOT.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in suffixes:
                continue
            if any(part in {".git", "node_modules"} for part in path.parts):
                continue
            if path.resolve() == Path(__file__).resolve():
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            self.assertNotIn(user_id, text, msg=str(path))
            self.assertNotIn("6aeffb57", text, msg=str(path))
            self.assertNotIn(token, text, msg=str(path))
            self.assertNotIn(token_prefix, text, msg=str(path))


if __name__ == "__main__":
    unittest.main()
