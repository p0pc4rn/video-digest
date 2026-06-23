#!/usr/bin/env python3
"""
video_subs.py — 取视频文本供 LLM 总结：优先拉字幕（不下视频）；无字幕时可走 Whisper 兜底。

用法:
    python3 video_subs.py <视频URL> [--lang zh|en] [--whisper] [--clip N]
                          [--model PATH] [--cookies-from-browser chrome|safari|...]

字幕路径（默认，最轻）:
    1. 用 yt-dlp 取元数据 + 可用字幕清单（--skip-download，不碰视频流）。
    2. 按优先级挑语言：人工字幕 > 自动字幕；中文 > 英文 > 其它。
    3. 只下载选中的那一个 .vtt 字幕文件（几十 KB），清洗成纯文本。
    无字幕时打印 NO_SUBTITLES，退出码 0（提示可加 --whisper）。

Whisper 兜底（--whisper，无字幕时用）:
    只下音频 → ffmpeg 转 16k 单声道 wav → 本地 whisper.cpp（beam search）转录。
    --clip N 只转前 N 秒（快速验证）。

环境变量:
    VIDEO_DIGEST_MODEL    覆盖 whisper 模型路径
    VIDEO_DIGEST_COOKIES  B 站借 cookie 的默认浏览器（默认 chrome）

依赖: yt-dlp（字幕路径必需）；ffmpeg + whisper-cli + 模型（仅 --whisper 需要）。
"""
import sys
import os
import re
import json
import glob
import shutil
import tempfile
import subprocess

# 语言优先级：中文各变体在前，英文其次
LANG_PRIORITY = [
    "zh-Hans", "zh-CN", "zh", "zh-Hant", "zh-HK", "zh-TW",
    "en", "en-US", "en-GB", "en-orig",
]


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def pick_lang(available, prefer=None):
    """从可用语言 dict 里按优先级挑一个 key。prefer 命中则最高优先。"""
    keys = list(available.keys())
    if not keys:
        return None
    if prefer:
        for k in keys:
            if k == prefer or k.startswith(prefer):
                return k
    for want in LANG_PRIORITY:
        for k in keys:
            if k == want or k.startswith(want):
                return k
    return keys[0]


def clean_subs(path):
    """把 VTT/SRT 清洗成纯文本：去头、去时间轴、去 inline 标签、去连续重复行。"""
    with open(path, encoding="utf-8", errors="ignore") as f:
        raw = f.read().splitlines()
    out = []
    for ln in raw:
        ln = ln.strip()
        if not ln:
            continue
        if ln == "WEBVTT" or ln.startswith(("Kind:", "Language:", "NOTE")):
            continue
        if "-->" in ln:
            continue
        if re.fullmatch(r"\d+", ln):  # SRT 序号
            continue
        ln = re.sub(r"<[^>]+>", "", ln)        # VTT inline 标签 <00:00:00.480><c>
        ln = re.sub(r"\{\\[^}]*\}", "", ln)    # 罕见样式标签
        ln = ln.strip()
        if not ln:
            continue
        if out and out[-1] == ln:              # 连续完全重复（YouTube 自动字幕常见）
            continue
        out.append(ln)
    return "\n".join(out)


# 模型路径：可用环境变量 VIDEO_DIGEST_MODEL 覆盖；默认在 skill 的 models/ 下。
DEFAULT_MODEL = os.environ.get("VIDEO_DIGEST_MODEL") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "..", "models", "ggml-large-v3-turbo-q5_0.bin",
)


def media_duration(path):
    """ffprobe 取媒体真实可解码时长（秒），失败返回 None。"""
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", path])
    try:
        return float(r.stdout.strip())
    except (ValueError, AttributeError):
        return None


