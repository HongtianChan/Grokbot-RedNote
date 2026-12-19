#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Daily search caps, persisted on this machine and reset at local midnight.

A checkout of the public repo allows FREE_SEARCH_CAP searches per local day.
Local development or testing can set GROKBOT_REDNOTE_DEV=1 or pass --dev
for no daily cap. Presence of a .git directory is not treated as dev mode,
because a normal clone of the public repo has one too.

The count lives outside the git checkout so restarting the app or recloning
the repo does not reset it. A signed shadow copy makes a casual edit or
delete of one file harder to abuse. A determined user who deletes every
copy can still reset a local-only limiter; there is no server.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

from platform_host import current_cache_dir, current_state_dir, hardware_identity

FREE_SEARCH_CAP = 10

STATE_DIR = current_state_dir()
STATE_FILE = STATE_DIR / "state.json"
SHADOW_DIR = current_cache_dir()
SHADOW_FILE = SHADOW_DIR / "usage.json"

# Not a server secret: it only flags casual edits of the JSON files.
_APP_SALT = b"grokbot-rednote-usage-v1"
_LOCK = threading.Lock()
_cli_dev: bool = False


class RateLimitError(RuntimeError):
    def __init__(self, message: str, payload: dict[str, Any]):
        super().__init__(message)
        self.payload = payload


def configure_paths(state_dir: Path, shadow_dir: Optional[Path] = None) -> None:
    """Point storage at a temporary directory (for tests)."""
    global STATE_DIR, STATE_FILE, SHADOW_DIR, SHADOW_FILE
    STATE_DIR = Path(state_dir)
    STATE_FILE = STATE_DIR / "state.json"
    SHADOW_DIR = Path(shadow_dir) if shadow_dir is not None else (STATE_DIR / "cache")
    SHADOW_FILE = SHADOW_DIR / "usage.json"


def set_cli_dev(value: bool = False) -> None:
    global _cli_dev
    _cli_dev = bool(value)


