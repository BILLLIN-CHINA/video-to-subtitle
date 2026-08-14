---
name: video-to-subtitle
version: 1.0.0
description: "开源、免费、可离线运行的「视频/音频 → 文字稿/字幕」技能。基于本地 faster-whisper 做语音识别，配合 yt-dlp 抓取网页视频自带字幕或下载视频。支持 TXT/SRT/VTT/JSON 输出（SRT/VTT 带时间戳）。不依赖任何商业服务，数据不出本机。"
tags: ["字幕","语音转写","视频转文字","音频转文稿","离线","开源","faster-whisper"]
trigger_keywords: ["视频转文字","转写视频","提取视频文字","生成字幕","视频链接转文字","音频转文稿","语音转文字","视频转字幕"]
author: open-source
---

# video-to-subtitle（开源本地视频转字幕）

把本地音视频，或网页视频，转成文字稿 / 带时间戳的字幕。核心引擎是 **本地 faster-whisper**（OpenAI Whisper 的 CTranslate2 实现），全程离线、免费、开源、隐私安全；网页视频优先用 **yt-dlp** 抓现成字幕（更快更准），抓不到再下载本地转写。

> 本技能完全自包含：所有能力来自技能目录 `scripts/` 下的 Python 脚本（faster-whisper + yt-dlp + ffmpeg），**不需要任何付费 MCP / 商业账号**。VocoType、RedFox 等仅作为可选加速后端在文末提及。

## 前置条件
1. **首次使用先装依赖**：用本机任意 Python 运行
   `<技能目录>/scripts/install_deps.py`
   它会在技能目录内创建隔离 `.venv` 并安装 faster-whisper / yt-dlp / onnxruntime / imageio-ffmpeg，检测系统 ffmpeg。脚本会自动把当前运行的 Python 切到 `.venv` 重跑，无需手动激活。
2. 转写中文建议 `--model medium` 或 `large-v3`（small 对中文较弱）；有 NVIDIA 显卡加 `--device cuda` 大幅提速。
3. 仅「网页视频」场景需要网络；本地文件转写完全离线。

## 脚本与工具
- `scripts/transcribe.py <输入文件>` —— 本地转写核心。基于 faster-whisper，输入音视频直接出稿。
  - 关键参数：`--model`(tiny/base/small/medium/large-v3)、`--language`(zh/en/auto)、`--format`(txt/srt/vtt/json，可逗号多选)、`--output`、`--device`(cpu/cuda)、`--chunk-seconds N`(长音频分片)、`--vad`(静音过滤)。
  - faster-whisper 可直接读 mp4/mkv/webm/mov 等容器并自动抽音频，无需手动抽轨。
- `scripts/download.py subtitles <URL>` —— 抓网页视频自带字幕→解析为纯文本稿（同时保留 .vtt）。`--cookies-browser chrome` 用于需登录的平台（如 B站）。
- `scripts/download.py video <URL>` —— 把网页视频下载到本地，供本地转写。
- `scripts/utils.py` —— 时间码格式化、VTT/SRT 解析、SRT/VTT 生成等纯函数（被上面脚本复用）。
- `scripts/install_deps.py` —— 依赖安装 / 环境自愈。

> **运行方式**：直接 `python <技能目录>/scripts/xxx.py ...`。脚本顶部 `utils.ensure_env` 会在缺少依赖时自动切到 `.venv` 重跑，用户/你无需手动激活虚拟环境。

## 工作流
### A. 本地音视频文件
1. 运行：
   `python <技能目录>/scripts/transcribe.py "<绝对路径>" --language zh --format srt,txt`
2. 脚本输出 `<同名>_transcript.srt` 与 `.txt`。SRT 自带时间戳，TXT 为纯文本稿。
3. 长音频（如 >30min 讲座）若卡顿/内存吃紧，加 `--chunk-seconds 600` 自动分片转写并合并时间轴。
4. 取文本交付或写入文件。

### B. 网页视频链接 — 字幕优先（推荐先做）
很多 YouTube/B站/抖音 视频自带 CC 字幕（人工或自动）。先抓现成字幕，比识别更快更准且不耗算力。
1. `python <技能目录>/scripts/download.py subtitles "<视频URL>" --output "<临时目录>"`
2. 若产出 `<临时目录>/<标题>.txt` + `.vtt` —— 这就是文字稿，**无需再转写**。
3. 若报「未抓到任何字幕」：
   - B站等需登录态字幕：加 `--cookies-browser chrome`（取你登录了对应平台的浏览器）。
   - 仍无字幕 → 回落到 C（下载）转写。

### C. 网页视频链接 — 下载转写（字幕缺失兜底）
1. `python <技能目录>/scripts/download.py video "<视频URL>" --output "<临时目录>/src.mp4"`
2. `python <技能目录>/scripts/transcribe.py "<临时目录>/src.mp4" --language zh --format srt,txt`
3. 清理临时文件（除非用户要保留）。

### D. 校正与格式化（后处理，推荐）
转写稿是口语原始稿（含赘词、无标点分段、专有名词易错）。交付前建议：
1. **断句加标点、按话题分段、加小标题**（长视频按章节切分）。
2. **清理口语赘词**（嗯/这个/那/就是/啊 适度清理，保留原风格）。
3. **修正识别错词**：英文缩写（OBD/ABS）、人名、术语；存疑处标注或保留原文。
4. **输出双文件**：原始稿 + 校正稿（`_校正版.md`）。
- **硬约束**：仅整理语言，**不增删观点与事实、不编造视频中没有的内容**；专有名词存疑时在校正版标注或保留原文，不臆造。

### E. AI 结构化摘要（可选）
拿到文字稿后进一步浓缩为结构化笔记：
1. 一句话摘要；2. 3–5 个要点（按章节）；3. 关键术语/人物/数据清单；4. 行动项（如有）。
- 把 D 节校正稿交给对话模型，要求「严格基于原文、不增删事实」输出上述四要素，可存为 `_摘要.md`。

## 可选后端（非必需，本技能核心不依赖它们）
- **VocoType 桌面端**（https://vocotype.com）：若用户已安装并开启 MCP，可作为更快的转写后端；但默认且推荐走本地 faster-whisper，无需登录任何商业服务。
- **RedFox**（短视频去水印下载 API，需自有 API Key）：当 yt-dlp 在抖音/小红书/快手/B站 抓不到时，可用其拿无水印直链再下载，转写仍走本技能。属于可选增强，不在默认路径内。

## 已知限制 / 注意
- 首次转写会下载模型权重（small ~250MB，medium ~1.5GB，large-v3 ~3GB），请耐心等待；之后走本地缓存。
- 中文识别质量：small 偏弱，建议 medium/large-v3；专有名词可用 VocoType 替换词表优化（若用该后端）。
- `transcribe.py` 不接受 URL，网页链接必须先下载成本地文件（见 B/C）。
- 长音频转写耗时取决于本机算力；轮询/等待即可，无需干预。
