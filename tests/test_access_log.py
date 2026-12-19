#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Service log lines keep the route and drop the query string."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from grokbot_rednote import LocalHandler, access_log_line  # noqa: E402


class AccessLogTests(unittest.TestCase):
    def test_search_log_has_no_query(self):
        line = access_log_line("GET", "/search?q=%E8%A1%A5%E5%85%89&sort=likes")
        self.assertEqual(line, "GET /search")
        self.assertNotIn("q=", line)
        self.assertNotIn("sort=", line)

    def test_health_log_is_the_path(self):
        self.assertEqual(access_log_line("get", "/health"), "GET /health")

    def test_replies_speak_http_1_1(self):
        self.assertEqual(LocalHandler.protocol_version, "HTTP/1.1")
