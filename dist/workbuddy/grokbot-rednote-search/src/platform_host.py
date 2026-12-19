#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OS-specific paths and machine identity.

darwin keeps the existing Library layout and IOPlatformUUID.
win32 uses LocalAppData and the Windows MachineGuid.
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
from pathlib import Path
from typing import Optional

try:
    import winreg
except ImportError:
    winreg = None  # type: ignore[assignment]


def _host_path(value: str) -> Path:
    # Windows env vars use backslashes. Normalize so path joins stay stable.
    return Path(str(value).replace("\\", "/"))


def state_dir(platform: str, home: Path, environ: dict) -> Path:
    home = Path(home)
    if platform == "win32":
        local = environ.get("LOCALAPPDATA") or str(home / "AppData" / "Local")
        return _host_path(local) / "Grokbot-RedNote"
    return home / "Library" / "Application Support" / "Grokbot-RedNote"


def cache_dir(platform: str, home: Path, environ: dict) -> Path:
    home = Path(home)
    if platform == "win32":
        return state_dir(platform, home, environ) / "Cache"
    return home / "Library" / "Caches" / "Grokbot-RedNote"


def service_log_path(platform: str, home: Path, environ: dict) -> Path:
    home = Path(home)
    if platform == "win32":
        temp = environ.get("TEMP") or environ.get("TMP") or str(home / "AppData" / "Local" / "Temp")
        return _host_path(temp) / "grokbot-rednote-service.log"
    return Path("/tmp/grokbot-rednote-service.log")


def current_state_dir() -> Path:
    return state_dir(sys.platform, Path.home(), os.environ)


def current_cache_dir() -> Path:
    return cache_dir(sys.platform, Path.home(), os.environ)


def companion_open_args(platform: str) -> Optional[list]:
    """macOS opens the app bundle. Windows opens the borderless desktop pet."""
    if platform == "win32":
        return [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-WindowStyle",
            "Hidden",
            "-File",
            "./windows/start-pet.ps1",
        ]
    return ["open", "./Grokbot-RedNote.app"]


def focus_companion(root: Path) -> None:
    """Bring the companion forward. The pet script is a no-op when it is already open."""
    args = companion_open_args(sys.platform)
    if not args:
        return
    kwargs = {
        "cwd": str(root),
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "start_new_session": True,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        subprocess.Popen(args, **kwargs)
    except OSError:
        pass


def parse_ioreg_uuid(text: str) -> str:
    for line in (text or "").splitlines():
        if "IOPlatformUUID" in line and "=" in line:
            return line.split("=", 1)[1].strip().strip('"')
    return ""


def hardware_identity() -> str:
    """Stable id for this machine. Binds the daily search count here. Not sent anywhere."""
    if sys.platform == "darwin":
        try:
            result = subprocess.run(
                ["/usr/sbin/ioreg", "-d2", "-c", "IOPlatformExpertDevice"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if result.returncode == 0:
                found = parse_ioreg_uuid(result.stdout)
                if found:
                    return found
        except (OSError, subprocess.TimeoutExpired):
            pass
    elif sys.platform == "win32" and winreg is not None:
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Cryptography",
            ) as key:
                value, _kind = winreg.QueryValueEx(key, "MachineGuid")
                guid = str(value or "").strip()
                if guid:
                    return guid
        except OSError:
            pass
    return socket.gethostname() or "unknown-host"


def read_https_progid() -> str:
    """ProgId of the Windows https handler, or empty when there is no registry."""
    if winreg is None:
        return ""
    choice = _reg_value(
        winreg.HKEY_CURRENT_USER,
        r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice",
        "ProgId",
    )
    if choice:
        return choice
    return _reg_value(
        winreg.HKEY_CURRENT_USER,
        r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoiceLatest\ProgId",
        "ProgId",
    )


def is_grok_bot_app(command: str) -> bool:
    """The Grok Bot application itself.

    Helper processes are part of the same app but come and go on their own.
    Grok Bot Anywhere is a different application.
    """
    text = (command or "").replace("\\", "/").strip()
    folded = text.casefold()
    if not folded or "grok bot anywhere" in folded or "grok bot helper" in folded or "--type=" in folded:
        return False
    mac = "/grok bot.app/contents/macos/grok bot"
    index = folded.find(mac)
    if index != -1 and _ends_exe(folded, index + len(mac)):
        return True
    win = "/grok bot.exe"
    index = folded.find(win)
    if index != -1 and _ends_exe(folded, index + len(win)):
        return True
    return False


def _ends_exe(text: str, index: int) -> bool:
    if index >= len(text):
        return True
    return text[index] in " \t\"'"


def grok_bot_pid(lines: list) -> int:
    """PID of the running Grok Bot app, or 0 when it is not running."""
    for line in lines or []:
        text = (line or "").strip()
        pid_text, _, command = text.partition(" ")
        if pid_text.isdigit() and is_grok_bot_app(command):
            return int(pid_text)
    return 0


def host_has_quit(host_pid: int, lines: Optional[list]) -> bool:
    """True when the Grok Bot we started under has exited.

    A service started while Grok Bot is not open is not tied to it.
    A failed process listing must not look like a quit.
    """
    if host_pid <= 0 or lines is None:
        return False
    for line in lines:
        text = (line or "").strip()
        pid_text, _, command = text.partition(" ")
        if pid_text == str(host_pid) and is_grok_bot_app(command):
            return False
    return True


def _reg_value(hive: int, subkey: str, name: str) -> str:
    if winreg is None:
        return ""
    try:
        with winreg.OpenKey(hive, subkey) as key:
            value, _kind = winreg.QueryValueEx(key, name)
    except OSError:
        return ""
    return str(value or "").strip()
