"""Run the browser scripts against small in-memory page fixtures."""
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("node"), "requires Node.js")
class CardScriptTests(unittest.TestCase):
    def run_script(self, fixture):
        harness = """
const assert = require("assert");
const read = path => require("fs").readFileSync(path, "utf8");
const run = name => JSON.parse(eval(read("js/" + name + ".js")));
const location = {href: "https://www.rednote.com/explore"};
"""
        subprocess.run(["node", "-e", harness + fixture], cwd=ROOT, check=True)

    def test_only_self_links_identify_account(self):
        self.run_script("""
const link = {href: "/user/profile/aaaaaaaaaaaaaaaa", innerText: "Author", closest: () => null};
const document = {querySelectorAll: () => [link]};
const unknown = run("read_account");
assert.strictEqual(unknown.userId, "");
assert.strictEqual(unknown.profileUrl, "");
link.innerText = "Me";
assert.strictEqual(run("read_account").userId, "aaaaaaaaaaaaaaaa");
""")

    def test_like_labels_and_avatar_counts(self):
        self.run_script("""
const card = {querySelector: () => null};
const link = {href: "/explore/abc", closest: () => card};
const document = {querySelector: () => null, querySelectorAll: s => s === "a[href]" ? [link] : []};
const scene = read("avatar/scene.js");
const count = eval("(" + scene.slice(scene.indexOf("function likeCount("),
                                    scene.indexOf("function formatLikes(")) + ")");
for (const [label, value] of [["3k+", 3000], ["1.2K", 1200], ["1,234", 1234],
                              ["1.2万+", 12000], ["1.2萬+", 12000], ["", null]]) {
  card.innerText = ["Title", "Author", "收藏 999", "评论 333", label].join("\\n");
  const note = run("extract_search").notes[0];
  assert.strictEqual(note.likes, label);
  assert.strictEqual(count(note), value);
}
""")

    def test_viewport_precedes_deduplication_and_preserves_dom_order(self):
        self.run_script("""
const window = {innerHeight: 800, innerWidth: 1200,
                getComputedStyle: () => ({visibility: "visible", opacity: "1"})};
function link(id, top, left=0) {
  const card = {className: "note-item", innerText: "Title", querySelector: () => null,
                getBoundingClientRect: () => ({top, bottom: top+100, left, right: left+100})};
  return {href: "/explore/" + id, closest: () => card};
}
const links = [link("b",800), link("a",0), link("b",780), link("c",-100), link("d",0,1200)];
const document = {querySelector: () => null, querySelectorAll: s =>
  s === "a[href]" ? links : s.includes("note-item") ? links.map(a => a.closest()) : []};
const result = run("extract_search");
assert.deepStrictEqual(result.notes.map(n => n.id), ["a","b"]);
assert.strictEqual(result.cardCount, 2);
assert.strictEqual(result.noteAnchorCount, 2);
assert.strictEqual(result.linkedNoteCount, 2);
const library = eval("((libraryRead) => { return " + read("js/extract_search.js") + "})(true)");
assert.strictEqual(JSON.parse(library).noteAnchorCount, 5);
""")

    def test_inactive_sort_requires_click(self):
        self.run_script("""
const window = {};
class MouseEvent {}
const item = {innerText: "Most Liked", className: "tag inactive", getAttribute: () => null,
              dispatchEvent() {}, click() { this.className = "tag active"; }};
const document = {querySelector: s => s === "div.filter-panel" ? document : null,
                  querySelectorAll: () => [item]};
assert.strictEqual(run("apply_search_sort").clicked, "Most Liked");
assert.strictEqual(run("apply_search_sort").already, true);
""")
