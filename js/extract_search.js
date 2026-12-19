(() => {
  try {
    const loginWall = detectLoginWall();
    const seen = new Set();
    const linkedIds = new Set();
    const notes = [];
    let noteAnchorCount = 0;
    const textOf = (el) => (el ? (el.innerText || el.textContent || "").trim() : "");

    const idFromHref = (href) => {
      if (!href || typeof href !== "string") return null;
      let path = "";
      try {
        path = new URL(href, location.href).pathname || "";
      } catch (err) {
        return null;
      }
      // A profile page links each note as /user/profile/{user}/{note}.
      // /user/profile/{user} alone is the person, not a note.
      const profileNote = path.match(/\/user\/profile\/[0-9a-zA-Z]{16,}\/([0-9a-zA-Z]{16,})\/?$/i);
      const direct =
        path.match(/\/explore\/([0-9a-zA-Z]+)/i) ||
        path.match(/\/discovery\/item\/([0-9a-zA-Z]+)/i) ||
        path.match(/\/note\/([0-9a-zA-Z]{16,})/i) ||
        path.match(/\/search_result\/([0-9a-zA-Z]{16,})/i);
      const m = profileNote || direct;
      if (!m) return null;
      return { id: m[1], url: href };
    };

    const visibleText = (el) => {
      if (!el) return "";
      return (el.innerText || el.textContent || "")
        .split("\n")
        .map((s) => s.trim())
        .filter(Boolean);
    };

    const looksLikeCount = (s) =>
      /^(?:点赞|赞)?\s*\d+(?:,\d{3})*(?:\.\d+)?\s*[万萬wWkK]?\+?$/.test(s);
    const otherCount = (s) => /^(?:收藏|评论)\s*\d/.test(s);

    const looksLikeDate = (s) => {
      const t = String(s || "").trim();
      if (!t) return false;
      return (
        /^(刚刚|剛才|昨天|今天|前天)(\s+\d{1,2}:\d{2})?$/.test(t) ||
        /^\d+\s*(秒前|分钟前|分鐘前|小时前|小時前|天前|周前|週前|个月前|個月前)$/.test(t) ||
        /^\d{1,2}[-/.]\d{1,2}([-.\/]\d{2,4})?$/.test(t) ||
        /^(yesterday|today|just now)$/i.test(t) ||
        /^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}$/i.test(t) ||
        /^\d{1,2}\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?$/i.test(t)
      );
    };

    const inScreen = (element) => {
      if (typeof libraryRead !== "undefined" && libraryRead) return true;
      if (typeof window === "undefined") return true;
      const r = element.getBoundingClientRect();
      if (r.bottom <= r.top || r.right <= r.left || r.bottom <= 0 || r.right <= 0 ||
          r.top >= window.innerHeight || r.left >= window.innerWidth) return false;
      const style = window.getComputedStyle(element);
      return style.visibility === "visible" && style.opacity !== "0";
    };

    document.querySelectorAll("a[href]").forEach((a) => {
      const parsed = idFromHref(a.href);
      if (!parsed) return;
      let card = a.closest("section.note-item") || a.closest("section") || a.closest("li") || a.closest("article");
      if (!card) {
        let p = a.parentElement;
        let hops = 0;
        while (p && hops < 6) {
          const lines = visibleText(p);
          if (lines.length >= 2 && (p.offsetHeight || 0) > 80) {
            card = p;
            break;
          }
          p = p.parentElement;
          hops += 1;
        }
      }
      card = card || a;
      if (!inScreen(card)) return;
      noteAnchorCount += 1;
      linkedIds.add(parsed.id);
      if (seen.has(parsed.id)) {
        const existing = notes.find((n) => n.id === parsed.id);
        if (existing && /xsec_token=/.test(parsed.url) && !/xsec_token=/.test(existing.url)) {
          existing.url = parsed.url;
        }
        return;
      }

      let title = textOf(card.querySelector(".footer .title, .title"));
      let author = textOf(card.querySelector(".name-time-wrapper .name, a.author .name, .footer .name"))
        .split("\n")[0]
        .trim();
      const count = card.querySelector(".like-wrapper .count") || card.querySelector(".footer span.count, .count");
      let likes = textOf(count);
      if (otherCount(likes) || (count && count.closest && count.closest(".collect-wrapper, .comment-wrapper"))) {
        likes = "";
      }

      if (!title || !author || !likes) {
        const lines = visibleText(card).filter((line) => !otherCount(line));
        for (const line of lines) {
          if (!title && line.length >= 2 && !looksLikeCount(line) && !looksLikeDate(line) && line.length < 200) {
            title = line;
            continue;
          }
          if (looksLikeCount(line) && !likes) {
            likes = line.replace(/^(赞|点赞)\s*/, "");
          }
        }
        if (!author && lines.length >= 2) {
          const candidates = lines.filter((line) => line !== title && !looksLikeCount(line) && !looksLikeDate(line));
          if (candidates.length) author = candidates[candidates.length - 1];
        }
      }
      if (!title) title = (a.getAttribute("title") || a.innerText || "").trim().split("\n")[0];
      if (!title && a.getAttribute) {
        title = String(a.getAttribute("aria-label") || "").trim().split("\n")[0];
      }
      if (!title && card.querySelector) {
        const img = card.querySelector("img");
        if (img && img.getAttribute) {
          title = String(img.getAttribute("alt") || "").trim().split("\n")[0];
        }
      }
      if (!title) return;

      seen.add(parsed.id);
      notes.push({
        id: parsed.id,
        url: parsed.url,
        title: title.slice(0, 200),
        author: author.slice(0, 80),
        likes: String(likes).slice(0, 20)
      });
    });

    const isNoteCard = (el) => {
      const cls = String((el && el.className) || "");
      if (cls.indexOf("note-item") === -1) return false;
      const parent = el.parentElement;
      return !(parent && parent.closest && parent.closest("section.note-item, .note-item"));
    };
    const noteItems = Array.from(document.querySelectorAll("section.note-item, .note-item")).filter(isNoteCard).filter(inScreen);
    const coverOnly = noteItems.length
      ? []
      : Array.from(document.querySelectorAll("a.cover")).filter(inScreen);
    const cardCount = noteItems.length || coverOnly.length;
    const expectedFeed = !!document.querySelector(
      "section.note-item, .note-item, .feeds-container, .search-layout__main, .feeds-page"
    );

    return JSON.stringify({
      ok: true,
      loginWall,
      pageUrl: location.href,
      pageTitle: document.title,
      count: notes.length,
      noteAnchorCount,
      linkedNoteCount: linkedIds.size,
      cardCount,
      expectedFeed,
      notes
    });
  } catch (err) {
    return JSON.stringify({ ok: false, error: String(err), pageUrl: location.href });
  }

  function detectLoginWall() {
    const url = location.href || "";
    if (/\/login\b|passport\.xiaohongshu|login_mode=/.test(url)) return true;
    const text = document.body ? document.body.innerText || "" : "";
    const strongLogin =
      /手机号登录|验证码登录|二维码已过期/.test(text) &&
      /登录后|立即登录|同意协议/.test(text);
    const hasProfileLink = !!document.querySelector('a[href*="/user/profile/"]');
    const hasNotes =
      document.querySelectorAll('a[href*="/explore/"], a[href*="/search_result/"], a[href*="/discovery/item/"]').length >= 3;
    if (hasNotes || hasProfileLink) return false;
    return strongLogin;
  }
})();
