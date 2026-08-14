#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
video-to-subtitle — 网络视频下载 / 字幕抓取（基于 yt-dlp）
============================================================

两个子命令：
  subtitles  抓取视频自带 CC / 自动生成字幕，解析为纯文本稿（同时保留 .vtt）
  video      把网页视频下载到本地，供后续本地转写

绝大多数视频站（YouTube / B站 / 抖音等）优先用 subtitles 抓现成字幕，
比语音识别更快更准；抓不到再退回 video 下载 + 本地转写。

前置：install_deps.py 已安装 yt-dlp（ffmpeg 可选，仅 video 子命令需要）。

subtitles 用法：
  python download.py subtitles "<URL>" [--output DIR] [--langs zh-Hans,zh-CN,en]
                         [--cookies-browser chrome]

video 用法：
  python download.py video "<URL>" [--output PATH] [--format best]
"""

import argparse
import glob
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import utils  # noqa: E402


def _pick_best_vtt(vtt_files: list, langs: list) -> str:
    """按语言优先级挑选最佳 vtt 文件。"""
    if not vtt_files:
        return ""
    by_lang = {}
    for f in vtt_files:
        base = os.path.basename(f)
        matched = False
        for lang in langs:
            if lang and (f".{lang}." in base or f".{lang}-" in base or base.endswith(f".{lang}.vtt")):
                by_lang.setdefault(lang, []).append(f)
                matched = True
                break
        if not matched:
            by_lang.setdefault("_other", []).append(f)
    for lang in langs:
        if lang in by_lang:
            return sorted(by_lang[lang])[0]
    if "_other" in by_lang:
        return sorted(by_lang["_other"])[0]
    return sorted(vtt_files)[0]


def _tempdir() -> str:
    import tempfile

    d = os.path.join(tempfile.gettempdir(), "v2s_subs")
    os.makedirs(d, exist_ok=True)
    return d


def cmd_subtitles(args):
    from yt_dlp import YoutubeDL

    out_dir = args.output or _tempdir()
    os.makedirs(out_dir, exist_ok=True)
    langs = [x.strip() for x in args.langs.split(",") if x.strip()]

    ydl_opts = {
        "skip_download": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": langs,
        "subtitlesformat": "vtt",
        "outtmpl": os.path.join(out_dir, "%(title)s.%(ext)s"),
        "quiet": False,
        "no_warnings": False,
        "ignoreerrors": True,
    }
    if args.cookies_browser:
        ydl_opts["cookiesfrombrowser"] = (args.cookies_browser,)

    print("[信息] 尝试抓取字幕:", args.url)
    try:
        with YoutubeDL(ydl_opts) as ydl:
            ydl.download([args.url])
    except Exception as e:  # noqa: BLE001
        print(f"[警告] yt-dlp 异常: {str(e)[:500]}")

    vtt_files = sorted(glob.glob(os.path.join(out_dir, "*.vtt")))
    if not vtt_files:
        print("[结果] 未抓到任何字幕（该视频可能无 CC / 需登录 / 被反爬）。")
        print("       建议：1) 加 --cookies-browser chrome；2) 改用 `video` 子命令下载后本地转写。")
        sys.exit(3)

    best = _pick_best_vtt(vtt_files, langs)
    print(f"[信息] 选用字幕文件: {os.path.basename(best)}")
    with open(best, "r", encoding="utf-8", errors="ignore") as f:
        raw = f.read()
    segments = utils.parse_vtt(raw)

    title = os.path.splitext(os.path.basename(best))[0]
    txt_path = os.path.join(out_dir, title + ".txt")
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(utils.segments_to_txt(segments))

    print(f"[完成] 解析出 {len(segments)} 段字幕文本。")
    print(f"  - 纯文本稿 : {txt_path}")
    print(f"  - 原始 VTT : {best}")
    print("\n----- 文本预览（前 800 字）-----")
    print(utils.segments_to_txt(segments)[:800])


def cmd_video(args):
    from yt_dlp import YoutubeDL

    out_path = args.output or os.path.join(os.getcwd(), "%(title)s.%(ext)s")
    ydl_opts = {
        "format": args.format,
        "outtmpl": out_path,
        "quiet": False,
        "no_warnings": False,
    }
    print("[信息] 下载视频:", args.url)
    try:
        with YoutubeDL(ydl_opts) as ydl:
            ydl.download([args.url])
    except Exception as e:  # noqa: BLE001
        print(f"[错误] 下载失败: {str(e)[:800]}", file=sys.stderr)
        sys.exit(1)
    print("[完成] 下载结束。可用 transcribe.py 对生成的文件做本地转写。")


def main():
    parser = argparse.ArgumentParser(description="video-to-subtitle 下载/字幕抓取")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sub = sub.add_parser("subtitles", help="抓取现成字幕并解析为文本")
    p_sub.add_argument("url", help="视频网页链接")
    p_sub.add_argument("--output", default=None, help="输出目录")
    p_sub.add_argument("--langs", default="zh-Hans,zh-CN,zh,en", help="字幕语言优先级，逗号分隔")
    p_sub.add_argument("--cookies-browser", default=None, help="用已登录浏览器 cookie: chrome/edge/firefox")
    p_sub.set_defaults(func=cmd_subtitles)

    p_vid = sub.add_parser("video", help="下载视频到本地")
    p_vid.add_argument("url", help="视频网页链接")
    p_vid.add_argument("--output", default=None, help="输出路径模板（含 %(title)s 等）")
    p_vid.add_argument("--format", default="best", help="yt-dlp 格式选择，默认 best")
    p_vid.set_defaults(func=cmd_video)

    args = parser.parse_args()
    # 确保 yt_dlp 可 import（必要时切到技能 .venv 重跑）
    utils.ensure_env(["yt_dlp"])
    args.func(args)


if __name__ == "__main__":
    main()
