#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Default-browser mapping. Does not launch a browser."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from chrome_session import ChromeError, classify_browser_path  # noqa: E402


class ClassifyBrowserPathTests(unittest.TestCase):
    def test_chrome_edge_and_safari(self):
        cases = (
            ("/Applications/Google Chrome.app", "chromium", "Google Chrome"),
            ("/Applications/Microsoft Edge.app", "chromium", "Microsoft Edge"),
            ("/Applications/Safari.app", "safari", "Safari"),
        )
        for path, kind, name in cases:
            self.assertEqual(classify_browser_path(path), (kind, name))

    def test_other_default_browser_is_refused(self):
        with self.assertRaises(ChromeError) as caught:
            classify_browser_path("/Applications/Firefox.app")
        self.assertIn("Firefox", str(caught.exception))
        self.assertIn("Safari", str(caught.exception))
