English | [中文](README.zh.md)

<div align="center">

<img src="assets/happy.png" width="132" height="132" alt="Grokbot-RedNote">

<h1>Grokbot-RedNote</h1>

<p><strong>Hey human, this is not for you.</strong></p>

<p><strong>A plugin for Grok Bot: search Xiaohongshu in a signed-in browser, collect the titles and links, and send them back into the Grok Bot chat.</strong></p>

<p>Using WorkBuddy? <a href="#workbuddy">Get bobo Notes</a></p>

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
> This is an **unofficial** tool, and it is open source (this takes work, tips welcome -v-). Search uses a separate Chrome or Edge profile and does not open a window on screen. On macOS the companion window opens while it searches. On Windows a borderless desktop pet opens. That browser comes on-screen only when Xiaohongshu asks you to sign in. It has no partnership or authorization with Xiaohongshu or xAI.

## A note on use

This tool does not support or encourage scraping Xiaohongshu, and it is meant to be used in line with Xiaohongshu's terms of service. If Grok Bot can read Xiaohongshu content, it is because you asked it to. The plugin does not fetch or distribute that content on its own. It only keeps a browser sign-in on this computer, so your own logged-in browser can be used.

## What it is

Grokbot-RedNote is a plugin for Grok Bot. It searches Xiaohongshu in a signed-in browser, collects the titles and links, and sends them back into the Grok Bot chat. It runs one search, keeps the first screen, and returns however many notes that screen produced, then stops. It does not open notes, turn the page, or judge what the notes mean. macOS and Windows each use their own local service. They do not share files or browser profiles.

The public repo allows 10 searches a day.

## Questions

### Can this affect the account?

I built this, and I use it. I am the last person who wants an account restricted because of it, and I worry about that more than anyone reading this. The sign-in stays in a browser profile on this computer, and the visit leaves through this computer's network. The window appears only when Xiaohongshu asks for sign-in. Sign in once there. Later searches reuse it. Xiaohongshu can still ask again. The sign-in is not sent to the author's server, and the author does not run one. The search is sent to Xiaohongshu, the same way a search in your own browser is.

This is an unofficial plugin. Xiaohongshu's terms do not allow an unauthorized third-party plugin to sign in or use the platform. It has no partnership or authorization with Xiaohongshu or xAI. I am trying to talk with the official side. Account safety comes first. The risk of a restriction is small, and it is not zero. The public version allows 10 searches a day, and that cap should probably be lower, to limit abuse. The count resets at local midnight.

### What does one read return?

One discover page, or one search. Only cards at least partly visible in the initial viewport are read, in page order, before any requested likes ranking. Chat shows the source or query and the first-screen count, then one numbered row per note in the returned order. Each row shows the clickable title, author and original like count. Missing fields appear as —. Partial reads carry a notice above the list. Errors and empty screens have separate messages. It does not download videos or images, and it does not return note text or comments to the chat.

### When does it browse, and when does it search?

A request with no specific subject opens the discover page and ranks the cards by the like count printed on them. It does not type "today's hot notes" into the search box. A named subject is one search, most liked by default. The service stays on this computer at `127.0.0.1`.

### Why does a share link show the note?

`xhslink.cn` opens that note's web page, and the address carries the `xsec_token` from that share. The page can show the text, the video, and the comments it has already loaded. The plugin does not pull those back into the chat. The Bot can look at what the page is already playing. The plugin does not download the video file. A note address without that share token often stops on a sign-in page or a blank page.

### How is this different from computer use?

Computer use is the Bot clicking through the page on its cloud computer, one screen at a time. It can open the note and the comments, and it reads numbers off the picture. That does not do much with an agent. At that point you might as well scroll Xiaohongshu yourself. This plugin makes one call and returns the fields on that first screen of cards.

### Why not the cloud computer or an MCP server?

Every Grok Bot on the account shares one cloud computer, and a Xiaohongshu sign-in on it is shared too. Visits leave from that shared cloud address range by default, and some sites block that kind of address. The official catalog has no Xiaohongshu connector. This plugin keeps the sign-in and the read on your computer.

## Privacy

On macOS, search runs on your Mac. The local service listens only on `127.0.0.1`. It starts its own Chrome or Edge profile under `~/Library/Application Support/Grokbot-RedNote` and keeps that browser hidden. Your everyday browser is not read and is not brought forward. The companion window stays in front. The query, note titles, and links are not sent to the author's server. The service log records the route only, such as `GET /search`, and leaves the query out. The daily count stays on this Mac. There is no account system.

On Windows, the same service listens only on `127.0.0.1`. Current Chrome and Edge will not open a debugging port on the everyday profile, so the service starts its own Chrome or Edge profile in `%LOCALAPPDATA%\Grokbot-RedNote` and keeps that window off-screen. A borderless desktop pet stays in front while that service is open. It does not read the everyday browser. If Xiaohongshu asks for sign-in, the window is brought on-screen once. The everyday browser profile is not read. The query, note titles, and links are not sent to the author's server. The service log records the route only, such as `GET /search`, and leaves the query out. The daily count stays on this PC.

## Marketplace review

