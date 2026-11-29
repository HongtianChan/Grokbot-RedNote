---
name: Grokbot-RedNote
description: Use when the user wants Xiaohongshu notes brought into the chat. Run one local search and stop.
---

# Grokbot-RedNote

Bring one screen of notes back. Do not search again, open notes, or add a conclusion.

1. Check `GET http://127.0.0.1:18765/health`. If it does not return `"ok": true`, say the local service is not running and stop.
2. Call `GET http://127.0.0.1:18765/search?q=USER_WORDS&sort=likes` once. Use the user's words as `q`. Do not rewrite them.
3. Return the note titles and links from that response. Then stop.

The service already stops after the first screen, at 20 notes. Pass `sort=comprehensive` only when the user explicitly asks for 综合 order. Do not call the service again in this turn.
