#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Canonical note URLs for Grokbot-RedNote.

Chat-facing `url` values are http://127.0.0.1:18765/go?k=... The key is
opaque. The note id and share token stay on this computer, so the chat
cannot rebuild an official link. A click is handled here and opened in
the signed-in browser profile. Any other http link is left unchanged.

Public write-ups of official share links use the same path and require
xsec_token; stripping it leads to a security 404 (404/sec_...) or the
app error 获取信息失败. Tokens are never invented.
"""
from __future__ import annotations

import json
import re
import secrets
import threading
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qsl, quote, urlparse

CANONICAL_PREFIX = "https://www.xiaohongshu.com/explore/"
# Confirmed official share / web note params. xsec_token is the access
# pass; xsec_source is the official channel marker (app_share, pc_feed,
# pc_search, ...). Tracking-only share_* / track_* fields are omitted.
_SHARE_PARAM_NAMES = ("xsec_token", "xsec_source")

# /explore/{id}, /note/{id}, /discovery/item/{id}, /search_result/{id},
# and the profile-card form /user/profile/{user}/{note}. A profile with
# no note segment is the person, not a note.
_NOTE_ID_IN_URL = re.compile(
    r"/(?:explore|note|discovery/item|search_result)/([0-9a-z]{16,})"
    r"|/user/profile/[0-9a-z]{16,}/([0-9a-z]{16,})",
    re.IGNORECASE,
)
_BARE_ID = re.compile(r"^[0-9a-z]{16,}$", re.IGNORECASE)
_HTTP_HOSTS = ("xiaohongshu.com", "rednote.com")


def extract_note_id(href_or_id: str = "", note_id: str = "") -> str:
    """Return a note id from an explicit id, a bare id, or a note href."""
    explicit = (note_id or "").strip()
    if explicit and _BARE_ID.fullmatch(explicit):
        return explicit
    text = (href_or_id or "").strip()
    if not text:
        return ""
    if _BARE_ID.fullmatch(text):
        return text
    parsed = urlparse(text)
    if parsed.path.rstrip("/").endswith("/go"):
        params = dict(parse_qsl(parsed.query, keep_blank_values=True))
        qid = (params.get("id") or "").strip()
        if _BARE_ID.fullmatch(qid):
            return qid
        return extract_note_id(params.get("url") or "")
    match = _NOTE_ID_IN_URL.search(text)
    if not match:
        return ""
    return next(group for group in match.groups() if group)


def official_share_query(*hrefs: str) -> str:
    """Build xsec_token[&xsec_source=...] from scraped hrefs, or "".

    Does not invent tokens. Empty xsec_source values (common on rednote
    search cards) are omitted; a non-empty xsec_token is required before
    any query is returned. Token characters are preserved (including a
    trailing =) rather than percent-encoded.
    """
    collected = {}
    for href in hrefs:
        text = (href or "").strip()
        if not text:
            continue
        for key, value in parse_qsl(urlparse(text).query, keep_blank_values=True):
            if key not in _SHARE_PARAM_NAMES:
                continue
            if key not in collected:
                collected[key] = value
    token = collected.get("xsec_token") or ""
    if not token:
        return ""
    parts = ["xsec_token=" + quote(token, safe="=-_~")]
    source = collected.get("xsec_source") or ""
    if source:
        parts.append("xsec_source=" + quote(source, safe="=-_~"))
    return "&".join(parts)


def _with_share_query(base: str, *hrefs: str) -> str:
    query = official_share_query(*hrefs)
    if not query:
        return base
    return base + "?" + query


def _note_origin(*hrefs: str) -> str:
    """Keep the host that issued the link. A rednote token is not rewritten."""
    for href in hrefs:
        host = (urlparse(href or "").hostname or "").lower()
        if host == "rednote.com" or host.endswith(".rednote.com"):
            return "https://www.rednote.com"
        if host == "xiaohongshu.com" or host.endswith(".xiaohongshu.com"):
            return "https://www.xiaohongshu.com"
    return "https://www.xiaohongshu.com"


def canonical_web_url(href_or_id: str = "", note_id: str = "", source_url: str = "") -> str:
    """https://www.xiaohongshu.com/explore/{id} plus official share params.

    A link copied from rednote.com stays on that host.
    """
    nid = extract_note_id(href_or_id, note_id) or extract_note_id(source_url, note_id)
    if not nid:
        return ""
    origin = _note_origin(href_or_id, source_url)
    return _with_share_query(origin + "/explore/" + nid, source_url, href_or_id)


GO_BASE = "http://127.0.0.1:18765/go"
# Sits next to the notes so the model sees it with the data, not only in the skill.
LINK_RULE = (
    "Copy each note's line into the chat exactly. "
    "line is already the clickable title. "
    "Its address is local, it contains no note id, and clicking it opens the note in the signed-in browser. "
    "Do not omit line. "
    "Do not replace it. "
    "Never write xiaohongshu.com, rednote.com, or xhslink.com."
)

# Recent official share URLs, so an older /go?id= link still opens.
# Tokens are never invented here.
_NOTE_CACHE = {}
_GO_LOCK = threading.Lock()
_GO_KEYS = {}
_GO_STORE: Optional[Path] = None
_GO_LOADED = False
_GO_CAP = 200


def remember_note(note_id: str, web_url: str = "", source_url: str = "") -> None:
    nid = extract_note_id(note_id, note_id)
    official = canonical_web_url(web_url or source_url, nid, source_url=source_url)
    if nid and official:
        _NOTE_CACHE[nid] = official


def cached_web_url(note_id: str) -> str:
    nid = extract_note_id(note_id, note_id)
    return _NOTE_CACHE.get(nid) or ""


def _is_go_url(url: str) -> bool:
    text = (url or "").strip()
    if not text:
        return False
    parsed = urlparse(text)
    host = (parsed.hostname or "").lower()
    return host in ("127.0.0.1", "localhost") and parsed.path.rstrip("/").endswith("/go")


def use_go_store(directory: Optional[Path]) -> None:
    """Remember opaque chat links in this directory. None keeps them in memory only."""
    global _GO_STORE, _GO_LOADED
    with _GO_LOCK:
        _GO_STORE = Path(directory) if directory is not None else None
        _GO_KEYS.clear()
        _GO_LOADED = False


def _load_go_keys() -> None:
    global _GO_LOADED
    if _GO_LOADED:
        return
    _GO_LOADED = True
    if _GO_STORE is None:
        return
    path = Path(_GO_STORE) / "go-notes.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return
    items = raw.get("keys") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        return
    for item in items:
        if not isinstance(item, dict):
            continue
        key = str(item.get("k") or "")
        url = str(item.get("url") or "")
        if key and url.startswith("https://"):
            _GO_KEYS[key] = url


def _save_go_keys() -> None:
    if _GO_STORE is None:
        return
    path = Path(_GO_STORE) / "go-notes.json"
    items = [{"k": key, "url": url} for key, url in _GO_KEYS.items()]
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"keys": items}, ensure_ascii=False) + "\n", encoding="utf-8")
        path.chmod(0o600)
    except OSError:
        pass


def issue_go_key(official: str) -> str:
    """A chat link that carries no note id and no share token."""
    key = secrets.token_urlsafe(12)
    with _GO_LOCK:
        _load_go_keys()
        _GO_KEYS[key] = official
        while len(_GO_KEYS) > _GO_CAP:
            _GO_KEYS.pop(next(iter(_GO_KEYS)))
        _save_go_keys()
    return "%s?k=%s" % (GO_BASE, quote(key, safe=""))


def lookup_go_key(key: str) -> str:
    with _GO_LOCK:
        _load_go_keys()
        return _GO_KEYS.get(key) or ""


def click_url(href_or_id: str = "", note_id: str = "", source_url: str = "") -> str:
    """Local /go link for Grok Bot chat. The official address stays on this computer."""
    nid = extract_note_id(href_or_id, note_id) or extract_note_id(source_url, note_id)
    if not nid:
        return ""
    official = canonical_web_url(href_or_id, nid, source_url=source_url) or cached_web_url(nid)
    if not official:
        return ""
    remember_note(nid, official, source_url or href_or_id)
    return issue_go_key(official)


def resolve_go_location(query: dict) -> str:
    """Turn /go query params into an official https://www.xiaohongshu.com/explore/{id} URL.

    A chat link uses k, which maps to an address stored on this computer.
    Older links may still pass id. Does not invent tokens.
    """
    def first(key: str) -> str:
        values = query.get(key) or []
        if not values:
            return ""
        return str(values[0] or "").strip()

    key = first("k")
    if key:
        stored = lookup_go_key(key)
        if not stored:
            raise ValueError("This note link is no longer available")
        return stored
    raw_url = first("url")
    nid = first("id") or extract_note_id(raw_url)
    token = first("xsec_token")
    source = first("xsec_source")
    synthetic = ""
    if nid or token:
        parts = []
        if token:
            parts.append("xsec_token=" + token)
        if source:
            parts.append("xsec_source=" + source)
        synthetic = "https://www.xiaohongshu.com/explore/%s" % (nid or "missing")
        if parts:
            synthetic += "?" + "&".join(parts)
    official = canonical_web_url(
        raw_url or synthetic,
        nid,
        source_url=cached_web_url(nid) if nid else "",
    )
    if not official or not nid:
        raise ValueError("Missing note id")
    return official


def _is_http_note_url(url: str) -> bool:
    text = (url or "").strip()
    if not text.lower().startswith(("http://", "https://")):
        return False
    if not any(host in text for host in _HTTP_HOSTS):
        return False
    if "/user/profile/" in text and not extract_note_id(text):
        return False
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    return True


def chat_line(title: str, url: str) -> str:
    """One markdown link the chat can copy. Official hosts stay out of it."""
    label = (title or "").replace("[", " ").replace("]", " ").replace("\n", " ").strip() or "笔记"
    target = (url or "").strip()
    if not target.startswith(GO_BASE):
        return label
    return "[%s](%s)" % (label, target)


def publicize_note(note: dict, url_key: str = "url") -> dict:
    """Set chat-facing url to a local /go link. Drop official https URLs."""
    if not isinstance(note, dict):
        return note
    candidates = (
        note.get("source_url"),
        note.get("web_url"),
        note.get(url_key),
    )
    original = ""
    for candidate in candidates:
        text = str(candidate or "").strip()
        if _is_http_note_url(text):
            original = text
            break
    if not original:
        original = str(note.get(url_key) or "").strip()
    nid = (note.get("id") or "").strip() or extract_note_id(original)
    official = canonical_web_url(original, nid)
    note.pop("source_url", None)
    note.pop("web_url", None)
    if official:
        note[url_key] = click_url(original, nid)
        remember_note(nid, official, original)
    elif _is_http_note_url(str(note.get(url_key) or "")):
        note[url_key] = ""
    # The id is enough to rebuild an official link. Keep it off the chat payload.
    note.pop("id", None)
    note["line"] = chat_line(str(note.get("title") or ""), str(note.get(url_key) or ""))
    return note


def publicize_payload(data: dict) -> dict:
    """Rewrite search-note URLs to local /go links and drop official hosts."""
    if not isinstance(data, dict):
        return data
    for key in ("pageUrl", "profileUrl", "profile_url", "pageUserId", "userId"):
        data.pop(key, None)
    for item in data.get("notes") or []:
        publicize_note(item)
    data["link_rule"] = LINK_RULE
    return data
