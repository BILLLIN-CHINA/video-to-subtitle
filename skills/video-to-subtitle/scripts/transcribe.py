#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
video-to-subtitle — 本地转写引擎（基于 faster-whisper）
=====================================================

将本地音视频文件转写为文字稿，支持 TXT / SRT / VTT / JSON 多种输出，
且 SRT/VTT 自带时间戳。全程本地离线、免费、开源，不依赖任何商业服务。

faster-whisper 是 OpenAI Whisper 的 CTranslate2 实现，速度更快、显存更省。
默认走 CPU（int8）；有 NVIDIA 显卡可加 --device cuda 加速。

用法：
  python transcribe.py <输入文件> [选项]

选项：
  --model SIZE       模型大小: tiny/base/small/medium/large-v3（默认 small）
  --language LANG   语言代码: zh / en / auto（默认 auto，自动检测）
  --format FMT      输出格式: txt/srt/vtt/json（默认 txt，可多选逗号分隔）
  --output PATH     输出文件路径（不含扩展名；默认 <输入名>_transcript）
  --device DEV      推理设备: cpu/cuda（默认 cpu）
  --compute-type T  计算类型: int8/int8_float16/float16/float32（默认 int8）
  --chunk-seconds N 长音频分片秒数（默认 0=不切片，由模型自行处理）
  --vad             启用 VAD 静音过滤（减少幻觉，需要 onnxruntime）
  --ffmpeg PATH     指定 ffmpeg 可执行路径（默认自动探测）

示例：
  python transcribe.py meeting.mp3 --language zh --format srt,txt
  python transcribe.py lecture.mp4 --model medium --device cuda --format vtt
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

# 允许作为模块被 import（单测时不会触发 torch 加载）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import utils  # noqa: E402


def find_ffmpeg(explicit: str = None) -> str:
    """定位 ffmpeg 可执行文件：优先显式指定 > 系统 PATH > imageio-ffmpeg 内置。"""
    if explicit:
        if not os.path.isfile(explicit):
            raise FileNotFoundError(f"指定的 ffmpeg 不存在: {explicit}")
        return explicit
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        raise FileNotFoundError(
            "找不到 ffmpeg。请先运行 install_deps.py，或系统安装 ffmpeg 后加入 PATH。"
        )


def get_duration_seconds(path: str, ffmpeg: str) -> float:
    """用 ffprobe/ffmpeg 获取媒体时长（秒）。"""
    # ffmpeg 自带 ffprobe 不一定在 PATH；用 ffmpeg -i 的 stderr 解析更稳妥
    p = subprocess.run(
        [ffmpeg, "-i", path],
        capture_output=True,
        text=True,
    )
    m = None
    for line in p.stderr.splitlines():
        if "Duration" in line:
            m = line
            break
    if not m:
        return 0.0
    # Duration: 00:01:23.45,
    dur = m.split("Duration:")[1].split(",")[0].strip()
    h, mm, ss = dur.split(":")
    return int(h) * 3600 + int(mm) * 60 + float(ss)