def whisper_transcribe(url, cookie_args, clip_seconds=0, model=None, lang="zh",
                       expected_dur=None):
    """无字幕兜底：只下音频 → ffmpeg 转 16k 单声道 wav → whisper.cpp 转录。
    返回纯文本；失败返回 None 并打印原因到 stderr。clip_seconds>0 时只转前 N 秒（用于快速验证）。
    expected_dur：视频应有时长（秒），用于校验音频是否被网络截断。"""
    model = model or DEFAULT_MODEL
    if not shutil.which("whisper-cli"):
        print("ERROR: 未找到 whisper-cli，请先 `brew install whisper-cpp`。", file=sys.stderr)
        return None
    if not shutil.which("ffmpeg"):
        print("ERROR: 未找到 ffmpeg，请先 `brew install ffmpeg`。", file=sys.stderr)
        return None
    if not os.path.exists(model):
        print(f"ERROR: 未找到模型 {model}。", file=sys.stderr)
        return None

    workdir = tempfile.mkdtemp(prefix="vwh_")
    try:
        # 1. 只下音频。转录用最低码率即可（-S +abr），文件小、抗超时；
        #    无限重试 + 超时设置，避免 B 站等 CDN 中途超时导致文件损坏截断。
        print("… 下载音频中（不下视频本体，选最低码率）", file=sys.stderr)
        dl = run(["yt-dlp", "-f", "bestaudio/best", "-S", "+abr,+size",
                  "--retries", "infinite", "--fragment-retries", "infinite",
                  "--socket-timeout", "30", "--no-warnings", *cookie_args,
                  "-o", os.path.join(workdir, "a.%(ext)s"), url])
        auds = [f for f in glob.glob(os.path.join(workdir, "a.*"))]
        if not auds:
            print("ERROR: 音频下载失败：\n" + (dl.stderr or "").strip()[:600], file=sys.stderr)
            return None
        audio = auds[0]

        # 2. 转 16k 单声道 wav（whisper.cpp 要求）；clip 则只取前 N 秒
        wav = os.path.join(workdir, "a16k.wav")
        ff = ["ffmpeg", "-y", "-i", audio]
        if clip_seconds and clip_seconds > 0:
            ff += ["-t", str(clip_seconds)]
        ff += ["-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", wav]
        r = run(ff)
        if not os.path.exists(wav):
            print("ERROR: ffmpeg 转码失败：\n" + (r.stderr or "").strip()[:600], file=sys.stderr)
            return None

        # 2.5 时长校验：非 clip 模式下，wav 明显短于视频时长 = 音频被网络截断/坏包
        if not clip_seconds and expected_dur:
            wav_dur = media_duration(wav)
            if wav_dur and wav_dur < expected_dur * 0.9:
                print(f"WARNING: 音频疑似被截断——视频 {int(expected_dur)}s，"
                      f"实际可解码仅 {int(wav_dur)}s（约 {wav_dur/expected_dur:.0%}）。"
                      "多为 CDN 下载损坏，建议重跑一次。转录将只覆盖已解码部分。",
                      file=sys.stderr)

        # 3. whisper.cpp 转录；-nt 去时间轴，-np 静默，输出到 .txt
        # （Apple Silicon 自动走 Metal；其它平台 CPU/CUDA）
        outbase = os.path.join(workdir, "out")
        print("… 本地转录中（whisper.cpp）", file=sys.stderr)
        # -bs 5 beam search：比默认贪心解码更稳，显著抑制带 BGM/空白段的重复死循环。
        # -et 2.8 提高熵阈值，触发温度回退以跳出循环。
        w = run(["whisper-cli", "-m", model, "-f", wav, "-l", lang,
                 "-bs", "5", "-et", "2.8",
                 "-nt", "-np", "-otxt", "-of", outbase])
        txt_path = outbase + ".txt"
        if not os.path.exists(txt_path):
            print("ERROR: whisper 转录失败：\n" + (w.stderr or w.stdout or "").strip()[:600],
                  file=sys.stderr)
            return None
        with open(txt_path, encoding="utf-8", errors="ignore") as f:
            text = "\n".join(ln.strip() for ln in f if ln.strip())
        return text
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def main():
    if len(sys.argv) < 2:
        print("usage: python3 video_subs.py <URL> [--lang xx]", file=sys.stderr)
        sys.exit(2)
    url = sys.argv[1]
    prefer = None
    if "--lang" in sys.argv:
        i = sys.argv.index("--lang")
        if i + 1 < len(sys.argv):
            prefer = sys.argv[i + 1]

    # cookie 来源：显式 --cookies-from-browser X 优先；
    # B 站默认借浏览器 cookie（其风控对无 cookie 请求返回 412）。
    # 默认浏览器可用环境变量 VIDEO_DIGEST_COOKIES 改（chrome/safari/firefox/edge/...）。
    cookie_browser = os.environ.get("VIDEO_DIGEST_COOKIES", "chrome")
    cookie_args = []
    if "--cookies-from-browser" in sys.argv:
        i = sys.argv.index("--cookies-from-browser")
        if i + 1 < len(sys.argv):
            cookie_args = ["--cookies-from-browser", sys.argv[i + 1]]
    elif "bilibili.com" in url:
        cookie_args = ["--cookies-from-browser", cookie_browser]

    # Whisper 兜底相关
    force_whisper = "--whisper" in sys.argv
    clip_seconds = 0
    if "--clip" in sys.argv:
        i = sys.argv.index("--clip")
        if i + 1 < len(sys.argv):
            clip_seconds = int(sys.argv[i + 1])
    model = None
    if "--model" in sys.argv:
        i = sys.argv.index("--model")
        if i + 1 < len(sys.argv):
            model = sys.argv[i + 1]

    if not shutil.which("yt-dlp"):
        print("ERROR: 未找到 yt-dlp，请先 `brew install yt-dlp`。", file=sys.stderr)
        sys.exit(1)

    # 1. 元数据 + 字幕清单
    meta = run(["yt-dlp", "--skip-download", "--no-warnings",
                *cookie_args, "--dump-single-json", url])
    if meta.returncode != 0 and not cookie_args and "bilibili.com" not in url:
        pass  # 非 B 站且没带 cookie，直接报错
    if meta.returncode != 0:
        hint = ""
        if "412" in (meta.stderr or ""):
            hint = (f"\n提示: B站风控(412)，需访问过 B站的浏览器 cookie。"
                    f"本机已尝试 {cookie_browser}；可改用 `--cookies-from-browser safari`"
                    "，或设环境变量 VIDEO_DIGEST_COOKIES=firefox 等"
                    "（Safari 需给终端开“完全磁盘访问”）。")
        print("ERROR: yt-dlp 取信息失败：\n" + (meta.stderr or "").strip() + hint,
              file=sys.stderr)
        sys.exit(1)
    info = json.loads(meta.stdout)
    title = info.get("title") or "(无标题)"
    uploader = info.get("uploader") or info.get("channel") or "?"
    dur = info.get("duration")
    dur_str = f"{int(dur)//60}分{int(dur)%60}秒" if dur else "?"
    webpage = info.get("webpage_url") or url

    # 强制 Whisper：跳过字幕，直接转录音频
    if force_whisper:
        prefer_lang = prefer if prefer in ("zh", "en") else "zh"
        text = whisper_transcribe(url, cookie_args, clip_seconds, model, prefer_lang,
                                  expected_dur=dur)
        if text is None:
            sys.exit(1)
        wc = len(text.replace("\n", ""))
        clip_note = f"（仅前 {clip_seconds} 秒试转）" if clip_seconds else ""
        print("=== META ===")
        print(f"标题: {title}")
        print(f"作者/UP: {uploader}")
        print(f"时长: {dur_str}")
        print(f"链接: {webpage}")
        print(f"字幕来源: whisper(本地转录){clip_note}  约 {wc} 字")
        print("=== TRANSCRIPT ===")
        print(text)
        return

    subs = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}
    subs = {k: v for k, v in subs.items() if not k.startswith("live_chat")}

    # 2. 挑语言：人工优先，再自动
    source, lang = None, None
    if subs:
        lang = pick_lang(subs, prefer)
        source = "manual"
    if not lang and auto:
        lang = pick_lang(auto, prefer)
        source = "auto"

    if not lang:
        print("NO_SUBTITLES")
        print(f"标题: {title}")
        print(f"可用人工字幕: {sorted(subs.keys()) or '无'}")
        print(f"可用自动字幕: {sorted(auto.keys())[:30] or '无'}")
        print("提示: 该视频无可用字幕。可重跑并加 --whisper 走本地转录兜底"
              "（只下音频、Metal 加速；长视频耗时几分钟）。")
        return

    # 3. 只下选中字幕
    workdir = tempfile.mkdtemp(prefix="vsub_")
    try:
        flag = "--write-subs" if source == "manual" else "--write-auto-subs"
        dl = run(["yt-dlp", "--skip-download", flag,
                  "--sub-langs", lang, "--sub-format", "vtt/srt/best",
                  "--no-warnings", *cookie_args, "-o",
                  os.path.join(workdir, "%(id)s.%(ext)s"), url])
        files = sorted(glob.glob(os.path.join(workdir, "*.vtt")) +
                       glob.glob(os.path.join(workdir, "*.srt")))
        if not files:
            print("NO_SUBTITLES")
            print(f"标题: {title}")
            print(f"选中语言 {lang}（{source}）但下载为空。stderr:\n{(dl.stderr or '').strip()[:500]}")
            print("提示: 可能需要 cookies（如 B 站登录字幕）或走 Whisper 兜底。")
            return
        text = clean_subs(files[0])
        wc = len(text.replace("\n", ""))
        print("=== META ===")
        print(f"标题: {title}")
        print(f"作者/UP: {uploader}")
        print(f"时长: {dur_str}")
        print(f"链接: {webpage}")
        print(f"字幕来源: {source}  语言: {lang}  约 {wc} 字")
        print("=== TRANSCRIPT ===")
        print(text)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    main()
