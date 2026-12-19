#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""WorkBuddy, Claude Code, and DeepSeek Harness load this same local plugin."""
from __future__ import annotations

import json
import re
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "grokbot-rednote-search" / "SKILL.md"
KEBAB = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def load_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def frontmatter_name(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    block = text.split("---", 2)[1]
    for line in block.splitlines():
        if line.startswith("name:"):
            return line.split(":", 1)[1].strip()
    raise AssertionError("skill frontmatter has no name")


class HostPluginTests(unittest.TestCase):
    def test_skill_name_is_kebab_case(self):
        name = frontmatter_name(SKILL)
        self.assertEqual(name, "grokbot-rednote-search")
        self.assertRegex(name, KEBAB)
        text = SKILL.read_text(encoding="utf-8")
        self.assertIn("WorkBuddy", text)
        self.assertIn("Claude Code", text)
        self.assertIn("DeepSeek Harness", text)
        self.assertIn("127.0.0.1", text)

    def test_claude_manifest_keeps_the_default_skill_scan(self):
        manifest = load_json(ROOT / ".claude-plugin" / "plugin.json")
        self.assertEqual(manifest["name"], "grokbot-rednote")
        self.assertEqual(manifest["version"], "0.1.0")
        self.assertEqual(manifest["displayName"], "Grokbot-RedNote")
        self.assertNotIn("skills", manifest)
        self.assertTrue(SKILL.is_file())

    def test_claude_marketplace_loads_this_repository(self):
        marketplace = load_json(ROOT / ".claude-plugin" / "marketplace.json")
        self.assertEqual(marketplace["name"], "grokbot-rednote")
        self.assertEqual(marketplace["owner"]["name"], "Hongtian Chan")
        entry = marketplace["plugins"][0]
        self.assertEqual(entry["name"], "grokbot-rednote")
        self.assertEqual(entry["source"], "./")
        plugin_root = (ROOT / entry["source"]).resolve()
        self.assertEqual(plugin_root, ROOT)
        self.assertTrue((plugin_root / ".claude-plugin" / "plugin.json").is_file())
        self.assertTrue((plugin_root / "src" / "grokbot_rednote.py").is_file())

    def test_workbuddy_runtime_matches_source(self):
        package = ROOT / "dist" / "workbuddy" / SKILL.parent.name
        runtime = list(ROOT.glob("src/*.py")) + list(ROOT.glob("js/*.js"))
        with zipfile.ZipFile(package.with_suffix(".zip")) as archive:
            for source in runtime:
                relative = source.relative_to(ROOT)
                with self.subTest(path=relative):
                    self.assertEqual((package / relative).read_bytes(), source.read_bytes())
                    self.assertEqual(archive.read(package.name + "/" + relative.as_posix()), source.read_bytes())
            for name in ("SKILL.md", "cover.png"):
                self.assertEqual(archive.read(package.name + "/" + name), (package / name).read_bytes())

    def test_workbuddy_manifest_uses_the_existing_skill_directory(self):
        manifest = load_json(ROOT / ".workbuddy-plugin" / "plugin.json")
        self.assertEqual(manifest["name"], "grokbot-rednote")
        self.assertEqual(manifest["version"], "0.1.0")
        self.assertNotIn("skills", manifest)
        self.assertTrue(SKILL.is_file())

    def test_deepseek_project_skill_is_the_same_file(self):
        link = ROOT / ".dsh" / "skills" / "grokbot-rednote-search"
        self.assertTrue(link.is_symlink())
        self.assertEqual(link.resolve(), SKILL.parent.resolve())
        self.assertEqual(frontmatter_name(link / "SKILL.md"), "grokbot-rednote-search")
