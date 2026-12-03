#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Windows process output and browser command failures."""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import grokbot_rednote as service  # noqa: E402
import windows_browser as browser  # noqa: E402


class ProcessOutputTests(unittest.TestCase):
    def test_process_output_handles_non_utf8_without_reader_crash(self):
        real_run = subprocess.run

        def emit_bytes(_argv, **kwargs):
            return real_run(
                [
                    sys.executable,
                    "-c",
                    "import sys; sys.stdout.buffer.write(b'123 C:/test/\\xc0\\xee.exe\\n')",
                ],
                **kwargs,
            )

        with patch.object(service.subprocess, "run", side_effect=emit_bytes):
            lines = service._process_lines()
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("123 C:/test/"))

    def test_windows_process_command_requests_utf8(self):
        result = subprocess.CompletedProcess([], 0, "123 中文程序\n", "")
        with patch.object(service.sys, "platform", "win32"), patch.object(
            service.subprocess, "run", return_value=result
        ) as run:
            self.assertEqual(service._process_lines(), ["123 中文程序"])
        script = run.call_args.args[0][-1]
        self.assertIn("[Console]::OutputEncoding", script)
        self.assertEqual(run.call_args.kwargs["encoding"], "utf-8")
        self.assertEqual(run.call_args.kwargs["errors"], "replace")

    def test_missing_process_output_is_unknown(self):
        result = subprocess.CompletedProcess([], 0, None, "")
        with patch.object(service.subprocess, "run", return_value=result):
            self.assertIsNone(service._process_lines())


class CdpTimeoutTests(unittest.TestCase):
    def test_timeout_names_command_without_parameters(self):
        ws = Mock()
        ws.recv_text.side_effect = TimeoutError("timed out")
        with self.assertRaises(browser.ChromeError) as caught:
            browser.CdpPage(ws).call(
                "Page.navigate",
                {"url": "https://example.com/private"},
                timeout=2,
            )
        text = str(caught.exception)
        self.assertIn("Page.navigate", text)
        self.assertNotIn("private", text)

    def test_unrelated_events_do_not_restart_command_deadline(self):
        ws = Mock()
        ws.recv_text.return_value = json.dumps({"method": "Page.event"})
        with patch.object(browser.time, "monotonic", side_effect=[0, 1, 3]):
            with self.assertRaisesRegex(browser.ChromeError, "Page.enable timed out"):
                browser.CdpPage(ws).call("Page.enable", timeout=2)
        self.assertEqual(ws.recv_text.call_count, 1)

    def test_response_after_event_is_returned(self):
        ws = Mock()
        ws.recv_text.side_effect = [
            json.dumps({"method": "Page.event"}),
            json.dumps({"id": 1, "result": {"value": 2}}),
        ]
        self.assertEqual(browser.CdpPage(ws).call("Runtime.evaluate"), {"value": 2})

    def test_connection_reset_names_command_without_parameters(self):
        ws = Mock()
        ws.recv_text.side_effect = ConnectionResetError(10054, "forcibly closed")
        with self.assertRaises(browser.ChromeError) as caught:
            browser.CdpPage(ws).call(
                "Runtime.evaluate",
                {"expression": "secret"},
                timeout=2,
            )
        text = str(caught.exception)
        self.assertIn("Runtime.evaluate", text)
        self.assertIn("closed", text)
        self.assertNotIn("secret", text)

    def test_dead_initial_page_ends_the_search(self):
        self.assertTrue(browser.initial_page_failed(
            browser.ChromeError("Browser connection closed during Runtime.evaluate")
        ))
        self.assertFalse(browser.initial_page_failed(
            browser.ChromeError("Page script failed")
        ))

    def test_exit_code_is_added_when_the_process_has_quit(self):
        message = "Browser connection closed during Runtime.evaluate"
        self.assertEqual(browser.with_browser_exit(message, None), message)
        self.assertIn("exited with code -2147483645", browser.with_browser_exit(message, -2147483645))


if __name__ == "__main__":
    unittest.main()
