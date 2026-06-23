# video-digest

> 轻量「视频转文字总结」能力 for **Claude Code** —— 贴个链接，自动取字幕/转录，由 Claude 出总结。**不下整片**。

支持 YouTube / Bilibili / 抖音 Douyin / Twitter·X 及 [yt-dlp 覆盖的 1000+ 站点](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md)。

## 它解决什么

想让 Claude Code 总结一个视频，常见做法是把整片下下来——又慢又重。其实**字幕是和视频分开存放的独立小文本**（几十 KB）。本 skill 只取文本：

```
视频URL
 ├─ 有字幕 → yt-dlp 只拉字幕文件（不碰视频流）──┐
 └─ 无字幕 → 只下音频 → ffmpeg → 本地 Whisper 转录 ─┤
                                                  └→ 纯文本 → Claude 总结
```

- **有字幕**（YouTube/B站多数）= 真·零媒体下载，秒级。
- **无字幕**（抖音/推特/部分 B站）= 只下**音频**（非整片）走本地 Whisper，慢一点但仍轻。
- **总结由 Claude 完成**，skill 只负责把文本喂进来。

## 平台命中率

| 平台 | 字幕 | 说明 |
|---|---|---|
| YouTube | 多数有（人工/自动） | 命中率最高，走字幕路径 |
| Bilibili | 看 UP 是否开 CC/AI 字幕 | 需浏览器 cookie 过风控（见下）；无字幕落 Whisper |
| 抖音 Douyin | 基本无 | 走 Whisper，短视频很快 |
| Twitter·X | 多数无 | 走 Whisper |

## 安装

**前置依赖**：`yt-dlp`（字幕路径必需）、`ffmpeg` + `whisper-cpp`（提供 `whisper-cli`，仅 Whisper 兜底需要）。

### 一键（macOS / Homebrew）

```bash
git clone https://github.com/<你的用户名>/video-digest ~/.claude/skills/video-digest
bash ~/.claude/skills/video-digest/install.sh
```

`install.sh` 会用 brew 装好依赖，并下载 Whisper 模型（`large-v3-turbo-q5_0`，约 547MB，不进 git）。

### 手动

```bash
brew install yt-dlp ffmpeg whisper-cpp
mkdir -p ~/.claude/skills/video-digest/models
curl -L -o ~/.claude/skills/video-digest/models/ggml-large-v3-turbo-q5_0.bin \
  https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin
```

> 只用字幕、不需要给无字幕视频转录的话，**装个 yt-dlp 就够了**，模型和 ffmpeg/whisper 可省。

## 使用

装好后在 Claude Code 里：

- **自然语言**（推荐）：`总结这个视频：<链接>` / `这视频讲了啥：<链接>` —— 自动触发 skill。
- **直接命令**：

```bash
# 字幕路径（默认，最轻）
python3 ~/.claude/skills/video-digest/scripts/video_subs.py "<URL>"

# 无字幕 → Whisper 兜底
python3 ~/.claude/skills/video-digest/scripts/video_subs.py "<URL>" --whisper

# 只转前 120 秒（快速验证质量/速度）
python3 ~/.claude/skills/video-digest/scripts/video_subs.py "<URL>" --whisper --clip 120
```

输出为 `=== META ===`（标题/作者/时长/链接/字数）+ `=== TRANSCRIPT ===` 正文；无字幕时输出 `NO_SUBTITLES`。

### 参数 / 环境变量

| 参数 | 说明 |
|---|---|
| `--lang zh\|en` | 字幕优先语言（默认中文优先、再英文） |
| `--whisper` | 强制走本地音频转录 |
| `--clip N` | 只转前 N 秒 |
| `--model PATH` | 指定 Whisper 模型 |
| `--cookies-from-browser X` | 借哪个浏览器的 cookie（chrome/safari/firefox/edge…） |
| `VIDEO_DIGEST_MODEL` | 环境变量：覆盖模型路径 |
| `VIDEO_DIGEST_COOKIES` | 环境变量：B站默认借 cookie 的浏览器（默认 chrome） |

## 平台注意事项

- **Bilibili 412 风控**：B站对无 cookie 请求返回 412。脚本对 `bilibili.com` **默认自动带 Chrome cookie**。用别的浏览器：`VIDEO_DIGEST_COOKIES=firefox`。Safari 受 macOS TCC 限制，需给终端开「完全磁盘访问」。
- **下载截断**：B站等 CDN 偶发超时会损坏音频（元数据写着完整时长、实际只解出一部分）。脚本已用「最低码率 + 无限重试」规避，并在转出 wav 明显短于视频时长时 `WARNING`。遇到就重跑一次。
- **Whisper 重复死循环**：带 BGM/空白段的视频，转录可能出现 `啊啊啊…`/`状态状态…` 之类循环。脚本默认用 **beam search (`-bs 5`) + 熵阈值回退** 抑制，绝大多数情况已消除；偶有片尾残留不影响理解。

## 复用 / 跨平台

这是个标准 **Claude Code skill**（`SKILL.md` + 脚本），克隆到 `~/.claude/skills/` 下即可被任意 Claude Code 复用。

- **macOS（已验证，Apple Silicon）**：Whisper 自动走 Metal，最快。
- **Linux**：yt-dlp/ffmpeg 用包管理器装；whisper.cpp 自行编译（CPU 或 CUDA），把 `whisper-cli` 放进 PATH。脚本逻辑不变。
- **Windows**：建议 WSL，同 Linux。

模型不随仓库分发（体积），靠 `install.sh` 或手动下载。

## 目录结构

```
video-digest/
├── SKILL.md                    # Claude Code skill 定义（触发规则 + 执行指引）
├── scripts/video_subs.py       # 取字幕 / Whisper 转录主脚本（纯标准库）
├── models/                     # Whisper 模型（gitignore，install.sh 下载）
├── install.sh                  # 一键装依赖 + 下模型
├── README.md
└── LICENSE
```

## 边界

只取文本 + 让 Claude 总结，**不下载、不保存视频/音频文件**（转录用的临时音频用完即删）。Whisper 转录来自 ASR，可能有同音字/识别误差，重要内容请以原视频为准。

## License

MIT
