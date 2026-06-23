#!/usr/bin/env bash
# video-digest 一键安装：装依赖 + 下 Whisper 模型。
# 已在 macOS (Apple Silicon) 验证；Linux 见 README「其它平台」。
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODEL_DIR="$SKILL_DIR/models"
MODEL_FILE="$MODEL_DIR/ggml-large-v3-turbo-q5_0.bin"
MODEL_URL="https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin"

echo "==> video-digest 安装开始"

# 1. 依赖
if command -v brew >/dev/null 2>&1; then
  echo "==> 用 Homebrew 安装 yt-dlp / ffmpeg / whisper-cpp"
  brew install yt-dlp ffmpeg whisper-cpp
else
  echo "!! 未检测到 Homebrew。请手动安装：yt-dlp、ffmpeg、whisper-cpp（提供 whisper-cli）。"
  echo "   macOS 装 brew: https://brew.sh"
  echo "   Linux: pipx install yt-dlp; apt install ffmpeg; 自行编译 whisper.cpp"
fi

# 2. 校验关键命令
echo "==> 校验命令"
for c in yt-dlp ffmpeg; do
  command -v "$c" >/dev/null 2>&1 && echo "   ok: $c" || echo "   缺失: $c（字幕路径需 yt-dlp；Whisper 需 ffmpeg）"
done
command -v whisper-cli >/dev/null 2>&1 && echo "   ok: whisper-cli" || echo "   缺失: whisper-cli（仅 Whisper 兜底需要）"

# 3. 模型
mkdir -p "$MODEL_DIR"
if [ -f "$MODEL_FILE" ]; then
  echo "==> 模型已存在，跳过下载：$MODEL_FILE"
else
  echo "==> 下载 Whisper 模型（large-v3-turbo-q5_0，约 547MB）"
  curl -L --fail -o "$MODEL_FILE" "$MODEL_URL"
fi

echo "==> 完成。"
echo "   测试：python3 \"$SKILL_DIR/scripts/video_subs.py\" \"https://www.youtube.com/watch?v=dQw4w9WgXcQ\""
echo "   在 Claude Code 里直接说「总结这个视频：<链接>」即可触发。"
