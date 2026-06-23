---
name: video-digest
description: 轻量「视频转文字总结」能力——只用 yt-dlp 拉字幕（不下视频），再由 Claude 直接总结。支持 YouTube / B站 / 推特(X) 等 yt-dlp 覆盖的站点。当用户贴出视频链接并想要总结/摘要/课代表/省流/提取要点/逐字稿/字幕，或说「总结这个视频」「这视频讲了啥」时触发。
version: 0.1.0
authors:
  - p0pc4rn (+ Claude)
---

# video-digest — 拉字幕 → Claude 总结

核心理念：**字幕是和视频分开存放的独立小文本，几十 KB。** 所以不必下载整片，
只用 `yt-dlp --skip-download` 把字幕文件拉下来清洗成纯文本，总结由 Claude 自己做。

## 何时用
用户给出视频 URL（YouTube / Bilibili / Twitter·X / 及 yt-dlp 支持的 1000+ 站点）
并希望：总结、摘要、省流、课代表、提取要点、要逐字稿/字幕文本。

## 怎么执行（Claude 按此操作）

1. 运行脚本取字幕纯文本：
   ```bash
   python3 ~/.claude/skills/video-digest/scripts/video_subs.py "<视频URL>"
   ```
   - 想指定语言：追加 `--lang zh` 或 `--lang en`（默认中文优先、再英文）。
   - 脚本只下字幕、不下视频；无需 ffmpeg。

2. 读 stdout：
   - 正常 → 形如 `=== META ===`（标题/作者/时长/链接/字数）+ `=== TRANSCRIPT ===` 正文。
     直接基于 TRANSCRIPT 做总结。
   - 开头是 `NO_SUBTITLES` → 该视频没有可用字幕。**不要**擅自去下整片。
     先向用户说明，确认后重跑并加 `--whisper` 走本地转录兜底（见第 4 步）。
   - `ERROR:` → 按提示处理（多半是 yt-dlp 未装、链接无效，或 B 站 412 需 cookie）。

4. Whisper 兜底（无字幕时，用户确认后）：
   ```bash
   python3 ~/.claude/skills/video-digest/scripts/video_subs.py "<URL>" --whisper
   ```
   - 只下**音频**（非整片）→ ffmpeg 转 16k wav → 本地 whisper.cpp（Metal 加速）转录。
   - 后端：whisper-cli + 模型 `models/ggml-large-v3-turbo-q5_0.bin`（已随 skill 备好）。
   - 长视频（如 ~1 小时）转录约几分钟，**建议放后台跑**，完成后再总结。
   - 快速验证质量/速度可加 `--clip 120`（只转前 120 秒）。
   - 中文 ASR 可能有同音字错误（如「大纲」→「大高」），总结时按上下文纠正，
     并在结尾提示「转录自动生成，可能有识别误差」。

3. 总结输出建议结构（除非用户另有要求）：
   - 一句话概括
   - 核心要点（分条，必要时带大致时间点/段落）
   - 关键结论 / 金句
   - 末尾附：标题 · 作者 · 时长 · 字幕来源(人工/自动)，便于用户判断可信度。

## 平台命中率（如实告知用户）
- YouTube：人工或自动字幕几乎都有，命中率最高。
- Bilibili：B 站对无 cookie 请求返回 412，脚本已**默认自动带 Chrome cookie**绕过；
  能否拿到字幕仍取决于 UP 是否开了 CC/AI 字幕，没有就落到 `--whisper`。
  （Safari cookie 受 macOS TCC 限制，需给终端「完全磁盘访问」才可用。）
- 推特/X：多数无字幕，经常落到 `NO_SUBTITLES`，走 `--whisper` 兜底。

## 边界
- 本 skill 只取字幕文本 + 让 Claude 总结，**不下载、不保存视频/音频文件**。
- 需要下载媒体本体或对无字幕视频转录，属于另一条（更重的）路径，不在本 skill 默认范围。
- 字幕来自自动 ASR 时可能有识别错误，总结时酌情判断、必要时提示用户。
