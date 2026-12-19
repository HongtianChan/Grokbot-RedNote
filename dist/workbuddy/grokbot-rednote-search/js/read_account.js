(() => {
  // account-scan: the signed-in person's own profile link, not an author on a note card.
  try {
    const hrefId = (href) => {
      try {
        const url = new URL(href, location.href);
        const host = (url.hostname || "").toLowerCase();
        const allowed = host === "xiaohongshu.com" || host.endsWith(".xiaohongshu.com")
          || host === "rednote.com" || host.endsWith(".rednote.com");
        if (!allowed || url.protocol !== "https:") return null;
        const match = (url.pathname || "").match(/^\/user\/profile\/([0-9a-zA-Z]{16,})\/?$/);
        if (!match) return null;
        return { userId: match[1], href: url.href };
      } catch (err) {
        return null;
      }
    };
    const page = hrefId(location.href) || { userId: "", href: "" };
    const loginUrl = /\/login\b|passport\.xiaohongshu|login_mode=/.test(location.href || "");
    const empty = {
      ok: true,
      loginWall: loginUrl,
      userId: "",
      profileUrl: "",
      pageUrl: location.href,
      pageUserId: page.userId || "",
    };
    if (loginUrl) return JSON.stringify(empty);

    const inCard = (el) => !!(el.closest && el.closest(
      "section.note-item, .note-item, .note-card, .footer, a.author"
    ));
    const selfText = /^(我|我的|Me|Profile)$/i;
    const links = Array.from(document.querySelectorAll('a[href*="/user/profile/"]'))
      .filter((el) => !inCard(el))
      .map((el) => {
        const parsed = hrefId(el.href);
        if (!parsed) return null;
        const text = ((el.innerText || el.textContent || "").trim().split("\n")[0] || "").trim();
        const side = !!(el.closest(
          "header, nav, aside, [class*='sidebar'], [class*='side-bar'], [class*='header']"
        ));
        return { text, side, userId: parsed.userId, href: parsed.href };
      })
      .filter(Boolean);
    const chosen = links.find((item) => selfText.test(item.text))
      || links.find((item) => item.side)
      || null;
    let profileUrl = chosen ? chosen.href : "";
    const userId = chosen ? chosen.userId : "";
    if (chosen && page.userId && page.userId === chosen.userId) {
      profileUrl = location.href;
    }
    return JSON.stringify({
      ok: true,
      loginWall: false,
      userId,
      profileUrl,
      pageUrl: location.href,
      pageUserId: page.userId || "",
    });
  } catch (err) {
    return JSON.stringify({
      ok: false,
      error: String(err),
      userId: "",
      profileUrl: "",
      pageUrl: "",
      pageUserId: "",
    });
  }
})();
