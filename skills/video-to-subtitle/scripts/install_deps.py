#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
video-to-subtitle — 依赖安装脚本
================================

在技能目录内的隔离 venv（.venv）中安装本 skill 运行所需的全部依赖，
不污染用户全局 Python 环境：

  1. yt-dlp          —— 抓取网页视频字幕 / 下载视频
  2. faster-whisper  —— 本地离线语音识别引擎（核心，免费开源）
  3. onnxruntime     —— 可选：VAD 静音过滤支持
  4. ffmpeg          —— 音频抽取/转码（系统安装优先，否则用 imageio-ffmpeg 内置）

VocoType 桌面端（可选加速后端）无法自动安装，需用户自行下载登录，
见 README「可选后端」一节。

用法：
  python scripts/install_deps.py
"""

import os
import shutil
import subprocess
import sys

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENV_DIR = os.path.join(SKILL_DIR, ".venv")


def log(msg: str):
    print(msg, flush=True)


def run(cmd, **kw):
    log(">>> " + (cmd if isinstance(cmd, str) else " ".join(cmd)))
    return subprocess.run(cmd, **kw)


def have(exe: str) -> bool:
    return shutil.which(exe) is not None


def pip_install(package: str, python_exe: str):
    return run(
        [python_exe, "-m", "pip", "install", "--upgrade", package],
        capture_output=True,
        text=True,
    )


def check_yt_dlp(venv_py: str) -> bool:
    log("[..] 安装 yt-dlp 到隔离 venv（保证 Python API 可用）...")
    r = pip_install("yt-dlp", venv_py)
    if r.returncode == 0:
        # 顺带报告系统是否也有 CLI（仅信息）
        if have("yt-dlp"):
            try:
                v = subprocess.run(["yt-dlp", "--version"], capture_output=True, text=True, timeout=15)
                log(f"[OK]   yt-dlp 已装 venv；系统 CLI 版本 {v.stdout.strip()}")
            except Exception:
                log("[OK]   yt-dlp 已装 venv")
        else:
            log("[OK]   yt-dlp 已装 venv")
        return True
    log("[WARN] yt-dlp 安装失败，请手动: pip install yt-dlp")
    return False


def check_ffmpeg() -> bool:
    log("[..] 检查 ffmpeg ...")
    if have("ffmpeg"):
        log("[OK]   系统 ffmpeg 已存在")
        return True
    log("[..]  系统无 ffmpeg，尝试 imageio-ffmpeg 内置版本 ...")
    r = pip_install("imageio-ffmpeg", sys.executable)
    if r.returncode == 0:
        try:
            import imageio_ffmpeg

            log(f"[OK]   imageio-ffmpeg ffmpeg: {imageio_ffmpeg.get_ffmpeg_exe()}")
            return True
        except Exception:
            pass
    # 平台级安装提示
    if sys.platform.startswith("win"):
        log("[提示] Windows 可: winget install ffmpeg -e --accept-package-agreements --accept-license-agreements")
    elif sys.platform == "darwin":
        log("[提示] macOS 可: brew install ffmpeg")
    else:
        log("[提示] Linux 可: sudo apt-get install -y ffmpeg")
    log("[WARN] ffmpeg 仍不可用，音频抽取会失败。")
    return False


def build_venv() -> str:
    if sys.platform.startswith("win"):
        venv_py = os.path.join(VENV_DIR, "Scripts", "python.exe")
    else:
        venv_py = os.path.join(VENV_DIR, "bin", "python")

    log("[..]  创建隔离 venv ...")
    r = run([sys.executable, "-m", "venv", VENV_DIR], capture_output=True, text=True)
    if r.returncode != 0:
        log("[WARN] venv 创建失败: " + (r.stderr or "")[:300])
        return ""
    run([venv_py, "-m", "pip", "install", "--upgrade", "pip"], capture_output=True, text=True)
    log("[..]  安装 faster-whisper（首次会下载 PyTorch/CTranslate2，体积较大，请耐心等待）...")
    r = run([venv_py, "-m", "pip", "install", "faster-whisper"], capture_output=True, text=True)
    if r.returncode != 0:
        log("[WARN] faster-whisper 安装失败: " + (r.stderr or "")[:400])
        return ""
    log("[OK]   faster-whisper 安装完成")
    return venv_py


def ensure_venv() -> str:
    if sys.platform.startswith("win"):
        venv_py = os.path.join(VENV_DIR, "Scripts", "python.exe")
    else:
        venv_py = os.path.join(VENV_DIR, "bin", "python")
    if os.path.exists(venv_py):
        try:
            r = run([venv_py, "-c", "import faster_whisper"], capture_output=True, text=True)
            if r.returncode == 0:
                log(f"[OK]   venv 已可用: {venv_py}")
                return venv_py
        except Exception:
            pass
        log("[..]  venv 存在但 faster-whisper 不可用（可能换环境损坏），重建中...")
        shutil.rmtree(VENV_DIR, ignore_errors=True)
    return build_venv()


def optional_vad(venv_py: str):
    log("[..]  可选：安装 onnxruntime（VAD 静音过滤用，失败不影响主流程）...")
    pip_install("onnxruntime", venv_py)


def main():
    log("=== video-to-subtitle 依赖安装 ===")
    log(f"技能目录: {SKILL_DIR}")
    log("")

    f = check_ffmpeg()
    log("")
    venv_py = ensure_venv()
    log("")
    if venv_py:
        y = check_yt_dlp(venv_py)
        log("")
        optional_vad(venv_py)
    else:
        y = False
    log("")
    log("=== 安装结果 ===")
    log(f"ffmpeg         : {'OK' if f else 'MISSING'}")
    log(f"faster-whisper : {venv_py if venv_py else 'MISSING'}")
    log(f"yt-dlp         : {'OK' if y else 'MISSING (将尝试运行时从 venv 调用)'}")
    if venv_py:
        log("")
        log("转写引擎 python 路径（运行 transcribe.py 时若系统无 faster-whisper 可用此 venv）:")
        log(f"  {venv_py}")
    log("")
    if venv_py:
        log("完成。可直接使用 scripts/transcribe.py 与 scripts/download.py。")
    else:
        log("[错误] faster-whisper 未就绪，请检查网络后重试 install_deps.py。")


if __name__ == "__main__":
    main()
