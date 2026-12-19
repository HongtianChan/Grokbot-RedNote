#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""The signed-in profile link, learned from the page and stored on this computer.

No account id or token is built in. Both arrive only after someone signs in,
from the link that page shows, and they stay in this computer's state directory.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlparse

from note_urls import official_share_query

_PROFILE_PATH = re.compile(r"^/user/profile/([0-9a-zA-Z]{16,})/?$")
_ACCOUNT_NAME = "account.json"


def _allowed_host(host: str) -> bool:
    name = (host or "").lower().rstrip(".")
    return (
        name == "xiaohongshu.com"
        or name.endswith(".xiaohongshu.com")
        or name == "rednote.com"
        or name.endswith(".rednote.com")
    )


def parse_profile_href(href: str) -> dict:
    """Keep host, user id, and the share token. Drop every other query field.

    The host that issued the token stays. A rednote token is not rewritten
    onto xiaohongshu, and a missing token is not invented.
    """
    text = (href or "").strip()
    if not text:
        return {}
    parsed = urlparse(text)
    if parsed.scheme != "https" or not _allowed_host(parsed.hostname or ""):
        return {}
    match = _PROFILE_PATH.match(parsed.path or "")
    if not match or not parsed.netloc:
        return {}
    user_id = match.group(1)
    base = "https://%s/user/profile/%s" % (parsed.netloc, user_id)
    query = official_share_query(text)
    url = base + (("?" + query) if query else "")
    return {"user_id": user_id, "profile_url": url}


def _prefer_token(primary: dict, fallback: dict) -> dict:
    """Keep a share token when the newer address has none."""
    primary_url = primary.get("profile_url") or ""
    fallback_url = (fallback or {}).get("profile_url") or ""
    same_user = (fallback or {}).get("user_id") == primary.get("user_id")
    if "xsec_token=" not in primary_url and "xsec_token=" in fallback_url and same_user:
        return fallback
    return primary


def merge_account(saved: dict, seen: dict) -> dict:
    """Prefer the link on the current page. A different signed-in id replaces the old one.

    The address bar is used only when it is that same person's profile, because
    a visit there carries a fresher token than the link that was stored earlier.
    """
    saved_record = parse_profile_href(str((saved or {}).get("profile_url") or ""))
    seen = seen if isinstance(seen, dict) else {}
    detected = parse_profile_href(str(seen.get("profileUrl") or ""))
    page = parse_profile_href(str(seen.get("pageUrl") or ""))
    if detected:
        if page and page.get("user_id") == detected.get("user_id"):
            detected = _prefer_token(page, detected)
        return _prefer_token(detected, saved_record)
    if saved_record and page and page.get("user_id") == saved_record.get("user_id"):
        return _prefer_token(page, saved_record)
    return saved_record or {}


def load_account(directory: Path) -> dict:
    path = Path(directory) / _ACCOUNT_NAME
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return parse_profile_href(str(raw.get("profile_url") or ""))


def remember_account(record: dict, directory: Path) -> None:
    parsed = parse_profile_href(str((record or {}).get("profile_url") or ""))
    if not parsed:
        return
    path = Path(directory) / _ACCOUNT_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(parsed, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
