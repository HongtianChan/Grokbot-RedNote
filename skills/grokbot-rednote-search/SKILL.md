---
name: Grokbot-RedNote
description: Use when the user wants Xiaohongshu notes brought into the chat. Browse the discover feed by default. Search only for a named subject.
---

# Grokbot-RedNote

You decide what to retrieve. The default is the discover feed, not the search box. One call, then stop. Do not open notes or add a conclusion.

1. Check `GET http://127.0.0.1:18765/health`. If it does not return `"ok": true`, start it from this plugin's root and wait until health is ok. That root is the directory containing both `skills/` and `src/grokbot_rednote.py`. Use it even when the open workspace is a different folder. On macOS: `/usr/bin/python3 src/grokbot_rednote.py --service` in the background. On Windows: `py -3 src/grokbot_rednote.py --service` in the background. Do not install a LaunchAgent or a logon task. The process exits about 5 minutes after the last search, and also when Grok Bot quits. It stays up while its sign-in window is open. It also stays up while a note window is open, including after Grok Bot quits, until that window is closed. It quits its browser when it exits. The service opens its own companion: the macOS window, or a Windows desktop pet. Do not open a browser yourself.
2. If the user did not name a specific subject, call `GET http://127.0.0.1:18765/browse` once. This opens Xiaohongshu's discover page and returns the visible notes ranked by the like count on each card. Requests such as 今日热点, 热搜, 推荐, and "what's hot" are this case. Do not invent a keyword for them.
3. If the user named a specific subject, call `GET http://127.0.0.1:18765/search?q=SUBJECT&sort=likes` once. `q` is only that subject, a few words. Do not send the user's whole sentence.
4. Return each note's title, `url`, and `web_url`. `url` opens the note on this computer in the browser profile that already signed in. That window stays until the user closes it, and closing the browser keeps the sign-in. `url` works only while this computer's service is running. `web_url` is the link for a phone, and for opening the note after this service has stopped. It uses the Xiaohongshu login on that phone or in that browser, not this computer's signed-in profile. The default browser on this computer does not have this sign-in, so prefer `url` here. If `web_url` has no xsec_token, say the note may show 获取信息失败. Do not invent a token. Then stop.
5. If the response has `"loginWall": true`, the sign-in window is already on screen. Tell the user to finish signing in there. Do not open a browser. Do not call the service again until they say they have signed in. The next call reuses that same window and keeps the sign-in.

The service already stops after the first screen, at 20 notes. The number used for ranking is the like count printed on the card. Collects and views are not on that card. Pass `sort=comprehensive` only when the user explicitly asks for 综合 order on a subject search. Do not call the service again in this turn.
