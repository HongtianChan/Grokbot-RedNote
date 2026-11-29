[English](README.md) | 中文

<div align="center">

<img src="assets/happy.png" width="132" height="132" alt="Grokbot-RedNote">

<h1>Grokbot-RedNote</h1>

<p><strong>嘿人类，这不是给你用的。</strong></p>

<p><strong>针对 Grok Bot 的插件：在已登录账号的浏览器中执行小红书搜索，获取相关标题及链接，随后发回和 Grok Bot 的聊天内。</strong></p>

<table align="center">
<tr>
<td align="center" valign="top" width="512">
<img src="assets/xiaohongshu.jpg" width="240" alt="小红书：Drunk">
<br>
<sub><b>小红书</b><br>Drunk　955473847</sub>
</td>
<td align="center" valign="top" width="512">
<img src="assets/zanshang.jpg" width="240" alt="赞赏码">
<br>
<sub><b>干活不易～请我喝杯奶茶？</b></sub>
</td>
</tr>
</table>

<p>目前还在开发状态，如有bug欢迎小红书私信，想只夸夸我也不是不可以啦～ -v-</p>

<p><sub>仅支持 macOS · 开发中</sub></p>

</div>

> [!IMPORTANT]
> 这是一个**非官方**工具，开源（干活不易求打赏-v-）。它使用你自己 *已登录* 的默认浏览器访问小红书网页，与小红书、xAI 均无合作、授权。

## 它是什么

Grokbot-RedNote 是给 Grok Bot 用的插件。它在已登录账号的浏览器里执行小红书搜索，获取标题和链接，再发回和 Grok Bot 的聊天。在这台 Mac 上只搜一次，默认按最多点赞，只取第一屏，最多 20 条，然后停止。不打开笔记，不翻页，也不做筛选或需求判断。

公开仓库每天 10 次。

## 隐私

搜索在你这台 Mac 上完成。本机服务只监听 `127.0.0.1`。它通过你已经登录的默认浏览器打开小红书网页（Google Chrome、Safari 或 Microsoft Edge），所以这次搜索会发给小红书，和你自己在浏览器里搜索一样。搜索词、笔记标题和链接不会发到作者的服务器。每日次数记在本机。这里没有账号系统。

## 商店审核

审核需要本机服务已经在跑，并且默认浏览器里登录了小红书。

1. 在 Grok Bot 里从本仓库安装插件，并在这台 Mac 上运行服务。
2. 用默认浏览器登录一次小红书网页（Google Chrome、Safari 或 Microsoft Edge）。
3. 对 Bot 说一个搜索词，例如：一个人在家自拍补光。
4. 成功时，回复里最多 20 条笔记的标题和链接，并且没有第二次搜索。

作者：Hongtian Chan / Drunk [chenhongtian.com](https://chenhongtian.com/)。

## 环境要求

- 系统自带的 `/usr/bin/python3`，版本 3.9 或更高，无需 `pip install`。搜索服务本身只需要这个版本的 Python
- `curl`（`install.sh` 用它检查服务是否已启动）
- 先用默认浏览器登录 [小红书网页](https://www.rednote.com/)。支持 Google Chrome、Safari 和 Microsoft Edge。

上面这些是本机服务的要求，它仅支持 macOS。

若缺少 `/usr/bin/python3`，运行 `./install.sh` 时脚本会提示安装 macOS Command Line Tools（`xcode-select --install`）。

## 克隆

```sh
git clone https://github.com/HongtianChan/Grokbot-RedNote.git
cd Grokbot-RedNote
```

## install.sh

在项目根目录运行 `./install.sh`。它会把 `launchd/com.drunk.grokbotrednote.plist` 写入 `~/Library/LaunchAgents/com.drunk.grokbotrednote.plist`（自动填入本机项目路径，无需手动改路径），并启动 `/usr/bin/python3 src/grokbot_rednote.py --service`。若端口 `18765` 上已经有健康的服务在运行，脚本会写入 LaunchAgent 文件但暂不加载，以免启动第二份进程。本地服务地址是 `http://127.0.0.1:18765`。

## start-service.sh

若不想用 LaunchAgent，也可以在项目根目录运行 `./start-service.sh`。它会执行 `/usr/bin/python3 src/grokbot_rednote.py --service`，在前台启动同一个本地服务。不要在服务已经运行时再执行一次（包括刚跑完 `./install.sh` 之后），否则会因端口被占用而失败。

## 确认服务在运行

```sh
curl http://127.0.0.1:18765/health
```

返回里带 `"ok": true` 即表示服务已启动。

## 如何使用

保持服务运行，让 Grok Bot 调用本地搜索接口，例如：

```sh
curl 'http://127.0.0.1:18765/search?q=关键词'
```

默认会使用小红书网页的「最多点赞」筛选。Grok Bot 发起的搜索也会自动带上 `sort=likes`，不必再额外说明。若要改回「综合」顺序，加上 `sort=comprehensive` 或 `sort=综合`：

```sh
curl 'http://127.0.0.1:18765/search?q=关键词&sort=comprehensive'
```

成功时会返回笔记的标题和链接。也可以把仓库链接交给 Grok Bot，让它帮你配置并调用。

## 每日搜索次数

从本仓库运行时，默认每天可搜索 10 次，在当地时间零点重置。

## 许可证

本项目采用 [MIT License](LICENSE)。通过商店安装的插件对用户免费。完整文本见 [LICENSE](LICENSE)。