def split_audio(input_path: str, chunk_seconds: int, ffmpeg: str, tmpdir: str):
    """把音视频按 chunk_seconds 切成若干 16k 单声道 wav，返回 [(seg_path, offset), ...]。"""
    total = get_duration_seconds(input_path, ffmpeg)
    if total <= 0:
        raise RuntimeError("无法获取媒体时长，无法分片。")
    chunks = []
    offset = 0.0
    idx = 0
    while offset < total:
        seg = os.path.join(tmpdir, f"chunk_{idx:03d}.wav")
        dur = min(chunk_seconds, int(total - offset) + 1)
        subprocess.run(
            [
                ffmpeg, "-y", "-ss", f"{offset:.3f}", "-t", f"{dur}",
                "-i", input_path, "-vn", "-ac", "1", "-ar", "16000",
                seg,
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        chunks.append((seg, offset))
        offset += chunk_seconds
        idx += 1
    return chunks


def transcribe_file(path: str, args, model=None):
    """转写单个文件，返回段列表 [(start, end, text), ...]。"""
    # 延迟导入，避免未安装 torch 时 import 即报错
    from faster_whisper import WhisperModel

    if model is None:
        compute_type = args.compute_type
        if args.device == "cpu" and compute_type == "float16":
            compute_type = "int8"
        model = WhisperModel(
            args.model,
            device=args.device,
            compute_type=compute_type,
        )

    language = None if args.language == "auto" else args.language
    vad = "silero" if args.vad else None
    segments_iter, _info = model.transcribe(
        path,
        language=language,
        vad_filter=(vad is not None),
        vad_parameters=({"threshold": 0.5} if vad else None),
        beam_size=5,
    )
    segs = []
    for s in segments_iter:
        segs.append((s.start, s.end, s.text.strip()))
    return segs


def main():
    parser = argparse.ArgumentParser(
        description="video-to-subtitle 本地转写引擎（faster-whisper）"
    )
    parser.add_argument("input", help="音视频文件路径（mp4/mp3/wav/m4a/mkv/webm/mov/flac...）")
    parser.add_argument("--model", default="small", help="模型大小")
    parser.add_argument("--language", default="auto", help="语言: zh/en/auto")
    parser.add_argument("--format", default="txt", help="输出格式，逗号分隔: txt/srt/vtt/json")
    parser.add_argument("--output", default=None, help="输出路径（不含扩展名）")
    parser.add_argument("--device", default="cpu", help="cpu/cuda")
    parser.add_argument("--compute-type", default="int8", help="int8/float16/float32...")
    parser.add_argument("--chunk-seconds", type=int, default=0, help="长音频分片秒数，0=不分片")
    parser.add_argument("--vad", action="store_true", help="启用 VAD 静音过滤")
    parser.add_argument("--ffmpeg", default=None, help="ffmpeg 路径")
    args = parser.parse_args()

    if not os.path.isfile(args.input):
        print(f"[错误] 输入文件不存在: {args.input}", file=sys.stderr)
        sys.exit(2)

    # 确保 faster_whisper 可 import（必要时切到技能 .venv 重跑本脚本）
    utils.ensure_env(["faster_whisper"])

    ffmpeg = find_ffmpeg(args.ffmpeg)
    fmts = [f.strip().lower() for f in args.format.split(",") if f.strip()]

    out_base = args.output or (
        os.path.splitext(args.input)[0] + "_transcript"
    )

    all_segments = []
    if args.chunk_seconds and args.chunk_seconds > 0:
        print(f"[信息] 长音频分片模式：每片 {args.chunk_seconds}s")
        with tempfile.TemporaryDirectory() as tmp:
            chunks = split_audio(args.input, args.chunk_seconds, ffmpeg, tmp)
            # 仅在首个分片加载模型，复用
            model = None
            for seg_path, offset in chunks:
                print(f"[信息] 转写分片 offset={offset:.1f}s -> {os.path.basename(seg_path)}")
                segs = transcribe_file(seg_path, args, model=model)
                model = model  # 复用（首次已创建）
                all_segments.extend(utils.merge_segments(segs, offset))
    else:
        all_segments = transcribe_file(args.input, args)

    # 写出各格式
    wrote = []
    if "txt" in fmts:
        p = out_base + ".txt"
        with open(p, "w", encoding="utf-8") as f:
            f.write(utils.segments_to_txt(all_segments))
        wrote.append(p)
    if "srt" in fmts:
        p = out_base + ".srt"
        with open(p, "w", encoding="utf-8") as f:
            f.write(utils.segments_to_srt(all_segments))
        wrote.append(p)
    if "vtt" in fmts:
        p = out_base + ".vtt"
        with open(p, "w", encoding="utf-8") as f:
            f.write(utils.segments_to_vtt(all_segments))
        wrote.append(p)
    if "json" in fmts:
        p = out_base + ".json"
        with open(p, "w", encoding="utf-8") as f:
            json.dump(utils.segments_to_json(all_segments), f, ensure_ascii=False, indent=2)
        wrote.append(p)

    print(f"[完成] 共 {len(all_segments)} 段，输出文件：")
    for w in wrote:
        print(f"  - {w}")


if __name__ == "__main__":
    main()
