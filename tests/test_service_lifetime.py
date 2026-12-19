#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""The local service exits when nobody is calling it."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from grokbot_rednote import (  # noqa: E402
    IDLE_EXIT_SECONDS,
    SIGN_IN_EXIT_SECONDS,
    host_quit_should_stop,
    keeps_service_awake,
    service_should_exit,
    windowless_browser_should_quit,
)


class ServiceLifetimeTests(unittest.TestCase):
    def test_a_search_in_progress_keeps_the_service(self):
        self.assertFalse(service_should_exit(100, 0, True, IDLE_EXIT_SECONDS))

    def test_idle_limit_is_five_minutes(self):
        self.assertEqual(IDLE_EXIT_SECONDS, 5 * 60)
        self.assertFalse(service_should_exit(20, 0, False, IDLE_EXIT_SECONDS))

    def test_a_recent_call_keeps_the_service(self):
        self.assertFalse(service_should_exit(10, 0, False, IDLE_EXIT_SECONDS))

    def test_idle_after_the_last_call_stops_the_service(self):
        self.assertTrue(
            service_should_exit(IDLE_EXIT_SECONDS, 0, False, IDLE_EXIT_SECONDS)
        )

    def test_an_open_grok_bot_keeps_chat_links_listening(self):
        self.assertFalse(
            service_should_exit(
                IDLE_EXIT_SECONDS,
                0,
                False,
                IDLE_EXIT_SECONDS,
                host_alive=True,
            )
        )

    def test_an_open_request_keeps_the_service(self):
        self.assertFalse(
            service_should_exit(IDLE_EXIT_SECONDS, 0, False, IDLE_EXIT_SECONDS, 1)
        )

    def test_signing_in_keeps_the_service_past_the_idle_limit(self):
        self.assertFalse(
            service_should_exit(
                600,
                0,
                False,
                IDLE_EXIT_SECONDS,
                signing_in=True,
                sign_in_for=120,
            )
        )

    def test_reading_a_note_keeps_the_service_past_the_idle_limit(self):
        self.assertFalse(
            service_should_exit(
                600,
                0,
                False,
                IDLE_EXIT_SECONDS,
                reading=True,
            )
        )

    def test_a_closed_window_quits_the_browser_process(self):
        self.assertTrue(windowless_browser_should_quit(False, True, False))
        self.assertFalse(windowless_browser_should_quit(True, True, False))
        self.assertFalse(windowless_browser_should_quit(False, False, False))
        self.assertFalse(windowless_browser_should_quit(False, True, True))

    def test_grok_quitting_leaves_an_open_note(self):
        self.assertFalse(host_quit_should_stop(True, True))
        self.assertTrue(host_quit_should_stop(True, False))
        self.assertFalse(host_quit_should_stop(False, True))

    def test_an_abandoned_sign_in_stops_the_service(self):
        self.assertTrue(
            service_should_exit(
                SIGN_IN_EXIT_SECONDS,
                0,
                False,
                IDLE_EXIT_SECONDS,
                signing_in=True,
                sign_in_for=SIGN_IN_EXIT_SECONDS,
            )
        )

    def test_status_polls_do_not_count_as_work(self):
        self.assertFalse(keeps_service_awake("/status"))
        self.assertFalse(keeps_service_awake("/health"))
        self.assertFalse(keeps_service_awake("/records"))
        self.assertFalse(keeps_service_awake("/avatar/scene.js"))
        self.assertTrue(keeps_service_awake("/search?q=补光"))
        self.assertTrue(keeps_service_awake("/browse"))
        self.assertTrue(keeps_service_awake("/library?tab=collects"))
        self.assertTrue(keeps_service_awake("/go?id=abc"))


if __name__ == "__main__":
    unittest.main()
