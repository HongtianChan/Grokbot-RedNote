---
name: Grokbot-RedNote
description: Use when the user wants Xiaohongshu notes brought into the chat. Browse the discover feed by default. Search only for a named subject.
---

# Grokbot-RedNote

You decide what to retrieve. The default is the discover feed, not the search box. One call, then stop. Do not open notes or add a conclusion.

1. Check `GET http://127.0.0.1:18765/health`. If it does not return `"ok": true`, say the local service is not running and stop.
2. If the user did not name a specific subject, call `GET http://127.0.0.1:18765/browse` once. This opens Xiaohongshu's discover page and returns the visible notes ranked by the like count on each card. Requests such as 今日热点, 热搜, 推荐, and "what's hot" are this case. Do not invent a keyword for them.
3. If the user named a specific subject, call `GET http://127.0.0.1:18765/search?q=SUBJECT&sort=likes` once. `q` is only that subject, a few words. Do not send the user's whole sentence.
4. Return the note titles and links from that response. Then stop.

The service already stops after the first screen, at 20 notes. The number used for ranking is the like count printed on the card. Collects and views are not on that card. Pass `sort=comprehensive` only when the user explicitly asks for 综合 order on a subject search. Do not call the service again in this turn.
