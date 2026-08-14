#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""video-to-subtitle 单元测试：覆盖 utils.py 的纯函数（无 torch 依赖）。

运行：
  python -m pytest tests/ -q
  # 或
  python -m unittest tests.test_utils -v
"""

import os
import sys
import tempfile
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import utils  # noqa: E402
import download  # noqa: E402  (测试字幕抓取→文本管线)


class _Args:
    def __init__(self, **kw):
        self.__dict__.update(kw)


_FAKE_VTT = """WEBVTT

00:00:01.000 --> 00:00:04.000
这是一段测试字幕。

00:00:04.500 --> 00:00:08.000
用来验证 download.py 的解析逻辑。
"""


class _FakeYoutubeDL:
    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def download(self, urls):
        outtmpl = self.opts["outtmpl"]
        d = os.path.dirname(outtmpl)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "fake.zh-Hans.vtt"), "w", encoding="utf-8") as f:
            f.write(_FAKE_VTT)
        return None


class TestDownloadSubtitlesPipeline(unittest.TestCase):
    def test_subtitles_to_txt(self):
        # 用假 yt_dlp 模块替换，离线验证 download.cmd_subtitles 的解析/写文件逻辑
        fake_mod = types.ModuleType("yt_dlp")
        fake_mod.YoutubeDL = _FakeYoutubeDL
        sys.modules["yt_dlp"] = fake_mod

        tmp = tempfile.mkdtemp(prefix="v2s_test_")
        try:
            args = _Args(
                url="https://example.com/fake",
                output=tmp,
                langs="zh-Hans,zh-CN,zh,en",
                cookies_browser=None,
            )
            download.cmd_subtitles(args)

            txt_files = [f for f in os.listdir(tmp) if f.endswith(".txt")]
            self.assertEqual(len(txt_files), 1)
            with open(os.path.join(tmp, txt_files[0]), "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("这是一段测试字幕。", content)
            self.assertIn("用来验证 download.py 的解析逻辑。", content)
            # 时间轴不应出现在纯文本稿中
            self.assertNotIn("-->", content)
        finally:
            # 尽力清理（沙箱 safe-delete 可能拦截，忽略即可；位于系统 TEMP）
            for f in os.listdir(tmp):
                try:
                    os.remove(os.path.join(tmp, f))
                except OSError:
                    pass
            try:
                os.rmdir(tmp)
            except OSError:
                pass
            sys.modules.pop("yt_dlp", None)


if __name__ == "__main__":
    unittest.main()


class TestFormatTimestamp(unittest.TestCase):
    def test_zero(self):
        self.assertEqual(utils.format_timestamp(0.0, "srt"), "00:00:00,000")
        self.assertEqual(utils.format_timestamp(0.0, "vtt"), "00:00:00.000")

    def test_basic(self):
        self.assertEqual(utils.format_timestamp(1.0, "srt"), "00:00:01,000")
        self.assertEqual(utils.format_timestamp(65.5, "srt"), "00:01:05,500")
        self.assertEqual(utils.format_timestamp(3661.123, "vtt"), "01:01:01.123")

    def test_hour_roll(self):
        self.assertEqual(utils.format_timestamp(3600.0, "srt"), "01:00:00,000")
        self.assertEqual(utils.format_timestamp(3599.999, "srt"), "00:59:59,999")

    def test_negative_clamped(self):
        self.assertEqual(utils.format_timestamp(-5.0, "srt"), "00:00:00,000")


class TestParseVtt(unittest.TestCase):
    SAMPLE_VTT = """WEBVTT

00:00:01.000 --> 00:00:04.500
今天我们来讲二进制。

00:00:04.500 --> 00:00:09.200
<c.yellow>其实最核心的</c>就是按权展开。

NOTE this is a comment block
00:00:10.000 --> 00:00:12.000
每一位乘以二的次幂。
"""

    def test_parse_count_and_text(self):
        segs = utils.parse_vtt(self.SAMPLE_VTT)
        self.assertEqual(len(segs), 3)
        self.assertEqual(segs[0][2], "今天我们来讲二进制。")
        # 内联样式标签应被剥离
        self.assertEqual(segs[1][2], "其实最核心的就是按权展开。")
        self.assertEqual(segs[2][2], "每一位乘以二的次幂。")

    def test_parse_timestamps(self):
        segs = utils.parse_vtt(self.SAMPLE_VTT)
        self.assertAlmostEqual(segs[0][0], 1.0)
        self.assertAlmostEqual(segs[0][1], 4.5)
        self.assertAlmostEqual(segs[2][0], 10.0)

    def test_srt_style_input(self):
        srt = """1
00:00:01,000 --> 00:00:04,000
第一句话。

2
00:00:05,000 --> 00:00:08,000
第二句话。
"""
        segs = utils.parse_vtt(srt)
        self.assertEqual(len(segs), 2)
        self.assertEqual(segs[0][2], "第一句话。")
        self.assertEqual(segs[1][2], "第二句话。")


class TestMergeSegments(unittest.TestCase):
    def test_offset(self):
        segs = [(0.0, 2.0, "a"), (2.0, 4.0, "b")]
        merged = utils.merge_segments(segs, 100.0)
        self.assertEqual(merged[0], (100.0, 102.0, "a"))
        self.assertEqual(merged[1], (102.0, 104.0, "b"))


class TestRoundTrip(unittest.TestCase):
    def test_srt_and_back(self):
        segs = [(1.0, 4.5, "你好。"), (4.5, 9.2, "世界。")]
        srt = utils.segments_to_srt(segs)
        # 编号 + 时间轴 + 文本
        self.assertIn("1", srt.splitlines()[0])
        self.assertIn("00:00:01,000 --> 00:00:04,500", srt)
        # 解析回去应得到相同文本
        reparsed = utils.parse_vtt(srt)
        self.assertEqual([t for (_, _, t) in reparsed], ["你好。", "世界。"])

    def test_vtt_and_back(self):
        segs = [(1.0, 4.5, "你好。"), (4.5, 9.2, "世界。")]
        vtt = utils.segments_to_vtt(segs)
        self.assertTrue(vtt.startswith("WEBVTT"))
        reparsed = utils.parse_vtt(vtt)
        self.assertEqual([t for (_, _, t) in reparsed], ["你好。", "世界。"])

    def test_txt(self):
        segs = [(1.0, 4.5, "你好。"), (4.5, 9.2, "世界。")]
        self.assertEqual(utils.segments_to_txt(segs), "你好。\n\n世界。")

    def test_json(self):
        segs = [(1.0, 4.5, "你好。")]
        import json

        data = utils.segments_to_json(segs)
        self.assertEqual(json.loads(json.dumps(data))[0]["text"], "你好。")


if __name__ == "__main__":
    unittest.main()
