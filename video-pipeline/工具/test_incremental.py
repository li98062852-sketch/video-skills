#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_incremental.py — 增量渲染.py 正反例测试。

运行（需 Pillow 与 ffmpeg，建议 /usr/bin/python3）：
  cd 工具 && /usr/bin/python3 test_incremental.py
临时目录：remake/_selftest/tmp_test_incr_<uuid8>（唯一命名，绝不删除已有目录；成功后只清理自己，失败保留供排查）。
覆盖：双版 2 镜小样首渲与二次全复用（帧+编码段双层复用）、只改一镜竖版布局按需重渲、
     同名素材内容变化失效（内容不变则不失效）、场景代码变化失效而无关文件变化不失效、
     boxes.jsonl 格式与帧连续、坏 timeline 失败不污染缓存、段损坏自动重渲、
     调用者 --tmp 哨兵文件不删、非法镜号（绝对路径/穿越/点号）拒绝、编码段复用与只补编码、
      tts 缺音轨失败、tts 音轨不足失败、tts 足时音轨不截画面且 aac 实测码率达标、
     逐帧坐标缺失即重渲该帧、成片规格（30fps/bt709/faststart）。
"""
import copy, json, shutil, subprocess, sys, unittest, uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
INCR = HERE / "增量渲染.py"
PY = sys.executable or "python3"
FP_VERSION = "fp3-review7-v1"
TMP = HERE.parent.parent / "remake" / "_selftest" / ("tmp_test_incr_" + uuid.uuid4().hex[:8])
_tmp_created = False

try:
    from PIL import Image  # noqa: F401  仅探测 Pillow 是否可用
    HAVE_PIL = True
except Exception:
    HAVE_PIL = False


def ensure_tmp():
    global _tmp_created
    if not _tmp_created:
        if TMP.exists():  # 唯一名碰撞（概率趋零）：拒绝复用，绝不删除已有目录
            raise RuntimeError(f"临时目录已存在，拒绝复用或删除：{TMP}")
        TMP.mkdir(parents=True)
        _tmp_created = True


SCENE = '''
from pathlib import Path
HERE = Path(__file__).resolve().parent
IMPORTS = ["素材.txt"]

def deps():
    return []

def render(side, local, g, w, h, fps, sentences, shot):
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (w, h), (16, 16, 20))
    d = ImageDraw.Draw(img)
    text = (HERE / "素材.txt").read_text(encoding="utf-8").strip()
    f = ImageFont.truetype("/System/Library/Fonts/Hiragino Sans GB.ttc", int(h * 0.12))
    xy = (w // 2, int(h * 0.42)) if side == "landscape" else (w // 2, int(h * 0.24))
    d.text(xy, text, font=f, fill=(255, 96, 64), anchor="mm")
    x0, y0, x1, y1 = d.textbbox(xy, text, font=f, anchor="mm")
    boxes = [{"role": "text", "id": "title", "rect": [int(x0), int(y0), int(x1), int(y1)]}]
    if sentences:
        fs = ImageFont.truetype("/System/Library/Fonts/Hiragino Sans GB.ttc", max(16, int(h * 0.05)))
        sxy = (w // 2, int(h * 0.82)) if side == "landscape" else (w // 2, int(h * 0.60))
        d.text(sxy, sentences[0]["text"], font=fs, fill=(245, 245, 245), anchor="mm")
        a = d.textbbox(sxy, sentences[0]["text"], font=fs, anchor="mm")
        boxes.append({"role": "subtitle", "id": sentences[0]["id"],
                      "rect": [int(a[0]), int(a[1]), int(a[2]), int(a[3])]})
    return img, boxes
'''

TIMELINE = {
    "meta": {"title": "增量小样", "fps": 30, "narration": "self", "style": "测试风格",
             "total_seconds": 7.5,
             "landscape": {"width": 640, "height": 360},
             "portrait": {"width": 360, "height": 640}},
    "sentences": [
        {"id": "s01", "text": "第一个镜头的旁白", "start": 0, "end": 4, "source": "estimated"},
        {"id": "s02", "text": "第二个镜头的旁白", "start": 4, "end": 7.5, "source": "estimated"}],
    "chapters": [{"title": "开场", "first_sentence": "s01"}],
    "shots": [
        {"id": "sc01", "sentences": ["s01"], "function": "开场提问",
         "description": "黑底大字标题居中", "action_result": "念到开场时标题就位",
         "layout": {"landscape": {"text": "标题居中"}, "portrait": {"text": "标题上移"}}},
        {"id": "sc02", "sentences": ["s02"], "function": "归因转折",
         "description": "副标题承接说明", "action_result": "念到转折时副标题淡入",
         "layout": {"landscape": {"text": "副标题居中"}, "portrait": {"text": "副标题居中"}}}],
    "terms": []
}


def write_case(name="case"):
    """独立小样：640x360 / 360x640 双镜 7.5s，场景读取素材.txt。"""
    case = TMP / name
    (case / "scene").mkdir(parents=True, exist_ok=True)
    (case / "timeline.json").write_text(json.dumps(TIMELINE, ensure_ascii=False), encoding="utf-8")
    (case / "scene" / "scene.py").write_text(SCENE, encoding="utf-8")
    (case / "scene" / "素材.txt").write_text("标题文字", encoding="utf-8")
    return case


def run_tool(timeline, case, out, cache, tmp=None):
    cmd = [PY, str(INCR), str(timeline),
           "--scene", str(case / "scene" / "scene.py"),
           "--out", str(out), "--cache", str(cache),
           "--tmp", str(tmp or (TMP / "tmp_run"))]
    return subprocess.run(cmd, capture_output=True, text=True)


def summary(r):
    """从 stdout 尾部解析工具的 JSON 汇总（复用/新渲计数等）。"""
    i = r.stdout.rindex("\n{") if "\n{" in r.stdout else r.stdout.index("{")
    return json.loads(r.stdout[i:].strip())


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json",
                        "-show_format", "-show_streams", str(path)],
                       capture_output=True, text=True)
    return json.loads(r.stdout)


def is_faststart(p):
    data = p.read_bytes()
    return data[:12].find(b"ftyp") >= 0 and 0 <= data.find(b"moov") < data.find(b"mdat")


def fp_of(cache, side, sid):
    return (cache / FP_VERSION / side / sid / "fp.txt").read_text(encoding="utf-8").strip()


@unittest.skipUnless(HAVE_PIL, "需要 Pillow（/usr/bin/python3 自带）")
class IncrementalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ensure_tmp()

    def test_01_first_run_reuse_and_specs(self):
        """双版 2 镜小样首渲、二次全复用（帧+编码段）、成片规格与 boxes.jsonl。"""
        case = write_case("case1")
        out, cache = TMP / "out1", TMP / "cache1"
        r1 = run_tool(case / "timeline.json", case, out, cache)
        self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
        s1 = summary(r1)
        self.assertEqual(s1["新渲"], {"landscape": 2, "portrait": 2})
        self.assertEqual(s1["复用"], {"landscape": 0, "portrait": 0})
        for name in ("horizontal.mp4", "vertical.mp4", "horizontal.jsonl", "vertical.jsonl"):
            self.assertTrue((out / name).is_file(), name)
            self.assertGreater((out / name).stat().st_size, 0, name)
        for mp4 in ("horizontal.mp4", "vertical.mp4"):
            info = probe(out / mp4)
            st = info["streams"][0]
            self.assertEqual(st["r_frame_rate"], "30/1", mp4)
            self.assertEqual({st.get("color_primaries"), st.get("color_transfer"), st.get("color_space")},
                             {"bt709"}, mp4)
            self.assertTrue(is_faststart(out / mp4), mp4 + " 应为 faststart")
            self.assertAlmostEqual(float(info["format"]["duration"]), 7.5, delta=0.15, msg=mp4)
        rows = [json.loads(l) for l in (out / "horizontal.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 225)
        self.assertEqual(rows[0]["frame"], 0)
        self.assertEqual(rows[0]["shot"], "sc01")
        self.assertEqual([r["frame"] for r in rows], list(range(225)))
        for row in rows:
            self.assertEqual(sorted(row), ["boxes", "frame", "shot"])
            for b in row["boxes"]:
                self.assertEqual(sorted(b), ["id", "rect", "role"])
                self.assertEqual(len(b["rect"]), 4)
                self.assertLessEqual(b["rect"][3], 360)
        r2 = run_tool(case / "timeline.json", case, out, cache)
        self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
        s2 = summary(r2)
        self.assertEqual(s2["新渲"], {"landscape": 0, "portrait": 0})
        self.assertEqual(s2["复用"], {"landscape": 2, "portrait": 2})
        self.assertEqual(s2["编码复用"], {"landscape": 2, "portrait": 2})

    def test_02_portrait_only_invalidation(self):
        """只改一镜竖版布局：竖版仅该镜重渲，横版全复用。"""
        case = write_case("case2")
        out, cache = TMP / "out2", TMP / "cache2"
        self.assertEqual(run_tool(case / "timeline.json", case, out, cache).returncode, 0)
        fp_l_before = fp_of(cache, "landscape", "sc02")
        tl = json.loads((case / "timeline.json").read_text(encoding="utf-8"))
        tl["shots"][1]["layout"]["portrait"] = {"text": "竖版改排版"}
        (case / "timeline.json").write_text(json.dumps(tl, ensure_ascii=False), encoding="utf-8")
        r = run_tool(case / "timeline.json", case, out, cache)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        s = summary(r)
        self.assertEqual(s["新渲"], {"landscape": 0, "portrait": 1})
        self.assertEqual(fp_of(cache, "landscape", "sc02"), fp_l_before)

    def test_03_same_name_asset_change(self):
        """同名素材：内容不变不失效（含重写同文），内容变化即失效。"""
        case = write_case("case3")
        out, cache = TMP / "out3", TMP / "cache3"
        self.assertEqual(run_tool(case / "timeline.json", case, out, cache).returncode, 0)
        (case / "scene" / "素材.txt").write_text("标题文字", encoding="utf-8")
        r = run_tool(case / "timeline.json", case, out, cache)
        self.assertEqual(summary(r)["新渲"], {"landscape": 0, "portrait": 0})
        (case / "scene" / "素材.txt").write_text("新标题文字", encoding="utf-8")
        r = run_tool(case / "timeline.json", case, out, cache)
        self.assertEqual(summary(r)["新渲"], {"landscape": 2, "portrait": 2})

    def test_04_code_change_invalidates_unrelated_change_does_not(self):
        """场景代码变化 → 重渲；无关文件变化 → 不重渲（代码改变负例）。"""
        case = write_case("case4")
        out, cache = TMP / "out4", TMP / "cache4"
        self.assertEqual(run_tool(case / "timeline.json", case, out, cache).returncode, 0)
        (case / "scene" / "无关.txt").write_text("x", encoding="utf-8")
        r = run_tool(case / "timeline.json", case, out, cache)
        self.assertEqual(summary(r)["新渲"], {"landscape": 0, "portrait": 0})
        sp = case / "scene" / "scene.py"
        sp.write_text(sp.read_text(encoding="utf-8") + "\n# 场景代码变更\n", encoding="utf-8")
        r = run_tool(case / "timeline.json", case, out, cache)
        self.assertEqual(summary(r)["新渲"], {"landscape": 2, "portrait": 2})

    def test_05_bad_timeline_no_pollution(self):
        """坏 timeline：退出非 0，缓存清单与既有成片字节不变（失败不污染）。"""
        case = write_case("case5")
        out, cache = TMP / "out5", TMP / "cache5"
        self.assertEqual(run_tool(case / "timeline.json", case, out, cache).returncode, 0)
        manifest_before = (cache / "cache-manifest.json").read_bytes()
        h_before = (out / "horizontal.mp4").read_bytes()
        tl = copy.deepcopy(TIMELINE)
        tl["shots"] = []
        bad = case / "timeline-bad.json"
        bad.write_text(json.dumps(tl, ensure_ascii=False), encoding="utf-8")
        r = run_tool(bad, case, out, cache)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("错误", r.stdout)
        self.assertEqual((cache / "cache-manifest.json").read_bytes(), manifest_before)
        self.assertEqual((out / "horizontal.mp4").read_bytes(), h_before)

    def test_06_segment_corruption_recovered(self):
        """缓存帧段缺帧（损坏/被清理）→ 计数不符即整段重渲，不产坏片。"""
        case = write_case("case6")
        out, cache = TMP / "out6", TMP / "cache6"
        self.assertEqual(run_tool(case / "timeline.json", case, out, cache).returncode, 0)
        seg = cache / FP_VERSION / "landscape" / "sc01"
        pngs = sorted(seg.glob("*.png"))
        pngs[0].unlink()
        r = run_tool(case / "timeline.json", case, out, cache)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        s = summary(r)
        self.assertGreaterEqual(s["新渲"]["landscape"], 1)
        self.assertEqual(len(sorted(seg.glob("*.png"))), len(pngs))
        self.assertTrue((out / "horizontal.mp4").is_file())

    def test_07_caller_tmp_sentinel_preserved(self):
        """调用者 --tmp 目录内既有哨兵文件不被删，只清理自建 work-<uuid> 子目录。"""
        case = write_case("case7")
        out, cache = TMP / "out7", TMP / "cache7"
        tmp = TMP / "sentinel_tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        sentinel = tmp / "do-not-delete.txt"
        sentinel.write_text("keep", encoding="utf-8")
        r = run_tool(case / "timeline.json", case, out, cache, tmp=tmp)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(sentinel.is_file(), "调用者哨兵文件被删")
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep")
        self.assertEqual(list(tmp.iterdir()), [sentinel], "调用者 tmp 应只剩哨兵；work 子目录须自清")

    def test_08_illegal_shot_id_rejected(self):
        """非法镜号：绝对路径 / 路径穿越 / 点号 → 拒绝，不动缓存。"""
        case = write_case("case8")
        out, cache = TMP / "out8", TMP / "cache8"
        self.assertEqual(run_tool(case / "timeline.json", case, out, cache).returncode, 0)
        good = (cache / "cache-manifest.json").read_bytes()
        for bad_id in ("../escape", "/tmp/abs", "a.b"):
            tl = copy.deepcopy(TIMELINE)
            tl["shots"][0]["id"] = bad_id
            bad = case / ("timeline-" + str(abs(hash(bad_id))) + ".json")
            bad.write_text(json.dumps(tl, ensure_ascii=False), encoding="utf-8")
            r = run_tool(bad, case, out, cache)
            self.assertNotEqual(r.returncode, 0, bad_id + " 应被拒绝")
            self.assertIn("镜号不合法", r.stdout, bad_id)
        self.assertEqual((cache / "cache-manifest.json").read_bytes(), good)

    def test_09_encoding_segment_reuse(self):
        """编码段复用：删 seg.mp4 后帧不重渲（新渲=0）只补编码（编码复用<2）。"""
        case = write_case("case9")
        out, cache = TMP / "out9", TMP / "cache9"
        self.assertEqual(run_tool(case / "timeline.json", case, out, cache).returncode, 0)
        seg = cache / FP_VERSION / "landscape" / "sc01" / "seg.mp4"
        seg.unlink()
        r = run_tool(case / "timeline.json", case, out, cache)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        s = summary(r)
        self.assertEqual(s["新渲"], {"landscape": 0, "portrait": 0})
        self.assertEqual(s["复用"], {"landscape": 2, "portrait": 2})
        self.assertEqual(s["编码复用"], {"landscape": 1, "portrait": 2})
        self.assertTrue(seg.is_file())
        self.assertTrue((out / "horizontal.mp4").is_file())

    def test_10_tts_missing_audio_fails(self):
        """tts 缺音轨 / 音轨文件不存在 → 失败退出，绝不 -shortest 截画面。"""
        case = write_case("case10")
        out, cache = TMP / "out10", TMP / "cache10"
        tl = copy.deepcopy(TIMELINE)
        tl["meta"]["narration"] = "tts"
        for s in tl["sentences"]:
            s["source"] = "measured"
        tl_path = case / "timeline-tts.json"
        tl_path.write_text(json.dumps(tl, ensure_ascii=False), encoding="utf-8")
        r = run_tool(tl_path, case, out, cache)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("meta.audio", r.stdout)
        self.assertFalse((out / "horizontal.mp4").exists(), "缺音轨不应产片")
        tl["meta"]["audio"] = "missing.wav"
        tl_path.write_text(json.dumps(tl, ensure_ascii=False), encoding="utf-8")
        r = run_tool(tl_path, case, out, cache)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("音轨文件不存在", r.stdout)

    def test_11_tts_audio_apad_and_aac_at(self):
        """tts 足时音轨：画面不截（时长≈7.5s），aac/aac_at 双声道实测码率达标。"""
        case = write_case("case11")
        out, cache = TMP / "out11", TMP / "cache11"
        tl = copy.deepcopy(TIMELINE)
        tl["meta"]["narration"] = "tts"
        tl["meta"]["audio"] = "voice.wav"
        for s in tl["sentences"]:
            s["source"] = "measured"
        tl_path = case / "timeline-tts.json"
        tl_path.write_text(json.dumps(tl, ensure_ascii=False), encoding="utf-8")
        # 8 秒音轨（足长于 7.5 秒画面）：-t 停在画面帧总时长，不截画面
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=8",
                        "-ar", "48000", "-ac", "1", str(case / "voice.wav")],
                       capture_output=True, text=True, check=True)
        r = run_tool(tl_path, case, out, cache)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        info = probe(out / "horizontal.mp4")
        self.assertAlmostEqual(float(info["format"]["duration"]), 7.5, delta=0.25,
                               msg="足时音轨下画面不应被截")
        audios = [s for s in info["streams"] if s.get("codec_type") == "audio"]
        self.assertEqual(len(audios), 1, "应有 1 条音轨")
        self.assertEqual(audios[0]["codec_name"], "aac")
        self.assertEqual(audios[0].get("channels"), 2)
        # 编码按可用能力选：aac_at→256k（实测≥250k），原生 aac→320k（实测≥310k）
        self.assertGreaterEqual(int(audios[0].get("bit_rate", 0)), 250000,
                                "aac 双声道实测码率应 ≥250kbps")

    def test_12_tts_insufficient_audio_fails(self):
        """tts 音轨不足时长 → 失败退出（不允许静音补齐、不允许截断画面或靠 apad 蒙混）。"""
        case = write_case("case12")
        out, cache = TMP / "out12", TMP / "cache12"
        tl = copy.deepcopy(TIMELINE)
        tl["meta"]["narration"] = "tts"
        tl["meta"]["audio"] = "voice.wav"
        for s in tl["sentences"]:
            s["source"] = "measured"
        tl_path = case / "timeline-tts.json"
        tl_path.write_text(json.dumps(tl, ensure_ascii=False), encoding="utf-8")
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                        "-ar", "48000", "-ac", "1", str(case / "voice.wav")],
                       capture_output=True, text=True, check=True)
        r = run_tool(tl_path, case, out, cache)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("音轨时长不足", r.stdout)
        self.assertFalse((out / "horizontal.mp4").exists(), "音轨不足不应产片")

    def test_13_coordinate_missing_triggers_rerender(self):
        """逐帧坐标 json 缺失（PNG 在）→ 该帧必须重渲，不能因 PNG 存在跳过导致 jsonl 缺行。"""
        case = write_case("case13")
        out, cache = TMP / "out13", TMP / "cache13"
        self.assertEqual(run_tool(case / "timeline.json", case, out, cache).returncode, 0)
        seg = cache / FP_VERSION / "landscape" / "sc01"
        jf = sorted(seg.glob("*.json"))[10]
        jf.unlink()  # 只删逐帧坐标，PNG 保留
        r = run_tool(case / "timeline.json", case, out, cache)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(jf.is_file(), "缺失的逐帧 json 应重建")
        rows = [json.loads(l) for l in (out / "horizontal.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 225, "jsonl 不应缺帧")


def main():
    ensure_tmp()
    try:
        result = unittest.main(exit=False, verbosity=2)
        ok = result.result.wasSuccessful()
    finally:
        pass
    if ok:
        shutil.rmtree(TMP, ignore_errors=True)  # 成功只清理自己
        print("临时目录已清理:", TMP)
    else:
        print("测试失败，临时目录保留供排查:", TMP)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
