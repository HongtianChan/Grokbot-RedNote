#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Codex can load this repository as the same plugin Grok Bot already uses."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


class CodexPluginTests(unittest.TestCase):
    def test_manifest_points_at_the_existing_skill(self):
        manifest = load_json(ROOT / ".codex-plugin" / "plugin.json")
        self.assertEqual(manifest["name"], "grokbot-rednote")
        self.assertEqual(manifest["version"], "0.1.0")
        self.assertEqual(manifest["skills"], "./skills/")
        skill = ROOT / "skills" / "grokbot-rednote-search" / "SKILL.md"
        self.assertTrue(skill.is_file())
        text = skill.read_text(encoding="utf-8")
        self.assertIn("src/grokbot_rednote.py", text)
        self.assertIn("127.0.0.1:18765", text)
        self.assertIn("cloud computer", text)
        self.assertIn("codex plugin marketplace add", text)

    def test_project_enables_the_plugin_without_a_user_marketplace(self):
        text = (ROOT / ".codex" / "config.toml").read_text(encoding="utf-8")
        self.assertIn('[plugins."grokbot-rednote@grokbot-rednote"]', text)
        self.assertIn("enabled = true", text)

    def test_interface_keeps_prompts_short(self):
        interface = load_json(ROOT / ".codex-plugin" / "plugin.json")["interface"]
        prompts = interface["defaultPrompt"]
        self.assertLessEqual(len(prompts), 3)
        for prompt in prompts:
            self.assertLessEqual(len(prompt), 128)
        logo = ROOT / interface["logo"].removeprefix("./")
        icon = ROOT / interface["composerIcon"].removeprefix("./")
        self.assertTrue(logo.is_file())
        self.assertTrue(icon.is_file())

    def test_marketplace_loads_this_repository(self):
        marketplace = load_json(ROOT / ".agents" / "plugins" / "marketplace.json")
        self.assertEqual(marketplace["name"], "grokbot-rednote")
        entry = marketplace["plugins"][0]
        self.assertEqual(entry["name"], "grokbot-rednote")
        self.assertEqual(entry["source"], {"source": "local", "path": "./"})
        self.assertEqual(entry["policy"]["installation"], "AVAILABLE")
        self.assertEqual(entry["policy"]["authentication"], "ON_INSTALL")
        plugin_root = (ROOT / entry["source"]["path"]).resolve()
        self.assertEqual(plugin_root, ROOT)
        self.assertTrue((plugin_root / ".codex-plugin" / "plugin.json").is_file())
        self.assertTrue((plugin_root / "src" / "grokbot_rednote.py").is_file())
