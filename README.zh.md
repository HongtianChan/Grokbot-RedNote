[English](README.md) | 中文

![Grokbot-RedNote](assets/happy.png)

# Grokbot-RedNote

**嘿人类，这不是给你用的。**

**针对 Grok Bot 的插件：在已登录账号的浏览器中执行小红书搜索，获取相关标题及链接，随后发回和 Grok Bot 的聊天内。**

使用 WorkBuddy？[直接获取 bobo笔记插件](#workbuddy)

|                                                              |                                       |
| ------------------------------------------------------------ | ------------------------------------- |
| ![小红书：Drunk](assets/xiaohongshu.jpg) **小红书** Drunk 955473847 | ![赞赏码](assets/zanshang.jpg) **请我喝杯奶茶？** |

目前还在开发状态，如有bug欢迎小红书私信，想只夸夸我也不是不可以啦～ -v-

macOS 与 Windows · 开发中

> [!IMPORTANT]
> 这是一个**非官方**工具，开源（干活不易求打赏-v-）。搜索使用单独的 Chrome 或 Edge 配置，屏幕上不会打开浏览器窗口。macOS 上搜索时会打开伴侣窗口。Windows 上会打开一只无边框桌宠。只有小红书要求登录时，那个浏览器窗口才会出现。与小红书、xAI 均无合作、授权。

## 说明

本工具不支持、也不鼓励抓取小红书，使用上遵守小红书用户协议。Grok Bot 能看到小红书上的内容，是因为用户自己要求它去看；插件不会自行抓取这些内容，也不会对外分发。插件只在本机保留浏览器登录会话，方便使用用户自己已经登录的浏览器。

## 它是什么

Grokbot-RedNote 是给 Grok Bot 用的插件。它在已登录账号的浏览器里执行小红书搜索，获取标题和链接，再发回和 Grok Bot 的聊天。只搜一次，默认按最多点赞，只取第一屏，搜到多少条就返回多少条，然后停止。不打开笔记，不翻页，也不做筛选或需求判断。macOS 和 Windows 各用各的本机服务，不共享文件，也不共享浏览器配置。

公开仓库每天 10 次。

## 常见问题

### 账号会被封禁吗？

我既是开发者，也是这个插件的用户。我最不希望用了它然后账号被处理，这点我比大家都担心。登录留在这台电脑单独的浏览器配置里，访问从这台电脑的网络出去。窗口只在小红书要求登录时出现。在那个窗口里登一次，之后的搜索沿用这次登录。小红书仍可能再次要求登录。登录不会发到作者的服务器，作者也没有自己的服务器。搜索会发给小红书，和你自己在浏览器里搜索一样。

这是非官方插件。小红书协议不允许未经其授权的第三方插件登录或使用平台。目前与小红书、xAI 均无合作、授权。我正在努力尝试和官方合作，大家的账号安全放在第一位。被处理的风险很小，但不能排除。公开版本每天 10 次，甚至应该更低，用来防止滥用。次数在当地时间零点重置。

### 一次能读到什么？

一次发现页，或一次搜索。按页面顺序读取首屏内完整或部分可见的卡片，再按需按赞数排序。聊天里先显示来源或搜索词和首屏条数，再按返回顺序逐条列出「可点击标题 · 作者 · 赞数」。赞数保留卡片原文，缺失项显示为「—」。只识别出部分笔记时，列表上方会提示。读取失败和首屏为空会分别说明。不下载视频和图，不把正文和评论读回聊天。

### 发现页和搜索怎么选？

没有具体主题时打开发现页，按卡片上的赞数排序，不会把「今日热点」打进搜索框。给了主题才搜一次，默认最多点赞。服务只在本机 `127.0.0.1`。

### 为什么分享链接里能看到正文？

`xhslink.cn` 会跳到那篇笔记的网页，地址里带着这次分享的 `xsec_token`。页面上能看到正文、视频和已经加载出来的评论。插件不把这些抽回聊天。页面上已经播出来的画面由 Bot 自己看，插件不下载视频文件。不带这张分享票据、直接拼一个笔记地址，网页经常停在登录或空白页。

### 和 computer use 有什么不同？

Computer use 是 Bot 在云电脑上自己点页面，一屏一屏看，能点进正文和评论，数字靠认图。这样发挥不了 agent 的作用。如果是这样，还不如自己刷小红书。这个插件是一次调用，拿回那一屏卡片上的字段。

### 为什么不使用云电脑或 MCP？

一个账号下的 Grok Bot 共用一台云电脑，小红书登录也共用。访问默认从那批共用的云端地址出去，有的网站会拦这类地址。官方商店没有小红书的连接器。这个插件把登录和读取留在你这台电脑上。

## 隐私

在 macOS 上，搜索在你这台 Mac 上完成。本机服务只监听 `127.0.0.1`。它使用 `~/Library/Application Support/Grokbot-RedNote` 里单独的 Chrome 或 Edge 配置，浏览器保持隐藏。日常使用的浏览器不会被读取，也不会被带到前面。伴侣窗口留在前面。这次搜索会发给小红书，和你自己在浏览器里搜索一样。搜索词、笔记标题和链接不会发到作者的服务器。服务日志只记路径，例如 `GET /search`，不记搜索词。每日次数记在本机。这里没有账号系统。

在 Windows 上，同一个服务只监听 `127.0.0.1`。现在的 Chrome 和 Edge 不会在日常配置上打开调试端口，所以服务会使用放在 `%LOCALAPPDATA%\Grokbot-RedNote` 的单独配置，并把窗口留在屏幕外。服务开着时，一只无边框桌宠会浮在桌面上。它不会读取日常使用的浏览器。小红书要求登录时，窗口才会出现。日常使用的浏览器配置不会被读取。搜索词、笔记标题和链接不会发到作者的服务器。服务日志只记路径，例如 `GET /search`，不记搜索词。每日次数记在这台电脑上。

## 商店审核

审核需要本机服务已经在跑，并且在插件自己的浏览器里登录过一次小红书。

1. 在 Grok Bot 里从本仓库安装插件，并在这台电脑上运行服务。
2. 若服务把 Chrome 或 Edge 窗口带到屏幕上，登录一次。之后的搜索保持隐藏，并沿用这次登录。
3. 对 Bot 说一个搜索词，例如：一个人在家自拍补光。
4. 成功时，回复里是这一次搜索第一屏拿到的标题和链接，并且没有第二次搜索。

作者：Hongtian Chan / Drunk [chenhongtian.com](https://chenhongtian.com/)。

## 环境要求

### macOS

- 系统自带的 `/usr/bin/python3`，版本 3.9 或更高，无需 `pip install`。搜索服务本身只需要这个版本的 Python
- 下载 zip 需要 `curl`。`install.sh` 检查 Python 版本并移除旧版 LaunchAgent。
- 随附的 macOS 伴侣应用仅支持 Apple Silicon（arm64）。
- Google Chrome 或 Microsoft Edge。服务使用单独的隐藏配置。若窗口出现在屏幕上，优先登录 [小红书国内站](https://www.xiaohongshu.com/)。这份配置里如果只有国际站登录，则沿用 [rednote.com](https://www.rednote.com/)。日常使用的浏览器可以继续开着。

若缺少 `/usr/bin/python3`，运行 `./install.sh` 时脚本会提示安装 macOS Command Line Tools（`xcode-select --install`）。

### Windows

- 从 [python.org](https://www.python.org/downloads/windows/) 安装 Python 3.9 或更高版本，并勾选 py launcher。无需 `pip install`。Windows 不自带 Python。
- Google Chrome 或 Microsoft Edge。服务使用单独的配置。若窗口出现在屏幕上，优先登录 [小红书国内站](https://www.xiaohongshu.com/)。这份配置里如果只有国际站登录，则沿用 [rednote.com](https://www.rednote.com/)。
- PowerShell 5.1。Windows 10 和 Windows 11 已经自带。
- WebView2 运行库。现在的 Windows 11 和 Edge 已经带了。第一次搜索会把宿主库下载到 `%LOCALAPPDATA%\Grokbot-RedNote`。无需 `pip install`。

## 克隆

```sh
git clone https://github.com/HongtianChan/Grokbot-RedNote.git
cd Grokbot-RedNote
```

网络波动时不要反复 `git clone`。下到一半的目录没有 `install.sh`。改下这一个 zip。下载中断后可以续传。请使用新目录或空目录。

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
    echo "$dest: 请选择其他安装目录。" >&2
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

已经有一份仓库时，运行 `./fetch.sh` 做同样的事。Grok Bot 要在这台电脑上执行命令时，会先弹出确认。允许这一次，安装才会继续。之后可以在 Grok Bot 的设置里关掉。

## install.sh

在项目根目录运行 `./install.sh`。它会检查 Python，并卸掉以前装过的 LaunchAgent。它不会把服务留在后台。打开应用或发起搜索时服务才会启动，最后一次搜索约 5 分钟后退出。退出 Grok Bot 时，这个服务也会结束。登录窗口还开着时服务会留着，直到窗口关掉；窗口放着超过 15 分钟没人登录，服务也会退出。笔记窗口开着时服务会留着，退出 Grok Bot 也不会关，直到这个窗口关掉。搜索结束时会关掉它自己的浏览器。正在看的笔记会留在屏幕上。小红书要求登录时，登录窗口会留在屏幕上，可以直接关闭。窗口关掉之后，那只专用浏览器进程也会退出，登录留在它自己的配置里。服务在运行时的地址是 `http://127.0.0.1:18765`。

## start-service.sh

在项目根目录运行 `./start-service.sh`，会在前台执行 `/usr/bin/python3 src/grokbot_rednote.py --service`。空闲后它会自己退出。进程还在时不要再启动一次，否则会因端口被占用而失败。

## install.ps1

在 Windows 上，于项目根目录运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1
```

它会检查 Python，并卸掉以前登记过的登录任务 `Grokbot-RedNote`。它不会把服务留在后台。需要搜索时再运行 `py -3 src/grokbot_rednote.py --service`，空闲后会自己退出。日志在 `%TEMP%\grokbot-rednote-service.log`。

搜索留在屏幕外。若小红书要求登录，属于本程序的 Chrome 或 Edge 窗口会出现。之后的搜索会沿用这次登录。日常使用的浏览器可以继续开着。

搜索时会打开一只小桌宠：没有边框，背景透明，一直浮在最前。拖动角色就能移动。右键选「关闭」，或按 Esc，会关掉桌宠并停掉服务。`windows\start-pet.cmd` 可以单独打开同一只桌宠。第一次启动会下载 WebView2 宿主库。如果打不开，安装 [WebView2 运行库](https://go.microsoft.com/fwlink/p/?LinkId=2124703)，并查看 `%TEMP%\grokbot-rednote-pet.log`。

## start-service.ps1

在项目根目录运行 `.\start-service.ps1`，会在前台启动同一个服务。空闲后它会自己退出。进程还在时不要再启动一次，否则会因端口被占用而失败。

## 使用中确认服务

```sh
curl http://127.0.0.1:18765/health
```

返回里带 `"ok": true` 表示服务正在运行。没有响应表示它处于空闲，没有在跑。

## 如何使用

让 Grok Bot 调用本地服务。如果没有进程在听，先启动 `src/grokbot_rednote.py --service`；空闲后它会退出。没有具体主题的请求，例如今日热点，会打开发现页，并按卡片上的赞数排序，不会把这句话打进搜索框。有明确主题时才搜索，例如：

```sh
curl -G 'http://127.0.0.1:18765/search' --data-urlencode 'q=关键词'
```

默认会使用小红书网页的「最多点赞」筛选。Grok Bot 发起的搜索也会自动带上 `sort=likes`，不必再额外说明。若要改回「综合」顺序，加上 `sort=comprehensive` 或 `sort=综合`：

```sh
curl -G 'http://127.0.0.1:18765/search' --data-urlencode 'q=关键词' --data-urlencode 'sort=comprehensive'
```

成功时会返回笔记的标题和链接。想看自己的收藏或点赞时，调用 `GET http://127.0.0.1:18765/library?tab=collects` 或 `tab=likes`。服务会在登录后从页面上记住当前账号的主页，再打开对应标签。这个地址只留在这台电脑上。也可以把仓库链接交给 Grok Bot，让它帮你配置并调用。

## Codex

从源码安装前，先在仓库根目录运行 `python3 scripts/build_plugins.py`（Windows 用 `py -3 scripts/build_plugins.py`）。脚本会在本地生成 `dist/`。更新源码后，请重新构建，再刷新或重装插件。

用 Codex 桌面版打开 `dist/codex`，从该目录的市场安装 Grokbot-RedNote。如果已登记仓库根目录的开发市场，构建后直接刷新即可。它指向 `./dist/codex/grokbot-rednote`，无需重复登记。

首次通过命令行安装时，在仓库根目录运行以下命令。

**macOS**

```sh
python3 scripts/build_plugins.py
codex plugin marketplace add "$PWD/dist/codex" --json
codex plugin add grokbot-rednote@grokbot-rednote --json
```

**Windows PowerShell**

```powershell
py -3 scripts/build_plugins.py
codex plugin marketplace add "$($PWD.Path)/dist/codex" --json
codex plugin add grokbot-rednote@grokbot-rednote --json
```

安装后新建一个本地 Codex 会话，确认可以使用 `grokbot-rednote:grokbot-rednote-search`。Codex 使用插件的缓存副本，更新仓库后请重新安装或刷新插件，再新建会话检查。

搜索还是这台电脑上的 `http://127.0.0.1:18765`。ChatGPT 网页版访问不到这个服务。Dot 只有在 ChatGPT 桌面版被允许访问这台电脑、并且任务就跑在这台电脑上时才能调用。Dot 的云电脑是另一台机器。

## WorkBuddy

Grokbot-RedNote 在 WorkBuddy 上以「bobo笔记插件」发布。

**[在 WorkBuddy 中获取 bobo笔记插件](https://www.workbuddy.cn/share/asset?shareCode=NTIPQsIbmvNNpIuOo9qEWH&sig=f3yp8cGaxwD_l8Uc)**

如果链接失效，可在 WorkBuddy 的技能页搜索「bobo笔记插件」，核对技能 ID 是否为 `os_68b88a816b326910`。

如需手动导入 ZIP，在仓库根目录运行 `python3 scripts/build_plugins.py`（Windows 用 `py -3 scripts/build_plugins.py`），然后导入本地生成的 `dist/workbuddy/grokbot-rednote-search.zip`。

### 开始使用

1. 获取并启用技能。
2. 确认电脑满足[环境要求](#环境要求)，并允许 WorkBuddy 执行本机命令。
3. 对 WorkBuddy 说「帮我在小红书搜一下租房避坑」。
4. 如果弹出小红书登录窗口，完成一次登录即可。

### 从源码使用

用 WorkBuddy 打开本仓库，并启用 Grokbot-RedNote。插件清单位于 `.workbuddy-plugin/plugin.json`，技能位于 `skills/`。

服务运行在本机的 `http://127.0.0.1:18765`。

## Claude Code

装在同一台电脑上的 Claude Code 读 `.claude-plugin/marketplace.json` 和 `.claude-plugin/plugin.json`。技能仍是 `skills/`。把这个仓库加为市场，再安装 Grokbot-RedNote。Claude 网页版访问不到 `http://127.0.0.1:18765`。

## DeepSeek Harness

装在同一台电脑上的 DeepSeek Harness 读 `.dsh/skills/grokbot-rednote-search`，这是指向 `skills/grokbot-rednote-search` 的链接。把这个仓库当作项目打开。Windows 上如果检出后这里是一个文本文件而不是目录，把 `skills/grokbot-rednote-search` 复制到 `.dsh/skills/`。DeepSeek 网页版访问不到 `http://127.0.0.1:18765`。技能名称是 `grokbot-rednote-search`。

## 每日搜索次数

从本仓库运行时，默认每天可搜索 10 次，在当地时间零点重置。

## 许可证

本项目采用 [MIT License](LICENSE)。插件不另外收费。完整文本见 [LICENSE](LICENSE)。