Review needs the local service and one sign-in in the plugin's own browser.

1. Install the plugin in Grok Bot from this repository, and run the service on this computer.
2. Sign in once if the service brings its Chrome or Edge window on-screen. Later searches stay hidden and reuse that sign-in.
3. Tell the Bot a search, for example: fill light for a selfie at home.
4. A successful reply lists the titles and links from that single first screen, and does not search a second time.

Author: Hongtian Chan ([chenhongtian.com](https://chenhongtian.com/), also called Drunk).

## Prerequisites

### macOS

- System `/usr/bin/python3`, version 3.9 or later; no `pip install` needed. The search service itself only requires this version of Python
- `curl` for ZIP downloads. `install.sh` checks the Python version and removes the old LaunchAgent.
- The bundled macOS companion app requires Apple Silicon (arm64).
- Google Chrome or Microsoft Edge. The service keeps its own hidden profile. If that window comes on-screen, sign in on the [domestic site](https://www.xiaohongshu.com/) first. A profile that is already signed in only on [rednote.com](https://www.rednote.com/) keeps using that sign-in. Your everyday browser can stay open.

If `/usr/bin/python3` is missing, `./install.sh` will tell you to install the macOS Command Line Tools (`xcode-select --install`).

### Windows

- Python 3.9 or later from [python.org](https://www.python.org/downloads/windows/), with the py launcher enabled. No `pip install` needed. Windows does not include Python.
- Google Chrome or Microsoft Edge. The service keeps its own profile. If that window comes on-screen, sign in on the [domestic site](https://www.xiaohongshu.com/) first. A profile that is already signed in only on [rednote.com](https://www.rednote.com/) keeps using that sign-in.
- PowerShell 5.1, which Windows 10 and Windows 11 already include.
- The WebView2 runtime. Current Windows 11 and Edge already include it. The first search downloads the host libraries into `%LOCALAPPDATA%\Grokbot-RedNote`. No `pip install`.

## Clone

```sh
git clone https://github.com/HongtianChan/Grokbot-RedNote.git
cd Grokbot-RedNote
```

When the link drops, do not retry `git clone`. A stopped clone has no `install.sh`. Download this one zip instead. The download resumes after a drop. Use a new or empty folder.

```sh
(
set -e
dest="$HOME/Grokbot-RedNote"
if [ -f "$dest/install.sh" ] && [ -f "$dest/src/grokbot_rednote.py" ]; then
  echo "Already installed: $dest"
  exit 0
fi
if [ -e "$dest" ] || [ -L "$dest" ]; then
  [ -d "$dest" ] && [ ! -L "$dest" ] && entries="$(ls -Aq "$dest")" && [ -z "$entries" ] || {
    echo "$dest: Choose another installation folder." >&2
    exit 1
  }
fi
curl -fL --connect-timeout 20 --retry 5 --retry-delay 2 -C - \
  -o "$HOME/grokbot-rednote-main.zip" \
  https://github.com/HongtianChan/Grokbot-RedNote/archive/refs/heads/main.zip
unzip -t "$HOME/grokbot-rednote-main.zip"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
unzip -q "$HOME/grokbot-rednote-main.zip" -d "$work"
rmdir "$dest" 2>/dev/null || [ ! -e "$dest" ]
mv "$work/Grokbot-RedNote-main" "$dest"
cd "$dest" && ./install.sh
)
```

From a checkout you already have, `./fetch.sh` does the same thing. If Grok Bot asks to run the command on this computer, allow it once. The install cannot finish until that confirmation is accepted. It can be turned off later in Grok Bot's settings.

## install.sh

Run `./install.sh` from the project root. It checks Python and removes a leftover LaunchAgent if one was installed. It does not leave a service running. The service starts when the app or a search calls it, and exits about 5 minutes after the last search. Quitting Grok Bot stops it too. A sign-in window keeps it up until that window is closed, or for 15 minutes if it is left open. A note window keeps it up, including after Grok Bot quits, until that window is closed. Its browser quits when the search finishes. A note the user is reading stays open. A Xiaohongshu sign-in window stays on screen so it can be closed. Closing that window also quits the dedicated browser process. The sign-in stays in its own profile. The local service address, while it is running, is `http://127.0.0.1:18765`.

## start-service.sh

Run `./start-service.sh` from the project root to start `/usr/bin/python3 src/grokbot_rednote.py --service` in the foreground. It exits on its own when idle. Do not run it again while that process is still up, or it will fail because the port is already in use.

## install.ps1

On Windows, run this from the project root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1
```

It checks Python and removes a leftover logon task named `Grokbot-RedNote` if one was registered. It does not leave a service running. Start `py -3 src/grokbot_rednote.py --service` when you want a search; it exits when idle. The log is `%TEMP%\grokbot-rednote-service.log`.

Searches stay off-screen. If Xiaohongshu asks for sign-in, that Chrome or Edge window comes on-screen. Later searches reuse the sign-in. Your everyday browser can stay open.

A search opens a small desktop pet: no border, a transparent background, and always in front. Drag the character to move it. Right-click and choose 关闭, or press Esc, to close it and stop the service. `windows\start-pet.cmd` opens the same pet on its own. The first launch downloads the WebView2 host libraries. If the pet cannot start, install the [WebView2 runtime](https://go.microsoft.com/fwlink/p/?LinkId=2124703) and check `%TEMP%\grokbot-rednote-pet.log`.

## start-service.ps1

Run `.\start-service.ps1` from the project root to start the same service in the foreground. It exits when idle. Do not run it again while that process is still up, or it will fail because the port is already in use.

## Check the service while it is in use

```sh
curl http://127.0.0.1:18765/health
```

A response that includes `"ok": true` means the service is up. No response means it is idle and not running.

## How to use it

Let Grok Bot call the local service. If nothing is listening, start `src/grokbot_rednote.py --service` first; it exits after it has been idle. A request with no specific subject, such as today's hot notes, opens the discover feed and ranks the visible cards by like count. It does not type that sentence into the search box. A named subject still uses search, for example:

```sh
curl 'http://127.0.0.1:18765/search?q=keyword'
```

The default is Xiaohongshu's Most Liked filter. Searches from Grok Bot also include `sort=likes` automatically, so you do not have to ask for that ordering. To use Comprehensive instead, add `sort=comprehensive` or `sort=综合`:

```sh
curl 'http://127.0.0.1:18765/search?q=keyword&sort=comprehensive'
```

On success, it returns note titles and links. To read the signed-in account's own collects or likes, call `GET http://127.0.0.1:18765/library?tab=collects` or `tab=likes`. After sign-in, the service remembers that account's profile link from the page and opens the matching tab. The link stays on this computer. You can also give Grok Bot the repository link and ask it to set this up and call the API for you.

## Codex

For a new local installation, open `dist/codex` in the Codex desktop app and install Grokbot-RedNote from its marketplace. Its catalog points to `./grokbot-rednote` inside that directory. The repository root also has a development marketplace with the same name. If you already registered the root, keep that registration; its `.agents/plugins/marketplace.json` plugin `source.path` now points to `./dist/codex/grokbot-rednote`, so refreshing installs the clean copy. Do not register both.

Run `python3 -B scripts/build_plugins.py` after changing runtime files or documentation. Update the file list there for new dependencies and ship both refreshed distributions with the source. For a new command-line installation, run these commands locally from the repository root.

**macOS**

```sh
codex plugin marketplace add "$PWD/dist/codex" --json
codex plugin add grokbot-rednote@grokbot-rednote --json
```

**Windows PowerShell**

```powershell
codex plugin marketplace add "$($PWD.Path)/dist/codex" --json
codex plugin add grokbot-rednote@grokbot-rednote --json
```

Start a new local Codex session and check that `grokbot-rednote:grokbot-rednote-search` is available. Codex uses a cached copy. After updating the repository, reinstall or refresh the plugin and check again in a new session.

Search still goes to `http://127.0.0.1:18765` on this computer. The ChatGPT website cannot reach that service. A dot can call it only from a task on this computer, after the ChatGPT desktop app is allowed to access the computer. The dot's cloud computer is a different machine.

## WorkBuddy

Grokbot-RedNote is available on WorkBuddy as **bobo Notes (bobo笔记插件)**.

**[Get bobo Notes on WorkBuddy](https://www.workbuddy.cn/share/asset?shareCode=NTIPQsIbmvNNpIuOo9qEWH&sig=f3yp8cGaxwD_l8Uc)**

If the link doesn't work, search for “bobo笔记插件” on WorkBuddy's Skills page and check that the skill ID is `os_68b88a816b326910`. If you have a local build, you can also import `dist/workbuddy/grokbot-rednote-search.zip` manually.

### Getting started

1. Get and enable the skill.
2. Check the [prerequisites](#prerequisites) and allow WorkBuddy to run commands on this computer.
3. Ask WorkBuddy to search Xiaohongshu for rental pitfalls.
4. If a Xiaohongshu sign-in window appears, sign in once.

### Using the source repository

Open this repository in WorkBuddy and enable Grokbot-RedNote. The plugin manifest is in `.workbuddy-plugin/plugin.json` and the skill is in `skills/`.

The service runs locally at `http://127.0.0.1:18765`.

## Claude Code

Claude Code on this same computer reads `.claude-plugin/marketplace.json` and `.claude-plugin/plugin.json`. The skill stays in `skills/`. Add this repository as a marketplace, then install Grokbot-RedNote. Claude on the web cannot reach `http://127.0.0.1:18765`.

## DeepSeek Harness

DeepSeek Harness on this same computer reads `.dsh/skills/grokbot-rednote-search`, which is a link to `skills/grokbot-rednote-search`. Open this repository as the project. If a Windows checkout leaves a text file there instead of a directory, copy `skills/grokbot-rednote-search` into `.dsh/skills/`. DeepSeek on the web cannot reach `http://127.0.0.1:18765`. The skill name is `grokbot-rednote-search`.

## Daily search limit

Running from this repository allows 10 searches per day, resetting at local midnight.

## License

This project is licensed under the [MIT License](LICENSE). The plugin has no extra charge. See [LICENSE](LICENSE) for the full text.
