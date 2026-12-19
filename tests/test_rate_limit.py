#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Daily search cap, persistence, and machine binding."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import grokbot_rednote as service
import rate_limit
from platform_host import current_cache_dir, current_state_dir


class FingerprintTests(unittest.TestCase):
    def test_single_hardware_lookup(self):
        rate_limit.machine_fingerprint.cache_clear()
        self.addCleanup(rate_limit.machine_fingerprint.cache_clear)
        with mock.patch.object(rate_limit, "_hardware_identity", return_value="machine") as lookup:
            self.assertEqual(rate_limit.machine_fingerprint(), rate_limit.machine_fingerprint())
            lookup.assert_called_once()


class RateLimitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        root = Path(self.tmpdir.name)
        rate_limit.configure_paths(root / "state", root / "shadow")
        rate_limit.set_cli_dev(False)
        os.environ.pop("GROKBOT_REDNOTE_DEV", None)
        self.machine_patch = mock.patch.object(
            rate_limit, "machine_fingerprint", return_value="machine-test-aaa"
        )
        self.today_patch = mock.patch.object(rate_limit, "today_key", return_value="2026-11-27")
        self.machine_patch.start()
        self.today_patch.start()

    def tearDown(self) -> None:
        self.machine_patch.stop()
        self.today_patch.stop()
        rate_limit.set_cli_dev(False)
        os.environ.pop("GROKBOT_REDNOTE_DEV", None)
        rate_limit.configure_paths(current_state_dir(), current_cache_dir())
        self.tmpdir.cleanup()

    def test_status_only_writes_changed_copies(self):
        with mock.patch.object(rate_limit, "_write_json", wraps=rate_limit._write_json) as write:
            rate_limit.status_payload()
            self.assertEqual(write.call_count, 2)
            for _ in range(5):
                rate_limit.status_payload()
            self.assertEqual(write.call_count, 2)
            rate_limit.SHADOW_FILE.unlink()
            rate_limit.status_payload()
            self.assertEqual(write.call_count, 3)
            rate_limit.consume_search()
            self.assertEqual(write.call_count, 5)
            rate_limit.STATE_FILE.write_text("{}", encoding="utf-8")
            self.assertEqual(rate_limit.status_payload()["searches_used"], 1)
            self.assertEqual(write.call_count, 6)
            self.assertEqual(rate_limit.STATE_FILE.read_bytes(), rate_limit.SHADOW_FILE.read_bytes())

    def test_read_routes_charge_only_real_screens(self):
        for path in ("/search?q=test", "/browse", "/library?tab=likes"):
            for result, charged in (
                ({"loginWall": True}, False),
                ({"needsTab": True}, False),
                ({"accountUnknown": True}, False),
                ({"stop": "account_unknown"}, False),
                ({"structureChanged": True}, False),
                ({"stop": "page_structure"}, False),
                ({"completed": False, "stop": "partial_screen"}, True),
                ({"completed": True, "notes": [], "count": 0}, True),
            ):
                with self.subTest(path=path, result=result):
                    handler = mock.Mock(path=path)
                    before = rate_limit.load_state()["searches"]
                    with mock.patch.object(service, "_run_search", return_value=result):
                        service.LocalHandler.do_GET(handler)
                    handler._send.assert_called_once_with(200, result)
                    self.assertEqual(rate_limit.load_state()["searches"], before + int(charged))

    def test_failed_search_releases_only_its_reservation(self):
        rate_limit.consume_search()
        for error in (service.ChromeError, ValueError, RuntimeError):
            with self.subTest(error=error), mock.patch.object(service, "_run_search", side_effect=error("failed")):
                with self.assertRaises(error):
                    service._metered_search("test")
                self.assertEqual(rate_limit.load_state()["searches"], 1)

    def test_free_cap_is_10_and_eleventh_is_denied(self) -> None:
        for i in range(10):
            info = rate_limit.consume_search()
            self.assertTrue(info["accepted"])
            self.assertEqual(info["searches_used"], i + 1)
            self.assertEqual(info["search_cap"], 10)
            self.assertEqual(info["tier"], "free")
        with self.assertRaises(rate_limit.RateLimitError) as caught:
            rate_limit.consume_search()
        self.assertTrue(caught.exception.payload["limit_reached"])
        self.assertEqual(caught.exception.payload["searches_used"], 10)
        self.assertEqual(rate_limit.remaining()["searches_left"], 0)

    def test_count_survives_reload(self) -> None:
        rate_limit.consume_search()
        rate_limit.consume_search()
        # New load from disk, as if the process restarted.
        self.assertEqual(rate_limit.load_state()["searches"], 2)
        self.assertEqual(rate_limit.remaining()["searches_used"], 2)

    def test_midnight_reset(self) -> None:
        for _ in range(10):
            rate_limit.consume_search()
        self.today_patch.stop()
        self.today_patch = mock.patch.object(rate_limit, "today_key", return_value="2026-11-28")
        self.today_patch.start()
        info = rate_limit.remaining()
        self.assertEqual(info["searches_used"], 0)
        self.assertEqual(info["date"], "2026-11-28")
        self.assertFalse(info["limit_reached"])
        rate_limit.consume_search()
        self.assertEqual(rate_limit.remaining()["searches_used"], 1)

    def test_shadow_survives_primary_delete(self) -> None:
        for _ in range(4):
            rate_limit.consume_search()
        self.assertTrue(rate_limit.STATE_FILE.is_file())
        rate_limit.STATE_FILE.unlink()
        self.assertEqual(rate_limit.remaining()["searches_used"], 4)
        self.assertTrue(rate_limit.STATE_FILE.is_file())

    def test_state_file_is_plain_json(self) -> None:
        rate_limit.consume_search()
        raw = rate_limit.STATE_FILE.read_bytes()
        self.assertFalse(raw.startswith(b"GRNE1"))
        self.assertIn(b'"searches"', raw)

    def test_tampered_primary_fails_closed_without_shadow(self) -> None:
        rate_limit.consume_search()
        rate_limit.SHADOW_FILE.unlink()
        data = json.loads(rate_limit.STATE_FILE.read_text(encoding="utf-8"))
        data["searches"] = 0
        rate_limit.STATE_FILE.write_text(json.dumps(data), encoding="utf-8")
        info = rate_limit.remaining()
        self.assertEqual(info["searches_used"], 10)
        self.assertTrue(info["limit_reached"])

    def test_other_machine_file_is_ignored(self) -> None:
        rate_limit.consume_search()
        alien = {
            "date": "2026-11-27",
            "searches": 9,
            "machine": "other-machine",
            "sig": rate_limit._sign("other-machine", "2026-11-27", 9),
        }
        rate_limit.STATE_FILE.write_text(json.dumps(alien), encoding="utf-8")
        rate_limit.SHADOW_FILE.write_text(json.dumps(alien), encoding="utf-8")
        self.assertEqual(rate_limit.remaining()["searches_used"], 0)

    def test_default_without_flags_is_ten(self) -> None:
        self.assertEqual(rate_limit.current_tier(), "free")
        self.assertEqual(rate_limit.search_cap(), 10)
        # A git checkout of the public repo must still be capped; .git is not dev mode.
        self.assertTrue((Path(__file__).resolve().parents[1] / ".git").is_dir())
        self.assertFalse(rate_limit.dev_mode_enabled())

    def test_dev_env_is_unlimited(self) -> None:
        os.environ["GROKBOT_REDNOTE_DEV"] = "1"
        self.assertEqual(rate_limit.current_tier(), "dev")
        self.assertIsNone(rate_limit.search_cap())
        for _ in range(15):
            info = rate_limit.consume_search()
            self.assertTrue(info["accepted"])
            self.assertTrue(info["unlimited"])
            self.assertIsNone(info["search_cap"])
            self.assertIsNone(info["searches_left"])
            self.assertFalse(info["limit_reached"])
        remaining = rate_limit.remaining()
        self.assertEqual(remaining["searches_used"], 15)
        self.assertTrue(remaining["unlimited"])
        self.assertFalse(remaining["limit_reached"])

    def test_release_gives_back_an_unfinished_search(self) -> None:
        rate_limit.consume_search()
        rate_limit.release_search()
        self.assertEqual(rate_limit.remaining()["searches_used"], 0)
        rate_limit.release_search()
        self.assertEqual(rate_limit.remaining()["searches_used"], 0)

    def test_dev_flag_is_unlimited(self) -> None:
        rate_limit.set_cli_dev(True)
        self.assertTrue(rate_limit.dev_mode_enabled())
        self.assertIsNone(rate_limit.search_cap())
        rate_limit.consume_search()
        self.assertTrue(rate_limit.remaining()["unlimited"])


if __name__ == "__main__":
    unittest.main()
