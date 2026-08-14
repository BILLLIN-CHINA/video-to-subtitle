#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""video-to-subtitle 公共工具。

提供与时间码、字幕解析、分片段合并相关的纯函数。
本模块刻意不依赖 torch / faster-whisper，方便单独单元测试。
"""

import importlib.util
import os
import re
import subprocess
import sys

# SRT/VTT 时间轴行，例如：
#   00:00:01.000 --> 00:00:04.500
#   00:00:01,000 --> 00:00:04,500
_TIME_AXIS_RE = re.compile(
    r"(\d{1,2}:\d{2}:\d{2}[.,]\d{1,3})\s*-->\s*(\d{1,2}:\d{2}:\d{2}[.,]\d{1,3})"
)


def format_timestamp(seconds: float, fmt: str = "srt") -> str:
    """把秒数格式化为字幕时间码。

    fmt="srt" -> HH:MM:SS,mmm（逗号分隔毫秒）
    fmt="vtt" -> HH:MM:SS.mmm（点分隔毫秒）
    """
    if seconds is None or seconds < 0:
        seconds = 0.0
    total_ms = int(round(seconds * 1000))
    h, total_ms = divmod(total_ms, 3_600_000)
    m, total_ms = divmod(total_ms, 60_000)
    s, ms = divmod(total_ms, 1000)
    if fmt == "vtt":
        return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _parse_timecode(tc: str) -> float:
    """解析 SRT/VTT 时间码（支持 `,` 或 `.` 毫秒分隔）为秒数。"""
    tc = tc.strip().replace(",", ".")
    parts = tc.split(":")
    if len(parts) != 3:
        raise ValueError(f"无法解析时间码: {tc!r}")
    h, m, s = parts
    return int(h) * 3600 + int(m) * 60 + float(s)


def parse_vtt(text: str):
    """解析 VTT / SRT 文本，返回 [(start, end, text), ...] 段列表。

    会自动忽略 WEBVTT 头、NOTE 块、样式块；同时兼容 SRT 的序号行。
    """
    segments = []
    # 按空行切分为条目块
    blocks = re.split(r"\n\s*\n", text)
    for block in blocks:
        lines = [ln for ln in block.splitlines() if ln.strip() != ""]
        if not lines:
            continue
        axis_idx = None
        for i, ln in enumerate(lines):
            if "-->" in ln:
                axis_idx = i
                break
        if axis_idx is None:
            continue
        m = _TIME_AXIS_RE.search(lines[axis_idx])
        if not m:
            continue
        start = _parse_timecode(m.group(1))
        end = _parse_timecode(m.group(2))
        # 时间轴之后的行即为字幕正文（可能多行，用空格合并）
        content = " ".join(lines[axis_idx + 1:]).strip()
        # 去除常见内联样式标签，如 <c.color> ... </c>
        content = re.sub(r"<[^>]+>", "", content).strip()
        if content:
            segments.append((start, end, content))
    return segments


def merge_segments(chunk_segments, offset_seconds: float):
    """把某分片的段列表（本地时间）加上分片起始偏移，得到全局时间。

    chunk_segments: [(start, end, text), ...]，时间为分片内本地时间。
    offset_seconds: 该分片在原音频中的起始秒数。
    """
    return [(s + offset_seconds, e + offset_seconds, t) for (s, e, t) in chunk_segments]


def segments_to_srt(segments) -> str:
    """把段列表转为 SRT 文本。segments: [(start, end, text), ...]"""
    out = []
    for idx, (start, end, text) in enumerate(segments, start=1):
        out.append(str(idx))
        out.append(f"{format_timestamp(start, 'srt')} --> {format_timestamp(end, 'srt')}")
        out.append(text)
        out.append("")
    return "\n".join(out).strip() + "\n"


def segments_to_vtt(segments) -> str:
    """把段列表转为 VTT 文本。segments: [(start, end, text), ...]"""
    out = ["WEBVTT", ""]
    for start, end, text in segments:
        out.append(f"{format_timestamp(start, 'vtt')} --> {format_timestamp(end, 'vtt')}")
        out.append(text)
        out.append("")
    return "\n".join(out).strip() + "\n"


def segments_to_txt(segments) -> str:
    """把段列表合并为纯文本稿（段落间空行分隔）。"""
    return "\n\n".join(t for (_, _, t) in segments)


def segments_to_json(segments) -> list:
    """把段列表转为可被 json.dumps 序列化的结构。"""
    return [{"start": s, "end": e, "text": t} for (s, e, t) in segments]


# ----------------------------- 运行环境自举 -----------------------------

def _skill_dir() -> str:
    """返回 skills/video-to-subtitle 目录（即 scripts 的上一级）。"""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _venv_python() -> str:
    if sys.platform.startswith("win"):
        return os.path.join(_skill_dir(), ".venv", "Scripts", "python.exe")
    return os.path.join(_skill_dir(), ".venv", "bin", "python")


def ensure_env(packages: list):
    """确保当前解释器能 import 指定包；不能则尽量用技能 .venv 让其可用。

    机制（避免无限重跑）：
      1. 若任一包缺失：
         - .venv 不存在 → 先跑 install_deps.py 创建并装好依赖；
         - 当前不是 venv 且 venv 存在 → 用 venv python 重跑本脚本（保留 argv）；
         - 当前已是 venv（或根本没有 venv）→ 直接把缺失包 pip 装进当前解释器，
           随后调用方的延迟 import 即可生效。
    这样无论用户用哪个 Python 启动脚本，最终都能量到所需依赖，且不污染全局环境。
    """
    missing = [p for p in packages if importlib.util.find_spec(p) is None]
    if not missing:
        return

    venv_py = _venv_python()
    if not os.path.exists(venv_py):
        install_script = os.path.join(_skill_dir(), "scripts", "install_deps.py")
        print(f"[信息] 缺少依赖 {missing}，先运行 install_deps.py ...", file=sys.stderr)
        subprocess.run([sys.executable, install_script], check=False)

    current_is_venv = os.path.exists(venv_py) and os.path.abspath(
        sys.executable
    ) == os.path.abspath(venv_py)

    # 不是 venv 且 venv 已就绪：切过去重跑一次
    if (not current_is_venv) and os.path.exists(venv_py):
        os.execv(venv_py, [venv_py, os.path.abspath(sys.argv[0]), *sys.argv[1:]])

    # 已是 venv（或退化情况无 venv）：直接把缺失包装进当前解释器
    target_py = sys.executable
    for pkg in missing:
        print(f"[信息] 安装缺失依赖: {pkg} ...", file=sys.stderr)
        r = subprocess.run(
            [target_py, "-m", "pip", "install", pkg],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            print(f"[错误] 安装 {pkg} 失败:\n{r.stderr[-500:]}", file=sys.stderr)
            sys.exit(1)

    # 二次确认
    still_missing = [p for p in packages if importlib.util.find_spec(p) is None]
    if still_missing:
        print(
            f"[错误] 依赖仍缺失 {still_missing}，请手动运行 scripts/install_deps.py",
            file=sys.stderr,
        )
        sys.exit(1)
