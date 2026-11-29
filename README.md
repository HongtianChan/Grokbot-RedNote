English | [中文](README.zh.md)

<div align="center">

<img src="assets/happy.png" width="132" height="132" alt="Grokbot-RedNote">

<h1>Grokbot-RedNote</h1>

<p><strong>Hey human, this is not for you.</strong></p>

<p><strong>A plugin for Grok Bot: search Xiaohongshu in the browser where the account is already signed in, collect the titles and links, and send them back into the Grok Bot chat.</strong></p>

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

<p><sub>macOS only · in development</sub></p>

</div>

> [!IMPORTANT]
> This is an **unofficial** tool, and it is open source (this takes work, tips welcome -v-). It uses the default browser where you are already signed in to open Xiaohongshu, and has no partnership or authorization with Xiaohongshu or xAI.

## What it is

Grokbot-RedNote is a plugin for Grok Bot. It searches Xiaohongshu in the browser where the account is already signed in, collects the titles and links, and sends them back into the Grok Bot chat. On this Mac it runs one search, keeps the first screen, at most 20 most-liked notes, then stops. It does not open notes, turn the page, or judge what the notes mean.

The public repo allows 10 searches a day.

## Privacy

Search runs on your Mac. The local service listens only on `127.0.0.1`. It opens Xiaohongshu in the default browser you are already signed in to (Google Chrome, Safari, or Microsoft Edge), so that search is sent to Xiaohongshu the same way as a search you type yourself. The query, note titles, and links are not sent to the author's server. The daily count stays on this Mac. There is no account system.

## Marketplace review

Review needs the local service and a signed-in default browser.

1. Install the plugin in Grok Bot from this repository, and run the service on this Mac.
2. Sign in to the Xiaohongshu website once in the default browser (Google Chrome, Safari, or Microsoft Edge).
3. Tell the Bot a search, for example: fill light for a selfie at home.
4. A successful reply lists at most 20 note titles and links, and does not search a second time.

Author: Hongtian Chan ([chenhongtian.com](https://chenhongtian.com/), also called Drunk).

## Prerequisites

- System `/usr/bin/python3`, version 3.9 or later; no `pip install` needed. The search service itself only requires this version of Python
- `curl` (`install.sh` uses it to check whether the service is up)
- First sign in to the [Xiaohongshu website](https://www.rednote.com/) in the default browser. Google Chrome, Safari, and Microsoft Edge are supported.

The requirements above are for the local service, which supports macOS only.

If `/usr/bin/python3` is missing, `./install.sh` will tell you to install the macOS Command Line Tools (`xcode-select --install`).

## Clone

```sh
git clone https://github.com/HongtianChan/Grokbot-RedNote.git
cd Grokbot-RedNote
```

## install.sh

Run `./install.sh` from the project root. It writes `launchd/com.drunk.grokbotrednote.plist` to `~/Library/LaunchAgents/com.drunk.grokbotrednote.plist` (filling in this machine's project path, so you do not have to edit paths by hand) and starts `/usr/bin/python3 src/grokbot_rednote.py --service`. If a healthy service is already running on port `18765`, the script writes the LaunchAgent file but does not load it yet, so it will not start a second copy. The local service address is `http://127.0.0.1:18765`.

## start-service.sh

If you do not want a LaunchAgent, you can run `./start-service.sh` from the project root instead. It runs `/usr/bin/python3 src/grokbot_rednote.py --service` and starts the same local service in the foreground. Do not run it again while the service is already running (including right after `./install.sh`), or it will fail because the port is already in use.

## Check that the service is running

```sh
curl http://127.0.0.1:18765/health
```

A response that includes `"ok": true` means the service is up.

## How to use it

Keep the service running, and let Grok Bot call the local search API, for example:

```sh
curl 'http://127.0.0.1:18765/search?q=keyword'
```

The default is Xiaohongshu's Most Liked (最多点赞) filter. Searches from Grok Bot also include `sort=likes` automatically, so you do not have to ask for that ordering. To use Comprehensive (综合) instead, add `sort=comprehensive` or `sort=综合`:

```sh
curl 'http://127.0.0.1:18765/search?q=keyword&sort=comprehensive'
```

On success, it returns note titles and links. You can also give Grok Bot the repository link and ask it to set this up and call the API for you.

## Daily search limit

Running from this repository allows 10 searches per day, resetting at local midnight.

## License

This project is licensed under the [MIT License](LICENSE). The plugin is free to add from the marketplace. See [LICENSE](LICENSE) for the full text.
