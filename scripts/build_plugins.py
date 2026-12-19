"""Refresh the local Codex marketplace and standalone WorkBuddy package."""
import json
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = Path(".agents/plugins/marketplace.json")
RUNTIME = """
src/account.py src/chrome_session.py src/grokbot_rednote.py src/note_urls.py
src/platform_host.py src/rate_limit.py src/search_query.py src/windows_browser.py
js/apply_search_sort.js js/extract_search.js js/open_library_tab.js js/read_account.js
""".split()
CODEX = RUNTIME + """
.codex-plugin/plugin.json skills/grokbot-rednote-search/SKILL.md
README.md README.zh.md LICENSE fetch.sh install.sh install.ps1
start.sh start-service.sh start-service.ps1
macos/Info.plist macos/main.swift windows/PetHost.cs windows/pet.manifest
windows/start-pet.ps1 windows/start-pet.cmd
assets/happy.png assets/icon.icns assets/logo.svg assets/xiaohongshu.jpg assets/zanshang.jpg
avatar/bridge.js avatar/pet.html avatar/pet.js avatar/results.html avatar/scene.html
avatar/scene.js avatar/sfx.js avatar/sounds/bubble-pop.mp3 avatar/sounds/wooden-click.mp3
""".split()


def copy_files(folder, names):
    for name in names:
        source = ROOT / name
        target = folder / name
        if source.resolve() != source or target.resolve() != target:
            raise ValueError("Unexpected symlink for " + name)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(source, target)


def build_codex(folder):
    expected = {Path("grokbot-rednote") / name for name in CODEX} | {CATALOG}
    for path in folder.rglob("*"):
        if path.is_symlink() or (path.is_file() and path.relative_to(folder) not in expected):
            raise ValueError("Unexpected distribution file: " + str(path))
    catalog = json.loads((ROOT / CATALOG).read_text(encoding="utf-8"))
    catalog["plugins"][0]["source"]["path"] = "./grokbot-rednote"
    copy_files(folder / "grokbot-rednote", CODEX)
    path = folder / CATALOG
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def workbuddy_skill(inputs):
    template = (inputs / "SKILL.md").read_text(encoding="utf-8")
    metadata, location = template.split("\n---\n", 1)
    main = ROOT / "skills/grokbot-rednote-search/SKILL.md"
    body = main.read_text(encoding="utf-8").split("\n---\n", 1)[1]
    # The standalone skill bundles src/ directly beside SKILL.md.
    root_hint = "That root is the directory containing both `skills/` and `src/grokbot_rednote.py`."
    if body.count(root_hint) != 1 or not location.strip():
        raise ValueError("Check the WorkBuddy startup instructions")
    return metadata + "\n---\n" + body.replace(root_hint, location.strip())


def build_workbuddy(folder):
    inputs = ROOT / "packaging/workbuddy"
    skill = workbuddy_skill(inputs)
    for path in (folder / "cover.png", folder / "SKILL.md", folder.with_suffix(".zip")):
        if path.resolve() != path:
            raise ValueError("Unexpected symlink for " + str(path))
    copy_files(folder, RUNTIME)
    shutil.copy(inputs / "cover.png", folder / "cover.png")
    (folder / "SKILL.md").write_bytes(skill.encode("utf-8"))
    with zipfile.ZipFile(folder.with_suffix(".zip"), "w") as archive:
        for name in sorted(RUNTIME + ["SKILL.md", "cover.png"]):
            entry = zipfile.ZipInfo(folder.name + "/" + name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, (folder / name).read_bytes(), zipfile.ZIP_DEFLATED)


if __name__ == "__main__":
    build_codex(ROOT / "dist/codex")
    build_workbuddy(ROOT / "dist/workbuddy/grokbot-rednote-search")
