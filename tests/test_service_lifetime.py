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

from grokbot_rednote import IDLE_EXIT_SECONDS, service_should_exit  # noqa: E402


class ServiceLifetimeTests(unittest.TestCase):
    def test_a_search_in_progress_keeps_the_service(self):
        self.assertFalse(service_should_exit(100, 0, True, IDLE_EXIT_SECONDS))

    def test_a_recent_call_keeps_the_service(self):
        self.assertFalse(service_should_exit(10, 0, False, IDLE_EXIT_SECONDS))

    def test_idle_after_the_last_call_stops_the_service(self):
        self.assertTrue(
            service_should_exit(IDLE_EXIT_SECONDS, 0, False, IDLE_EXIT_SECONDS)
        )

    def test_an_open_request_keeps_the_service(self):
        self.assertFalse(
            service_should_exit(IDLE_EXIT_SECONDS, 0, False, IDLE_EXIT_SECONDS, 1)
        )


if __name__ == "__main__":
    unittest.main()