def _truthy_env(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def dev_mode_enabled() -> bool:
    """True only when local testing opts in. A .git directory is not enough."""
    return _cli_dev or _truthy_env("GROKBOT_REDNOTE_DEV")


def local_tzinfo():
    try:
        tz = datetime.now().astimezone().tzinfo
        if tz is not None:
            return tz
    except Exception:
        pass
    return ZoneInfo("Asia/Macau")


def tz_name() -> str:
    tz = local_tzinfo()
    label = getattr(tz, "key", None) or getattr(tz, "zone", None)
    if label:
        return str(label)
    name = datetime.now(tz).tzname()
    return name or "local"


def today_key() -> str:
    return datetime.now(local_tzinfo()).date().isoformat()


@lru_cache(maxsize=1)
def machine_fingerprint() -> str:
    raw = _hardware_identity().encode("utf-8")
    return hashlib.sha256(b"grokbot-rednote-machine:" + raw).hexdigest()


def _hardware_identity() -> str:
    return hardware_identity()


def current_tier() -> str:
    if dev_mode_enabled():
        return "dev"
    return "free"


def search_cap(tier: Optional[str] = None) -> Optional[int]:
    chosen = tier or current_tier()
    if chosen == "dev":
        return None
    return FREE_SEARCH_CAP


def _sign(machine: str, date: str, searches: int) -> str:
    msg = ("%s|%s|%d" % (machine, date, int(searches))).encode("utf-8")
    return hmac.new(_APP_SALT, msg, hashlib.sha256).hexdigest()


def _valid_record(data: Any, machine: str, today: str, cap: int) -> Optional[dict[str, Any]]:
    if not isinstance(data, dict):
        return None
    date = str(data.get("date") or "")
    try:
        searches = int(data.get("searches") or 0)
    except (TypeError, ValueError):
        return None
    if searches < 0:
        searches = 0
    if data.get("sig") != _sign(str(data.get("machine") or ""), date, searches):
        # Tampered copy: fail closed for this file if it claims to be today
        # on this machine. Other-machine junk is ignored.
        if str(data.get("machine") or "") == machine and date == today:
            return {
                "date": today,
                "searches": cap,
                "machine": machine,
                "tampered": True,
            }
        return None
    if str(data.get("machine") or "") != machine:
        return None
    if date != today:
        return {"date": today, "searches": 0, "machine": machine}
    return {"date": today, "searches": min(searches, 10_000), "machine": machine}


def _read_json(path: Path) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def load_state() -> dict[str, Any]:
    machine = machine_fingerprint()
    today = today_key()
    cap = search_cap()
    # Tamper fail-closed needs a numeric cap; unlimited uses the free cap.
    record_cap = FREE_SEARCH_CAP if cap is None else cap
    copies = []
    originals = {path: _read_json(path) for path in (STATE_FILE, SHADOW_FILE)}
    for raw in originals.values():
        record = _valid_record(raw, machine, today, record_cap)
        if record is not None:
            copies.append(record)
    if not copies:
        state = {"date": today, "searches": 0, "machine": machine}
    else:
        searches = max(int(item["searches"]) for item in copies)
        state = {"date": today, "searches": searches, "machine": machine}
    payload = _signed_payload(state)
    for path, raw in originals.items():
        if raw != payload or type(raw["searches"]) is not int:
            _write_json(path, payload)
    return state


def _signed_payload(state: dict[str, Any]) -> dict[str, Any]:
    machine = str(state.get("machine") or machine_fingerprint())
    date = str(state.get("date") or today_key())
    searches = int(state.get("searches") or 0)
    return {
        "date": date,
        "searches": searches,
        "machine": machine,
        "sig": _sign(machine, date, searches),
    }


def save_state(state: dict[str, Any]) -> dict[str, Any]:
    payload = _signed_payload(state)
    _write_json(STATE_FILE, payload)
    _write_json(SHADOW_FILE, payload)
    return payload


def remaining() -> dict[str, Any]:
    with _LOCK:
        state = load_state()
        cap = search_cap()
        used = int(state["searches"])
        unlimited = cap is None
        left = None if unlimited else max(0, cap - used)
        return {
            "ok": True,
            "tier": current_tier(),
            "date": state["date"],
            "search_cap": cap,
            "searches_used": used,
            "searches_left": left,
            "limit_reached": False if unlimited else used >= cap,
            "unlimited": unlimited,
            "reset_tz": tz_name(),
            "free_search_cap": FREE_SEARCH_CAP,
        }


def status_payload() -> dict[str, Any]:
    info = remaining()
    reached = bool(info["limit_reached"])
    info["scene"] = "limit" if reached else ""
    info["status_text"] = "今日搜索次数已用完" if reached else ""
    return info


def release_search() -> None:
    """Give back a slot when the call was not a completed retrieval.

    A sign-in wall is not a finished search. The daily count should not
    treat it as one.
    """
    with _LOCK:
        state = load_state()
        used = int(state["searches"])
        if used <= 0:
            return
        state["searches"] = used - 1
        save_state(state)


def consume_search() -> dict[str, Any]:
    """Use one search slot, or raise RateLimitError if the daily cap is already hit."""
    with _LOCK:
        state = load_state()
        cap = search_cap()
        used = int(state["searches"])
        if cap is not None and used >= cap:
            payload = _denied_payload(state, cap)
            raise RateLimitError(payload["error"], payload)
        state["searches"] = used + 1
        save_state(state)
        cap = search_cap()
        used = int(state["searches"])
        unlimited = cap is None
        return {
            "ok": True,
            "accepted": True,
            "tier": current_tier(),
            "date": state["date"],
            "search_cap": cap,
            "searches_used": used,
            "searches_left": None if unlimited else max(0, cap - used),
            "limit_reached": False if unlimited else used >= cap,
            "unlimited": unlimited,
            "reset_tz": tz_name(),
        }


def _denied_payload(state: dict[str, Any], cap: int) -> dict[str, Any]:
    used = int(state["searches"])
    tier = current_tier()
    message = "今日搜索次数已用完，将在当地时间明天零点后重置。"
    return {
        "ok": False,
        "error": message,
        "limit_reached": True,
        "scene": "limit",
        "status_text": "今日搜索次数已用完",
        "tier": tier,
        "date": state["date"],
        "search_cap": cap,
        "searches_used": used,
        "searches_left": 0,
        "reset_tz": tz_name(),
        "free_search_cap": FREE_SEARCH_CAP,
    }


def check_search() -> dict[str, Any]:
    """Raise RateLimitError if no searches remain, without consuming a slot."""
    with _LOCK:
        state = load_state()
        cap = search_cap()
        if cap is not None and int(state["searches"]) >= cap:
            payload = _denied_payload(state, cap)
            raise RateLimitError(payload["error"], payload)
        return remaining()
