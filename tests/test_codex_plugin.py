#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Codex can load this repository as the same plugin Grok Bot already uses."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts import build_plugins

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

    def build_marketplace(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        build_plugins.build_codex(root / "dist/codex")
        return root

    def test_marketplace_loads_this_repository(self):
        marketplace = load_json(ROOT / ".agents" / "plugins" / "marketplace.json")
        self.assertEqual(marketplace["name"], "grokbot-rednote")
        entry = marketplace["plugins"][0]
        self.assertEqual(entry["name"], "grokbot-rednote")
        self.assertEqual(entry["source"]["source"], "local")
        self.assertEqual(entry["policy"]["installation"], "AVAILABLE")
        self.assertEqual(entry["policy"]["authentication"], "ON_INSTALL")
        self.assertEqual(entry["source"]["path"], "./dist/codex/grokbot-rednote")
        plugin_root = self.build_marketplace() / entry["source"]["path"]
        self.assertTrue((plugin_root / ".codex-plugin" / "plugin.json").is_file())
        self.assertTrue((plugin_root / "src" / "grokbot_rednote.py").is_file())

    def test_clean_marketplace_is_reproducible(self):
        folder = self.build_marketplace() / "dist/codex"
        source = load_json(folder / build_plugins.CATALOG)["plugins"][0]["source"]
        self.assertEqual(source, {"source": "local", "path": "./grokbot-rednote"})
        plugin = (folder / source["path"]).resolve()
        self.assertEqual(plugin.parent, folder.resolve())
        runtime = list(ROOT.glob("src/*.py")) + list(ROOT.glob("js/*.js"))
        for path in runtime:
            self.assertIn(path.relative_to(ROOT).as_posix(), build_plugins.CODEX)

        def contents(root):
            files = {}
            for path in root.rglob("*"):
                self.assertFalse(path.is_symlink())
                self.assertNotIn(path.name, {".git", "local", "promo", ".superpowers", "__pycache__", "docs"})
                if path.is_file():
                    files[path.relative_to(root)] = path.read_bytes()
            return files

        self.assertEqual(contents(folder), contents(self.build_marketplace() / "dist/codex"))
        self.assertEqual(set(contents(folder)), {build_plugins.CATALOG} |
                         {Path(plugin.name) / name for name in build_plugins.CODEX})
        self.assertEqual(contents(plugin), {Path(name): (ROOT / name).read_bytes()
                                            for name in build_plugins.CODEX})
