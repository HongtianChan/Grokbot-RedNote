(() => {
  // library-tab: one click on the profile tab itself. Not a note's 收藏, and not 赞, 评论, or 关注.
  try {
    const tab = "__LIBRARY_TAB__";
    const act = "__LIBRARY_ACT__";
    const wanted = tab === "likes"
      ? ["点赞", "喜欢", "赞过", "Likes", "Liked"]
      : ["收藏", "Saves", "Saved"];
    const known = wanted.concat(["笔记", "Notes", "Posts"]);
    const textOf = (el) => ((el && (el.innerText || el.textContent)) || "").replace(/\s+/g, " ").trim();
    const tabName = (el) => {
      const line = textOf(el).split("\n")[0].trim();
      const stripped = line.replace(/[\s·]*\d+(?:[.,]\d+)?(?:[万wW]\+?)?\+?$/, "").trim();
      if (known.indexOf(stripped) !== -1) return stripped;
      if (known.indexOf(line) !== -1) return line;
      return "";
    };
    const inNote = (el) => !!(el && el.closest && el.closest(
      "section.note-item, .note-item, .note-card, .footer, a.author"
    ));
    const isTab = (el) => {
      if (!el || inNote(el)) return false;
      const name = tabName(el);
      if (!name) return false;
      const compact = textOf(el).replace(/\s+/g, "");
      return compact.length <= name.length + 8;
    };
    const ownSelected = (el) => {
      if (!el || !el.getAttribute) return false;
      const aria = (
        el.getAttribute("aria-selected")
        || el.getAttribute("aria-pressed")
        || el.getAttribute("aria-current")
        || ""
      ).toLowerCase();
      if (aria === "true" || aria === "page") return true;
      const marked = (el.getAttribute("data-active") || el.getAttribute("data-selected") || "").toLowerCase();
      if (marked === "true" || marked === "1") return true;
      const cls = el.className ? String(el.className) : "";
      if (/(^|[^a-zA-Z])inactive([^a-zA-Z]|$)/.test(cls)) return false;
      return /(^|[^a-zA-Z])(active|selected|current|checked)([^a-zA-Z]|$)/.test(cls);
    };
    const nodes = Array.from(document.querySelectorAll(
      '[role="tab"], button, a, li, span, div'
    )).filter(isTab);
    const inBar = nodes.filter((el) => {
      if (el.getAttribute && el.getAttribute("role") === "tab") return true;
      return !!(el.closest && el.closest(
        '[role="tab"], [role="tablist"], [class*="tab"], [class*="Tab"]'
      ));
    });
    const pool = inBar.length ? inBar : [];
    const marked = pool.filter(ownSelected);
    const names = marked.map(tabName).filter(Boolean).filter((name, index, all) => all.indexOf(name) === index);
    const selected = names.length === 1 ? names[0] : "";
    const applied = wanted.indexOf(selected) !== -1;
    const target = pool.filter((el) => wanted.indexOf(tabName(el)) !== -1)
      .sort((a, b) => textOf(a).length - textOf(b).length)[0] || null;
    if (act === "click" && !applied && target && !inNote(target) && typeof target.click === "function") {
      target.click();
      return JSON.stringify({
        ok: true,
        applied: false,
        selected: selected,
        clicked: tabName(target),
        found: true,
      });
    }
    return JSON.stringify({
      ok: true,
      applied: applied,
      selected: selected,
      clicked: "",
      found: !!target,
    });
  } catch (err) {
    return JSON.stringify({
      ok: false,
      applied: false,
      selected: "",
      clicked: "",
      found: false,
      error: String(err),
    });
  }
})();
