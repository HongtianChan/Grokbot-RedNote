#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Search URL, sort, and like-count helpers shared by both browser drivers."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
JS_SEARCH = ROOT / "js" / "extract_search.js"
JS_APPLY_SEARCH_SORT = ROOT / "js" / "apply_search_sort.js"
JS_READ_ACCOUNT = ROOT / "js" / "read_account.js"
JS_OPEN_LIBRARY_TAB = ROOT / "js" / "open_library_tab.js"

# Default origin is domestic. choose_origin may switch to rednote.com after sign-in.
DOMESTIC_ORIGIN = "https://www.xiaohongshu.com"
INTERNATIONAL_ORIGIN = "https://www.rednote.com"
SEARCH_URL = (
    DOMESTIC_ORIGIN + "/search_result?keyword={keyword}"
    "&source=web_search_result_notes"
)
BROWSE_URL = DOMESTIC_ORIGIN + "/explore"
# Whole-request phrases that mean "what is hot", not a subject to type into search.
_BROWSE_TOPICS = {
    "今日热点",
    "今天热点",
    "今日热搜",
    "今天热搜",
    "热点",
    "热搜",
    "有什么热点",
    "什么火",
    "现在什么火",
    "推荐",
    "随便看看",
    "今日",
    "今天",
    "trending",
    "hot",
    "what's hot",
    "whats hot",
}
_BROWSE_FILLERS = (
    "请",
    "帮我",
    "帮忙",
    "给我",
    "想看",
    "想了解",
    "查一下",
    "搜一下",
    "搜索一下",
    "搜索",
    "找一下",
    "看一下",
    "看看",
    "一下",
    "现在",
    "最近",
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


def _compact_request(keyword: str) -> str:
    text = "".join((keyword or "").split())
    return text.strip("，。！？、,.!? ")


def _without_fillers(text: str) -> str:
    stripped = text.casefold()
    for filler in sorted(_BROWSE_FILLERS, key=len, reverse=True):
        stripped = stripped.replace(filler.casefold(), "")
    return " ".join(stripped.split()).strip("，。！？、,.!? ")


_LIBRARY_PREFIXES = (
    "请帮我看看",
    "帮我看看",
    "请帮我",
    "可以帮我",
    "能不能",
    "帮我",
    "帮忙",
    "给我",
    "我想看一下",
    "我想看看",
    "我想看",
    "想看一下",
    "想看看",
    "想看",
    "我想",
    "看一下",
    "看看",
    "查一下",
    "找一下",
    "搜索一下",
    "搜一下",
    "打开一下",
    "show me",
    "please",
    "能否",
    "可以",
    "麻烦",
    "打开",
    "能",
    "看",
    "找",
    "请",
)
_COLLECT_PHRASES = (
    "我的收藏",
    "自己的收藏",
    "我收藏的",
    "我的收藏夹",
    "my collections",
    "my collection",
    "my saves",
    "my saved",
)
_LIKE_PHRASES = (
    "我的点赞",
    "我的喜欢",
    "自己的喜欢",
    "自己的点赞",
    "我赞过的",
    "我点过赞",
    "我点的赞",
    "my likes",
    "my liked",
)
_LIBRARY_SHORT = {
    "收藏": "collects",
    "收藏夹": "collects",
    "点赞": "likes",
    "喜欢": "likes",
    "赞过": "likes",
    "likes": "likes",
    "saves": "collects",
    "saved": "collects",
}
_LIBRARY_SUFFIXES = ("的笔记", "笔记", "列表", " notes", " note")


def _library_text(keyword: str) -> str:
    text = " ".join((keyword or "").split()).strip("，。！？、,.!? ").casefold()
    prefixes = sorted(set(_LIBRARY_PREFIXES), key=len, reverse=True)
    changed = True
    while changed and text:
        changed = False
        for prefix in prefixes:
            token = prefix.casefold()
            if text.startswith(token) and len(text) > len(token):
                text = text[len(token):].strip("，。！？、,.!? ")
                changed = True
                break
    return text


def _exact_library_kind(text: str) -> str:
    spaced = " ".join(text.split())
    compact = "".join(text.split())
    for phrase in _COLLECT_PHRASES:
        if spaced == phrase or compact == "".join(phrase.split()):
            return "collects"
    for phrase in _LIKE_PHRASES:
        if spaced == phrase or compact == "".join(phrase.split()):
            return "likes"
    return ""


def _joined_library_kind(text: str) -> str:
    parts = [part.strip() for part in re.split(r"和|与|以及|还有| and ", text) if part.strip()]
    if len(parts) < 2:
        return ""
    first = _exact_library_kind(parts[0])
    if not first:
        return ""
    for part in parts[1:]:
        extra = _exact_library_kind(part) or _LIBRARY_SHORT.get("".join(part.split()), "")
        if not extra:
            return ""
    return first


def _kind_from_text(text: str) -> str:
    if not text:
        return ""
    return _exact_library_kind(text) or _joined_library_kind(text)


def library_kind(keyword: str) -> str:
    """Own collects or likes. A bare 收藏, or a subject that mentions 收藏, stays a search."""
    text = _library_text(keyword)
    kind = _kind_from_text(text)
    if kind:
        return kind
    for suffix in _LIBRARY_SUFFIXES:
        if text.endswith(suffix) and len(text) > len(suffix):
            kind = _kind_from_text(text[: -len(suffix)].strip())
            if kind:
                return kind
    return ""


def normalize_library_tab(value: Optional[str]) -> str:
    raw = (value or "").strip()
    lowered = raw.casefold()
    if raw in ("收藏", "收藏夹") or lowered in ("collects", "collect", "saves", "saved"):
        return "collects"
    if raw in ("点赞", "喜欢", "赞过") or lowered in ("likes", "like", "liked"):
        return "likes"
    return ""


def library_keyword(kind: str) -> str:
    if kind == "collects":
        return "我的收藏"
    if kind == "likes":
        return "我的点赞"
    return ""


def is_browse_request(keyword: str) -> bool:
    """True when the request has no subject, so the discover feed is the retrieval."""
    raw = (keyword or "").strip()
    if not raw:
        return True
    forms = (" ".join(raw.split()), _compact_request(raw))
    for text in forms:
        lowered = text.casefold()
        if lowered in _BROWSE_TOPICS:
            return True
        stripped = _without_fillers(lowered)
        if (not stripped) or stripped in _BROWSE_TOPICS:
            return True
    return False


def plan_retrieval(keyword: str, sort: Optional[str] = None, origin: Optional[str] = None) -> dict:
    """Choose a page. Browse never puts the user's words into the search box."""
    text = (keyword or "").strip()
    kind = library_kind(text)
    if kind:
        return {
            "mode": "library",
            "tab": kind,
            "url": "",
            "keyword": text,
            "sort": None,
        }
    sort_key = normalize_search_sort(sort)
    if is_browse_request(text):
        return {
            "mode": "browse",
            "url": browse_url(origin),
            "keyword": text,
            "sort": "likes",
        }
    return {
        "mode": "search",
        "url": build_search_url(text, sort, origin),
        "keyword": text,
        "sort": sort_key,
    }


def browse_url(origin: Optional[str] = None) -> str:
    return _origin(origin) + "/explore"


def build_search_url(keyword: str, sort: Optional[str] = None, origin: Optional[str] = None) -> str:
    url = (
        _origin(origin)
        + "/search_result?keyword="
        + quote(keyword, safe="")
        + "&source=web_search_result_notes"
    )
    if normalize_search_sort(sort) == "likes":
        return url + "&sort=" + SEARCH_SORT_LIKES_PARAM
    return url


def _origin(origin: Optional[str]) -> str:
    return (origin or DOMESTIC_ORIGIN).rstrip("/")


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
    text = text.rstrip("+")
    if not text:
        return None
    mult = 1
    suffix = text[-1]
    if suffix in ("万", "萬", "w", "W"):
        mult = 10000
        text = text[:-1]
    elif suffix in ("k", "K"):
        mult = 1000
        text = text[:-1]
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
