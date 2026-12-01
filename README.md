English | [中文](README.zh.md)

<div align="center">

<img src="assets/happy.png" width="132" height="132" alt="Grokbot-RedNote">

<h1>Grokbot-RedNote</h1>

<p><strong>Hey human, this is not for you.</strong></p>

<p><strong>A plugin for Grok Bot: search Xiaohongshu in a signed-in browser, collect the titles and links, and send them back into the Grok Bot chat.</strong></p>

<table align="center">
<tr>
<td align="center" valign="top" width="512">
<img src="assets/xiaohongshu.jpg" width="240" alt="Xiaohongshu: Drunk">
<br>
<sub><b>Xiaohongshu</b><br>Drunk　955473847</sub>
</td>
<td align="center" valign="top" width="512">
<img src="assets/zanshang.jpg" width="240" alt="Tip QR code">
<br>
<sub><b>This takes work — treat me to a milk tea?</b></sub>
</td>
</tr>
</table>

<p>Still in development. If you find a bug, feel free to message me on Xiaohongshu. Compliments are welcome too~ -v-</p>

<p><sub>macOS and Windows · in development</sub></p>

</div>

> [!IMPORTANT]
> This is an **unofficial** tool, and it is open source (this takes work, tips welcome -v-). Search uses a separate Chrome or Edge profile and does not open a window on screen. On macOS the companion window opens while it searches. That browser comes on-screen only when Xiaohongshu asks you to sign in. It has no partnership or authorization with Xiaohongshu or xAI.

## What it is

Grokbot-RedNote is a plugin for Grok Bot. It searches Xiaohongshu in a signed-in browser, collects the titles and links, and sends them back into the Grok Bot chat. It runs one search, keeps the first screen, at most 20 most-liked notes, then stops. It does not open notes, turn the page, or judge what the notes mean. macOS and Windows each use their own local service. They do not share files or browser profiles.

The public repo allows 10 searches a day.

## Privacy

On macOS, search runs on your Mac. The local service listens only on `127.0.0.1`. It starts its own Chrome or Edge profile under `~/Library/Application Support/Grokbot-RedNote` and keeps that browser hidden. Your everyday browser is not read and is not brought forward. The companion window stays in front. The query, note titles, and links are not sent to the author's server. The service log records the route only, such as `GET /search`, and leaves the query out. The daily count stays on this Mac. There is no account system.

On Windows, the same service listens only on `127.0.0.1`. Current Chrome and Edge will not open a debugging port on the everyday profile, so the service starts its own Chrome or Edge profile in `%LOCALAPPDATA%\Grokbot-RedNote` and keeps that window off-screen. If Xiaohongshu asks for sign-in, the window is brought on-screen once. The everyday browser profile is not read. The query, note titles, and links are not sent to the author's server. The service log records the route only, such as `GET /search`, and leaves the query out. The daily count stays on this PC.

## Marketplace review

Review needs the local service and one sign-in in the plugin's own browser.

1. Install the plugin in Grok Bot from this repository, and run the service on this computer.
2. Sign in once if the service brings its Chrome or Edge window on-screen. Later searches stay hidden and reuse that sign-in.
3. Tell the Bot a search, for example: fill light for a selfie at home.
4. A successful reply lists at most 20 note titles and links, and does not search a second time.

Author: Hongtian Chan ([chenhongtian.com](https://chenhongtian.com/), also called Drunk).

## Prerequisites

### macOS

- System `/usr/bin/python3`, version 3.9 or later; no `pip install` needed. The search service itself only requires this version of Python
- `curl` (`install.sh` uses it to check whether the service is up)
- Google Chrome or Microsoft Edge. The service keeps its own hidden profile. Sign in to the [Xiaohongshu website](https://www.rednote.com/) if that window comes on-screen. Your everyday browser can stay open.

If `/usr/bin/python3` is missing, `./install.sh` will tell you to install the macOS Command Line Tools (`xcode-select --install`).

### Windows

- Python 3.9 or later from [python.org](https://www.python.org/downloads/windows/), with the py launcher enabled. No `pip install` needed. Windows does not include Python.
- Google Chrome or Microsoft Edge. The service keeps its own profile. Sign in to the [Xiaohongshu website](https://www.rednote.com/) if that window comes on-screen.
- PowerShell 5.1, which Windows 10 and Windows 11 already include.

## Clone

```sh
git clone https://github.com/HongtianChan/Grokbot-RedNote.git
cd Grokbot-RedNote
```

## install.sh

Run `./install.sh` from the project root. It writes `launchd/com.drunk.grokbotrednote.plist` to `~/Library/LaunchAgents/com.drunk.grokbotrednote.plist` (filling in this machine's project path, so you do not have to edit paths by hand) and starts `/usr/bin/python3 src/grokbot_rednote.py --service`. If a healthy service is already running on port `18765`, the script writes the LaunchAgent file but does not load it yet, so it will not start a second copy. The local service address is `http://127.0.0.1:18765`.

## start-service.sh

If you do not want a LaunchAgent, you can run `./start-service.sh` from the project root instead. It runs `/usr/bin/python3 src/grokbot_rednote.py --service` and starts the same local service in the foreground. Do not run it again while the service is already running (including right after `./install.sh`), or it will fail because the port is already in use.

## install.ps1

On Windows, run this from the project root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1
```

It registers a per-user scheduled task named `Grokbot-RedNote` that starts `py -3 src/grokbot_rednote.py --service` at logon, and starts the service now when port `18765` is free. If a healthy service is already running, the task is written and the current process is left alone. The local service address is `http://127.0.0.1:18765`. The log is `%TEMP%\grokbot-rednote-service.log`.

Searches stay off-screen. If Xiaohongshu asks for sign-in, that Chrome or Edge window comes on-screen. Later searches reuse the sign-in. Your everyday browser can stay open.

## start-service.ps1

If you do not want the scheduled task, run `.\start-service.ps1` from the project root. It runs the same service in the foreground. Do not run it again while the service is already running (including right after `install.ps1`), or it will fail because the port is already in use.

## Check that the service is running

```sh
curl http://127.0.0.1:18765/health
```

A response that includes `"ok": true` means the service is up.

## How to use it

Keep the service running, and let Grok Bot call the local service. A request with no specific subject, such as today's hot notes, opens the discover feed and ranks the visible cards by like count. It does not type that sentence into the search box. A named subject still uses search, for example:

```sh
curl 'http://127.0.0.1:18765/search?q=keyword'
```

The default is Xiaohongshu's Most Liked filter. Searches from Grok Bot also include `sort=likes` automatically, so you do not have to ask for that ordering. To use Comprehensive instead, add `sort=comprehensive` or `sort=综合`:

```sh
curl 'http://127.0.0.1:18765/search?q=keyword&sort=comprehensive'
```

On success, it returns note titles and links. You can also give Grok Bot the repository link and ask it to set this up and call the API for you.

## Daily search limit

Running from this repository allows 10 searches per day, resetting at local midnight.

## License

This project is licensed under the [MIT License](LICENSE). The plugin is free to add from the marketplace. See [LICENSE](LICENSE) for the full text.
