#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Platform paths and machine id. Mac layout stays on darwin."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from platform_host import (  # noqa: E402
    cache_dir,
    companion_open_args,
    grok_bot_pid,
    host_has_quit,
    is_grok_bot_app,
    parse_ioreg_uuid,
    service_log_path,
    state_dir,
)


class PlatformPathTests(unittest.TestCase):
    def test_darwin_dirs_stay_in_library(self):
        home = Path("/Users/ada")
        self.assertEqual(
            state_dir("darwin", home, {}),
            home / "Library" / "Application Support" / "Grokbot-RedNote",
        )
        self.assertEqual(
            cache_dir("darwin", home, {}),
            home / "Library" / "Caches" / "Grokbot-RedNote",
        )
        self.assertEqual(
            service_log_path("darwin", home, {}),
            Path("/tmp/grokbot-rednote-service.log"),
        )

    def test_windows_dirs_stay_in_local_app_data(self):
        home = Path("C:/Users/ada")
        env = {
            "LOCALAPPDATA": "C:\\Users\\ada\\AppData\\Local",
            "TEMP": "C:\\Users\\ada\\AppData\\Local\\Temp",
        }
        self.assertEqual(
            state_dir("win32", home, env),
            Path("C:/Users/ada/AppData/Local/Grokbot-RedNote"),
        )
        self.assertEqual(
            cache_dir("win32", home, env),
            Path("C:/Users/ada/AppData/Local/Grokbot-RedNote/Cache"),
        )
        self.assertEqual(
            service_log_path("win32", home, env),
            Path("C:/Users/ada/AppData/Local/Temp/grokbot-rednote-service.log"),
        )

    def test_running_mac_still_uses_application_support(self):
        import chrome_session
        import rate_limit

        library = Path.home() / "Library" / "Application Support" / "Grokbot-RedNote"
        caches = Path.home() / "Library" / "Caches" / "Grokbot-RedNote"
        self.assertEqual(chrome_session.STATE_DIR, library)
        self.assertEqual(chrome_session.PAGE_STATE, library / "browser_page.json")
        self.assertEqual(rate_limit.STATE_DIR, library)
        self.assertEqual(rate_limit.SHADOW_DIR, caches)


class CompanionTests(unittest.TestCase):
    def test_mac_opens_the_app_bundle(self):
        self.assertEqual(companion_open_args("darwin"), ["open", "./Grokbot-RedNote.app"])

    def test_windows_opens_the_desktop_pet(self):
        self.assertEqual(
            companion_open_args("win32"),
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-WindowStyle",
                "Hidden",
                "-File",
                "./windows/start-pet.ps1",
            ],
        )


class GrokBotProcessTests(unittest.TestCase):
    def test_matches_the_app_and_ignores_helpers_and_anywhere(self):
        app = "/Applications/Grok Bot.app/Contents/MacOS/Grok Bot"
        helper = (
            "/Applications/Grok Bot.app/Contents/Frameworks/"
            "Grok Bot Helper.app/Contents/MacOS/Grok Bot Helper"
        )
        anywhere = "/Applications/Grok Bot Anywhere.app/Contents/MacOS/Grok Bot Anywhere"
        self.assertTrue(is_grok_bot_app(app))
        self.assertFalse(is_grok_bot_app(helper))
        self.assertFalse(is_grok_bot_app(anywhere))
        self.assertFalse(is_grok_bot_app(app + " --type=renderer"))
        self.assertTrue(is_grok_bot_app("C:/Program Files/Grok Bot/Grok Bot.exe"))
        self.assertTrue(is_grok_bot_app("\"C:/Program Files/Grok Bot/Grok Bot.exe\""))
        self.assertFalse(is_grok_bot_app("C:/Program Files/Grok Bot Anywhere/Grok Bot Anywhere.exe"))

    def test_quit_follows_the_pid_captured_at_startup(self):
        app = "96991 /Applications/Grok Bot.app/Contents/MacOS/Grok Bot"
        helper = (
            "22087 /Applications/Grok Bot.app/Contents/Frameworks/"
            "Grok Bot Helper.app/Contents/MacOS/Grok Bot Helper"
        )
        self.assertEqual(grok_bot_pid([helper, app]), 96991)
        self.assertFalse(host_has_quit(96991, [helper, app]))
        self.assertTrue(host_has_quit(96991, [helper]))
        self.assertFalse(host_has_quit(0, [helper]))
        self.assertFalse(host_has_quit(96991, None))


class IoregParseTests(unittest.TestCase):
    def test_reads_platform_uuid(self):
        sample = '\n'.join([
            "+-o Root  <class IOPlatformExpertDevice>",
            "    {",
            '      "IOPlatformUUID" = "AABBCCDD-EEFF-0011-2233-445566778899"',
            "    }",
        ])
        self.assertEqual(
            parse_ioreg_uuid(sample),
            "AABBCCDD-EEFF-0011-2233-445566778899",
        )

    def test_missing_uuid_is_empty(self):
        self.assertEqual(parse_ioreg_uuid("no device here"), "")
