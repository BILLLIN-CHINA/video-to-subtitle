# video-to-subtitle

开源、免费、可**完全离线**运行的「视频 / 音频 → 文字稿 / 字幕」工具。

基于本地 [faster-whisper](https://github.com/SYSTRAN/faster-whisper)（OpenAI Whisper 的 CTranslate2 实现）做语音识别，配合 [yt-dlp](https://github.com/yt-dlp/yt-dlp) 抓取网页视频自带字幕或下载视频。支持 **TXT / SRT / VTT / JSON** 四种输出，其中 **SRT / VTT 自带时间戳**。数据不出本机，不依赖任何商业服务或账号。

---

## 📁 目录结构

```
video-to-subtitle/
├── SKILL.md              # 作为 WorkBuddy Skill 使用时的智能体工作流说明
├── README.md            # 本文件
├── LICENSE              # MIT
├── .gitignore
├── scripts/
│   ├── install_deps.py  # 一键安装依赖（隔离 venv，自动自愈）
│   ├── transcribe.py    # 核心：本地音视频转写（faster-whisper）
│   ├── download.py      # 网页视频字幕抓取 / 视频下载（yt-dlp）
│   └── utils.py         # 时间码 / 字幕解析 / 格式生成等公共函数
└── tests/
    └── test_utils.py    # 单元测试
```

---

## 1. 项目解决什么问题

把音视频里的「说话内容」变成可编辑、可检索的文字，是很多场景的刚需：

- **没字幕的视频**：教学录像、会议录音、播客、直播回放想加字幕或做笔记；
- **已有视频想提取文稿**：做摘要、做检索引擎、做翻译；
- **网页视频想拿文字**：YouTube / B站 / 抖音等视频自带字幕想直接抓成文本；
- **隐私敏感**：不希望音视频上传到任何第三方识别服务。

本项目的定位就是：**用一套完全本地、免费、开源的脚本，把上述需求跑通**，既不花钱也不泄露数据，还能产出带时间戳的标准字幕文件。

---

## 2. 主要功能

- **本地离线转写**：基于 faster-whisper，支持 mp4 / mkv / webm / mov / mp3 / wav / m4a / flac / aac / ogg 等常见音视频，自动抽取音轨识别。
- **多格式输出**：纯文本稿（TXT）、带时间戳字幕（SRT / VTT）、结构化 JSON，可一次多要（如 `--format srt,txt,json`）。
- **网页视频字幕优先**：用 yt-dlp 先抓视频自带 CC / 自动字幕（比识别更快更准），抓不到再下载本地转写。
- **多语言**：自动检测或指定语言（`--language zh/en/auto`）；模型可选 `tiny`→`large-v3`，中文推荐 `medium` / `large-v3`。
- **长音频分片**：`--chunk-seconds` 自动把超长音频切片转写并合并时间轴，避免内存爆掉。
- **静音过滤（可选）**：`--vad` 启用 VAD 减少识别幻觉。
- **GPU 加速（可选）**：有 NVIDIA 显卡加 `--device cuda` 大幅提速。
- **零商业依赖**：核心只用到开源库；VocoType / RedFox 仅作为可选增强后端（见文末）。

---

## 3. 安装方法

需要本机已装 **Python 3.9+**。首次使用运行一次：

```bash
python scripts/install_deps.py
```

脚本会在技能目录内创建隔离的 `.venv`，并安装 `faster-whisper`、`yt-dlp`、`onnxruntime`（VAD 用）、`imageio-ffmpeg`（ffmpeg 兜底），同时检测系统 `ffmpeg`。**全程不污染你的全局 Python 环境**。

> 脚本运行时会自动把当前 Python 切到 `.venv` 重跑，你无需手动激活虚拟环境。
>
> 首次转写会按需下载模型权重（small ~250MB，medium ~1.5GB，large-v3 ~3GB），之后走本地缓存。

---

## 4. 使用方法

> 所有命令都用 `python scripts/xxx.py ...` 直接运行即可；缺依赖时脚本会自动切到 `.venv`。

### 4.1 本地音视频转文字

```bash
# 生成带时间戳字幕(SRT) + 纯文本稿(TXT)，中文
python scripts/transcribe.py meeting.mp3 --language zh --format srt,txt

# 高精度中文（模型更大更准），有独显可加 --device cuda
python scripts/transcribe.py lecture.mp4 --model medium --device cuda --format vtt

# 超长音频分片转写（每片 10 分钟），自动合并时间轴
python scripts/transcribe.py long_audio.wav --language zh --chunk-seconds 600 --format srt
```

常用参数（`transcribe.py`）：

| 参数 | 说明 | 默认 |
| --- | --- | --- |
| `--model` | 模型大小：tiny/base/small/medium/large-v3 | `small` |
| `--language` | 语言：zh / en / auto | `auto` |
| `--format` | 输出格式，逗号分隔：txt/srt/vtt/json | `txt` |
| `--output` | 输出路径（不含扩展名） | `<输入名>_transcript` |
| `--device` | 推理设备：cpu / cuda | `cpu` |
| `--chunk-seconds` | 长音频分片秒数，0=不分片 | `0` |
| `--vad` | 启用 VAD 静音过滤 | 关 |
| `--ffmpeg` | 指定 ffmpeg 路径 | 自动探测 |

### 4.2 网页视频 → 文字（字幕优先）

```bash
# 先抓视频自带字幕（比识别更快更准），解析为纯文本稿
python scripts/download.py subtitles "https://www.youtube.com/watch?v=XXXX" --output ./out

# B站等需登录才能看字幕时，用已登录的浏览器 cookie
python scripts/download.py subtitles "https://www.bilibili.com/video/BVxxxx" --cookies-browser chrome
```

产出 `./out/<标题>.txt`（纯文本稿）与 `./out/<标题>.vtt`（原始字幕）。若提示「未抓到任何字幕」，按建议加 `--cookies-browser` 或改用 4.3 下载转写。

### 4.3 网页视频 → 下载 → 转写（字幕缺失兜底）

```bash
# 下载视频到本地
python scripts/download.py video "https://www.bilibili.com/video/BVxxxx" --output ./src.mp4

# 本地转写
python scripts/transcribe.py ./src.mp4 --language zh --format srt,txt
```

---

## 5. 输入输出示例

**输入**：`lecture.mp4`（一段 5 分钟中文授课视频）

**命令**：
```bash
python scripts/transcribe.py lecture.mp4 --language zh --format srt,txt
```

**输出 `lecture_transcript.srt`（节选）**：
```srt
1
00:00:01,000 --> 00:00:04,500
今天我们来讲一下二进制与十进制之间的转换。

2
00:00:04,500 --> 00:00:09,200
其实最核心的就是按权展开，每一位乘以二的正整数次幂。
```

**输出 `lecture_transcript.txt`（节选）**：
```text
今天我们来讲一下二进制与十进制之间的转换。

其实最核心的就是按权展开，每一位乘以二的正整数次幂。
```

**输出 `lecture_transcript.json`（节选）**：
```json
[
  {"start": 1.0, "end": 4.5, "text": "今天我们来讲一下二进制与十进制之间的转换。"},
  {"start": 4.5, "end": 9.2, "text": "其实最核心的就是按权展开，每一位乘以二的正整数次幂。"}
]
```

---

## 🧩 作为 WorkBuddy Skill 使用

把整个 `video-to-subtitle/` 目录放入 WorkBuddy 的技能目录（用户级 `~/.workbuddy/skills/` 或项目级 `.workbuddy/skills/`），对话中直接说「把这段视频转成文字 / 生成字幕」，智能体会按 `SKILL.md` 中的工作流自动调用上述脚本完成转写、校正与摘要。

---

## 🔌 可选后端（非必需）

本技能核心**不依赖**任何商业服务。以下为可选的增强后端，按需选用：

- **VocoType 桌面端**（https://vocotype.com）：若已安装并开启 MCP，可作为更快的转写后端；默认仍推荐本地 faster-whisper。
- **RedFox**（短视频去水印下载 API，需自有 Key）：当 yt-dlp 在抖音 / 小红书 / 快手 / B站 抓不到时，可用其拿无水印直链再下载，转写仍走本技能。

---

## ✅ 测试

```bash
python -m pytest tests/ -q
# 或
python -m unittest tests.test_utils -v
```

---

## 📜 许可证

[MIT](./LICENSE)。可自由用于个人与商业场景。
