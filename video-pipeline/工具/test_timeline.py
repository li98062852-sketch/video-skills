#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_timeline.py — 时间轴.py 正反例测试（纯标准库 unittest + 子进程）。

运行： python3 test_timeline.py     （在 工具/ 目录内）
临时目录：默认 remake/_selftest/tmp_test_<uuid8>（唯一命名，绝不删除已有目录；成功后只清理自己，
失败保留供排查）；用 TIMELINE_SELFTEST_ROOT 可指定自测根。
外部夹具用 RAG_SOURCE / STYLE_FIXTURE_ROOT 显式指定；缺件时只跳过对应用例并明确报告，不写任何固定副本。
"""
import copy, json, os, re, shutil, subprocess, sys, unittest, uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
TL = HERE / "时间轴.py"
TEACH_EXAMPLE = HERE / "教学示例.json"
ROOT = HERE.parent.parent
SELFTEST = (Path(os.environ["TIMELINE_SELFTEST_ROOT"]).resolve()
            if os.environ.get("TIMELINE_SELFTEST_ROOT") else ROOT / "remake" / "_selftest")
# 外部内容单原件：只认 RAG_SOURCE，未设置则相关内容用例明确跳过（不内置任何真实副本）
RAG_SOURCE = (Path(os.environ["RAG_SOURCE"]).resolve() if os.environ.get("RAG_SOURCE")
              else Path("<未设置 RAG_SOURCE>"))
# 新版完整包夹具（只读；环境变量优先，含 fixture-style 的 style.json/技术实现规范/examples）
STYLE_FIXTURE = (Path(os.environ["STYLE_FIXTURE_ROOT"]).resolve()
                 if os.environ.get("STYLE_FIXTURE_ROOT")
                 else SELFTEST / "style-bridge" / "D" / "official-styles")
PY = sys.executable or "python3"

# 唯一临时目录：绝不 rmtree 已有目录；created=False 表示因碰撞放弃时不得删除
_tmp_name = "tmp_test_" + uuid.uuid4().hex[:8]
TMP = SELFTEST / _tmp_name
_tmp_created = False


def ensure_tmp():
    global _tmp_created
    if _tmp_created:
        return
    if TMP.exists():  # 唯一名碰撞（概率趋零）：换名，绝不删除已有目录
        global TMP_NAME_OK
        raise RuntimeError(f"临时目录已存在，拒绝复用或删除：{TMP}")
    TMP.mkdir(parents=True)
    _tmp_created = True


def base():
    """合规样例（正例基准）。"""
    return {
        "meta": {"title": "演示片", "fps": 30, "narration": "tts", "style": "grid-black-ai",
                 "total_seconds": 16.0,
                 "landscape": {"width": 1920, "height": 1080},
                 "portrait": {"width": 1080, "height": 1920}},
        "sentences": [
            {"id": "s01", "text": "三个八，三秒钟记住这个工具", "start": 0.0, "end": 3.2, "source": "measured"},
            {"id": "s02", "text": "第一步，打开GPT-SoVITS", "start": 3.2, "end": 7.5, "source": "measured"},
            {"id": "s03", "text": "第二步，上传你的参考音频", "start": 7.5, "end": 12.0, "source": "measured"},
            {"id": "s04", "text": "最后点导出，成品就出来了", "start": 12.0, "end": 15.6, "source": "measured"}],
        "chapters": [{"title": "开场", "first_sentence": "s01"},
                     {"title": "收尾", "first_sentence": "s04"}],
        "shots": [
            {"id": "sc01", "sentences": ["s01"], "function": "承诺痛点",
             "description": "黑底大字「3 个 8」居中弹入",
             "action_result": "念到「三个八」时大字弹入",
             "layout": {"landscape": {"text": "标题居中", "start": 0.0, "end": 3.2},
                        "portrait": {"text": "标题上移避让底部UI", "start": 0.0, "end": 3.2}}},
            {"id": "sc02", "sentences": ["s02"], "function": "步骤演示",
             "description": "GPT-SoVITS 界面从右滑入，红框标注开关",
             "action_result": "念到「打开」时界面滑入",
             "layout": {"landscape": {"text": "界面占右2/3"}, "portrait": {"text": "界面全宽下移"}}},
            {"id": "sc03", "sentences": ["s03", "s04"], "function": "结论收束",
             "description": "导出按钮高亮，勾形盖章落下",
             "action_result": "念到「导出」时打勾",
             "layout": {"landscape": {"text": "按钮居中放大"}, "portrait": {"text": "按钮居中字幕上移"}}}],
        "terms": [{"canonical": "GPT-SoVITS", "aliases": ["GPT SoVITS", "gpt sovits"]}]
    }


def run(*args):
    return subprocess.run([PY, str(TL), *map(str, args)], capture_output=True, text=True, timeout=60, cwd=HERE)


def write_src(name, data):
    d = TMP / "src"
    d.mkdir(parents=True, exist_ok=True)
    f = d / name
    f.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return f


def content_list(sentences, chapters=None):
    """造一份内容单（> 引用行 = 口播句），供 plan / check --approved 测试。"""
    lines = ["# 测试内容单", ""]
    groups = chapters or [(None, sentences)]
    for title, group in groups:
        lines += ([f"## 章节｜{title}", ""] if title else [])
        lines += ["### 口播文案", ""]
        lines += [f"> {s}" for s in group]
        lines += ["### 画面设计", "> 画面里的示例文字绝不能混入旁白", ""]
    return "\n".join(lines) + "\n"


def style_content_list(value, extra=None, sentences=("第一句。", "第二句。")):
    """造带 01 视频基本信息模块与「风格」行的内容单；extra=附加章节行（如 03 字幕表）。"""
    lines = ["# 测试内容单", "", "## 01 视频基本信息", "",
             "| 字段 | 内容 |", "| --- | --- |", "| 视频标题 | 夹具片 |",
             "| 风格（库内 slug 或「待确认」） | %s |" % value, ""]
    lines += list(extra or []) + [""]
    lines += ["## 02 口播文案", ""] + ["> " + s for s in sentences]
    return "\n".join(lines) + "\n"


def write_text(name, text):
    d = TMP / "src"
    d.mkdir(parents=True, exist_ok=True)
    f = d / name
    f.write_text(text, encoding="utf-8")
    return f


def with_timeline_meta(proj):
    """给 plan 输出补齐 meta / shots，使 merge 后的 timeline.json 能通过 validate。"""
    out = copy.deepcopy(proj)
    n = len(out["sentences"])
    out["meta"] = {"title": "测试片", "fps": 30, "narration": "tts", "style": "grid-black-ai",
                   "total_seconds": n * 3.0,
                   "landscape": {"width": 1920, "height": 1080},
                   "portrait": {"width": 1080, "height": 1920}}
    out["shots"] = [
        {"id": f"sc{i:02d}", "sentences": [s["id"]], "function": "讲解推进",
         "description": "口播对应画面正常呈现", "action_result": "念到关键处画面同步出现",
         "layout": {"landscape": {"text": "标题居中"}, "portrait": {"text": "标题上移"}}}
        for i, s in enumerate(out["sentences"], 1)]
    return out


def measured_from(proj, step=3.0):
    return {"sentences": [
        {"id": s["id"], "text": s["text"], "start": i * step, "end": (i + 1) * step, "source": "measured"}
        for i, s in enumerate(proj["sentences"])]}


def chain(approved_text, name="chain", step=3.0):
    """write approved -> plan -> (+meta/shots) -> measured -> merge -> timeline.json；返回路径。"""
    ap = write_text(f"{name}_approved.md", approved_text)
    proj_json = TMP / f"{name}_proj.json"
    tl = TMP / f"{name}_timeline.json"
    for stale in (proj_json, tl):  # plan 拒绝覆盖已存在 --out：测试复用同名路径时先清旧产物
        if stale.exists():
            stale.unlink()
    r = run("plan", ap, "--out", proj_json)
    assert r.returncode == 0, r.stdout + r.stderr
    proj = with_timeline_meta(json.loads(proj_json.read_text(encoding="utf-8")))
    proj_json.write_text(json.dumps(proj, ensure_ascii=False, indent=2), encoding="utf-8")
    meas = write_src(f"{name}_measured.json", measured_from(proj, step))
    tl = TMP / f"{name}_timeline.json"
    r = run("merge", proj_json, meas, "--out", tl)
    assert r.returncode == 0, r.stdout + r.stderr
    return ap, proj_json, meas, tl


# ---------- 表格口播稿 × 一对多 SRT（无 timeline.json 的成品形态）----------
TABLE_SENTENCES = [s["text"] for s in base()["sentences"]]

def table_script():
    rows = ["| # | 文本 |", "|---|---|"]
    rows += [f"| {i} | {t} |" for i, t in enumerate(TABLE_SENTENCES, 1)]
    return "\n".join(rows) + "\n"

def one_to_many_srt(split_first=True):
    """第1句拆成两条 cue（一对多），其余一句一条；split_first=False 时改坏文字。"""
    t1, t2, t3, t4 = TABLE_SENTENCES
    half = len(t1) // 2
    cues = [
        (0.0, 1.5, t1[:half]),
        (1.5, 3.2, t1[half:]),
        (3.2, 7.5, t2),
        (7.5, 12.0, t3),
        (12.0, 15.6, t4),
    ]
    if not split_first:
        cues[0] = (0.0, 1.5, "三个九，" + t1[half:])
    out = []
    for i, (st, en, text) in enumerate(cues, 1):
        out += [str(i), _fmt(st) + " --> " + _fmt(en), text, ""]
    return "\n".join(out)

def _fmt(t):
    s = int(t)
    return "%02d:%02d:%02d,%03d" % (s // 3600, s % 3600 // 60, s % 60, int(round((t - s) * 1000)))


class TimelineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ensure_tmp()


    def gen(self, data, name="t.json"):
        src = write_src(name, data)
        out = TMP / "out"
        r = run("generate", src, "--dir", out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return src, out


    def expect_fail(self, data, keyword, name="bad.json"):
        src = write_src(name, data)
        r = run("check", src)
        self.assertEqual(r.returncode, 1, f"应报错却通过:\n{r.stdout}")
        self.assertIn(keyword, r.stdout, f"应含「{keyword}」:\n{r.stdout}")


    # ---------- 正例 ----------
    def test_01_generate_and_check(self):
        src, out = self.gen(base())
        for name in ("structure.md", "storyboard.md", "口播稿.md", "字幕.srt", "发布章节.md"):
            self.assertTrue((out / name).is_file(), f"缺 {name}")
        r = run("check", src)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("0–480", r.stdout)  # 16.0s * 30fps，帧连续
        r = run("check", src, "--dir", out)
        self.assertEqual(r.returncode, 0, r.stdout)
        r = run("verify-docs", src, out / "口播稿.md", out / "字幕.srt")
        self.assertEqual(r.returncode, 0, r.stdout)
        srt = (out / "字幕.srt").read_text(encoding="utf-8")
        self.assertIn("三个八，三秒钟记住这个工具", srt)
        chap = (out / "发布章节.md").read_text(encoding="utf-8")
        self.assertIn("00:12.00 收尾", chap)


    def test_02_cache_key_and_affected(self):
        b = base()
        src = write_src("t.json", b)
        r = run("cache-key", src)
        self.assertEqual(r.returncode, 0, r.stdout)
        keys = json.loads(r.stdout)
        self.assertEqual(len(keys["shots"]), 3)


        m = copy.deepcopy(b)
        m["shots"][1]["description"] = "GPT-SoVITS 界面从左滑入，蓝框标注开关"
        r = run("affected", src, write_src("m1.json", m))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(json.loads(r.stdout)["affected"], ["sc02"])


        m = copy.deepcopy(b)
        m["sentences"][1]["start"] = 3.4  # 移动切点：sc01 帧尾与 sc02 帧头同变
        for side in ("landscape", "portrait"):  # 布局时间同步到新切点（横竖时间随同源推导）
            m["shots"][0]["layout"][side]["end"] = 3.4
        r = run("affected", src, write_src("m2.json", m))
        self.assertEqual(r.returncode, 0, r.stdout)
        aff = json.loads(r.stdout)["affected"]
        self.assertIn("sc01", aff)
        self.assertIn("sc02", aff)
        self.assertNotIn("sc03", aff)


    def test_03_rag_example_generate_check(self):
        """教学示例.json 可直接 generate 且 check 通过。"""
        self.assertTrue(TEACH_EXAMPLE.is_file(), "缺 教学示例.json")
        out = TMP / "rag_out"
        r = run("generate", TEACH_EXAMPLE, "--dir", out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for name in ("structure.md", "storyboard.md", "口播稿.md", "字幕.srt", "发布章节.md"):
            self.assertTrue((out / name).is_file(), f"缺 {name}")
        r = run("check", TEACH_EXAMPLE, "--dir", out)
        self.assertEqual(r.returncode, 0, r.stdout)


    # ---------- 表格口播稿 × 一对多 SRT（check-product）----------
    def _product(self, name="prod1"):
        d = TMP / "products" / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "口播稿.md").write_text(table_script(), encoding="utf-8")
        (d / "字幕.srt").write_text(one_to_many_srt(), encoding="utf-8")
        return d


    def test_10_cross_check_table_one_to_many(self):
        """表格口播稿 × 一对多拆字幕：全文按序核对通过。"""
        d = self._product()
        r = run("check-product", TMP / "products")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(d.name, r.stdout)


    def test_11_cross_check_text_drift(self):
        d = self._product("drift")
        (d / "字幕.srt").write_text(one_to_many_srt(split_first=False), encoding="utf-8")
        r = run("check-product", TMP / "products")
        self.assertEqual(r.returncode, 1)
        self.assertIn("文字漂移", r.stdout)


    def test_12_cross_check_time_overlap(self):
        d = self._product("overlap")
        srt = one_to_many_srt().replace("00:00:01,500 --> 00:00:03,200", "00:00:01,000 --> 00:00:03,200")
        (d / "字幕.srt").write_text(srt, encoding="utf-8")
        r = run("check-product", TMP / "products")
        self.assertEqual(r.returncode, 1)
        self.assertIn("重叠", r.stdout)


    def test_13_missing_deliverable_script_only(self):
        """只有口播稿（缺字幕）= 缺件，返回 1。"""
        d = TMP / "products" / "scriptonly"
        d.mkdir(parents=True, exist_ok=True)
        (d / "口播稿.md").write_text(table_script(), encoding="utf-8")
        r = run("check-product", TMP / "products")
        self.assertEqual(r.returncode, 1)
        self.assertIn("缺件", r.stdout)


    def test_14_empty_dir_returns_1(self):
        """空目录没有任何交付物 = 未找到，返回 1。"""
        empty = TMP / "emptyproduct"
        empty.mkdir(parents=True, exist_ok=True)
        r = run("check-product", empty)
        self.assertEqual(r.returncode, 1)
        self.assertIn("未找到任何交付物", r.stdout)


    def _strict_dir(self, name="strictfull"):
        """齐全的正式交付目录（全部非空、横竖配对），供 --strict 系列测试用。"""
        d = TMP / "products" / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "口播稿.md").write_text(table_script(), encoding="utf-8")
        (d / "字幕.srt").write_text(one_to_many_srt(), encoding="utf-8")
        for n in ("README.md", "素材登记表.md", "bgm-清单.md", "演示-内容单.md", "metadata.md"):
            (d / n).write_text(f"# {n}\n占位内容，非空。", encoding="utf-8")
        for n in ("A_横版.mp4", "A_竖版.mp4", "封面-横版.jpg", "封面-竖版.jpg"):
            (d / n).write_bytes(b"x")
        return d


    def test_15_strict_pass_and_missing_mp4(self):
        """--strict：清单齐全（全部非空、横竖配对）通过；缺竖版 mp4 报「正式交付缺件」。"""
        d = self._strict_dir()
        r = run("check-product", d, "--strict")
        self.assertEqual(r.returncode, 0, r.stdout)


        (d / "A_竖版.mp4").unlink()
        r = run("check-product", d, "--strict")
        self.assertEqual(r.returncode, 1)
        self.assertIn("正式交付缺件", r.stdout)
        self.assertIn("各≥1", r.stdout)  # 唯一竖版被删 → 走「横竖各≥1」分支


    def test_16_strict_empty_file(self):
        """--strict：空文件必须拦下。"""
        d = self._strict_dir("strempty")
        (d / "README.md").write_text("", encoding="utf-8")
        r = run("check-product", d, "--strict")
        self.assertEqual(r.returncode, 1)
        self.assertIn("空文件", r.stdout)


    def test_17_strict_pair_naming(self):
        """--strict：两张同横版（无竖名）与横竖数量不一都要拦。"""
        d = self._strict_dir("strboth")
        (d / "封面-竖版.jpg").rename(d / "封面-横版2.jpg")
        r = run("check-product", d, "--strict")
        self.assertEqual(r.returncode, 1)
        self.assertIn("各≥1", r.stdout)
        d = self._strict_dir("strcount")
        (d / "A_横版2.mp4").write_bytes(b"x")   # 2 横 1 竖
        r = run("check-product", d, "--strict")
        self.assertEqual(r.returncode, 1)
        self.assertIn("数量不一", r.stdout)


    def test_17b_official_pair_naming(self):
        """--strict：官方规范命名（横竖其余字段不同、封面扩展名同变、4K）逐个配对通过。"""
        for name, mp4h, mp4v in (("strofficial", "成片-横版-B站-1920x1080.mp4", "成片-竖版-抖音-1080x1920.mp4"),
                                 ("str4k", "成片-横版-B站-3840x2160.mp4", "成片-竖版-抖音-2160x3840.mp4")):
            d = self._strict_dir(name)
            (d / "A_横版.mp4").rename(d / mp4h)
            (d / "A_竖版.mp4").rename(d / mp4v)
            (d / "封面-横版.jpg").rename(d / "封面-横版-1920x1080.png")
            (d / "封面-竖版.jpg").rename(d / "封面-竖版-1080x1920.png")
            r = run("check-product", d, "--strict")
            self.assertEqual(r.returncode, 0, f"{mp4h} 应通过:\n{r.stdout}")


    def test_18_strict_new_items(self):
        """--strict：bgm-清单 / *内容单 缺失要拦。"""
        d = self._strict_dir("strbgm")
        (d / "bgm-清单.md").unlink()
        r = run("check-product", d, "--strict")
        self.assertEqual(r.returncode, 1)
        self.assertIn("bgm-清单.md", r.stdout)
        d = self._strict_dir("strdan")
        (d / "演示-内容单.md").unlink()
        r = run("check-product", d, "--strict")
        self.assertEqual(r.returncode, 1)
        self.assertIn("内容单", r.stdout)


    def test_19_strict_needs_dir(self):
        """check --strict 无 --dir：报错返回 2。"""
        src = write_src("t.json", base())
        r = run("check", src, "--strict")
        self.assertEqual(r.returncode, 2)
        self.assertIn("--strict 需要 --dir", r.stdout)


    def test_20_doc_drift_check(self):
        """check --dir：structure/storyboard/发布章节 手改未同步 = 漂移。"""
        for fname, tag in (("structure.md", "结构漂移"), ("storyboard.md", "分镜漂移"), ("发布章节.md", "章节漂移")):
            src, out = self.gen(base())
            f = out / fname
            f.write_text(f.read_text(encoding="utf-8") + "\n手改未同步\n", encoding="utf-8")
            r = run("check", src, "--dir", out)
            self.assertEqual(r.returncode, 1, f"{fname} 手改应报错:\n{r.stdout}")
            self.assertIn(tag, r.stdout)


    def test_21_number_boundary(self):
        """数字漂移：ASCII 数字须独立出现——画面「50」不得命中句中「500」。"""
        d = base()
        d["sentences"][0]["text"] = "累计500次实验足够入门"
        d["shots"][0]["description"] = "屏幕显示50条记录弹入"
        self.expect_fail(d, "数字漂移")
        d = base()
        d["sentences"][0]["text"] = "做出50条记录就够入门"
        d["shots"][0]["description"] = "屏幕显示50条记录弹入"
        src = write_src("ok50.json", d)
        r = run("check", src)
        self.assertEqual(r.returncode, 0, r.stdout)


    # ---------- 反例（源 JSON）----------
    def test_20_missing_sentence_ref(self):
        d = base(); d["shots"][0]["sentences"] = ["s99"]
        self.expect_fail(d, "漏句")


    def test_21_uncovered_sentence(self):
        d = base(); d["shots"][2]["sentences"] = ["s04"]
        self.expect_fail(d, "漏镜")


    def test_22_duplicate_ref(self):
        d = base(); d["shots"][1]["sentences"] = ["s01"]
        self.expect_fail(d, "重复")


    def test_23_disorder(self):
        d = base(); d["shots"][0]["sentences"] = ["s02"]; d["shots"][1]["sentences"] = ["s01"]
        self.expect_fail(d, "错序")


    def test_24_overlap(self):
        d = base(); d["sentences"][1]["start"] = 3.0
        self.expect_fail(d, "重叠")


    def test_25_out_of_bounds(self):
        d = base(); d["sentences"][3]["end"] = 20.0
        self.expect_fail(d, "越界")


    def test_26_tts_needs_measured(self):
        d = base(); d["sentences"][0]["source"] = "estimated"
        self.expect_fail(d, "实测")


    def test_27_function_too_long(self):
        d = base(); d["shots"][0]["function"] = "这是一个远远超过十二个字的功能标签说明文字"
        self.expect_fail(d, "12 字")


    def test_28_term_drift(self):
        d = base(); d["shots"][1]["description"] = "GPT SoVITS 界面滑入，红框标注开关"
        self.expect_fail(d, "术语漂移")


    def test_29_number_drift(self):
        d = base(); d["shots"][0]["description"] = "黑底大字「42」居中弹入"
        self.expect_fail(d, "数字漂移")


    def test_30_layout_time_mismatch(self):
        d = base(); d["shots"][0]["layout"]["landscape"]["end"] = 4.0
        self.expect_fail(d, "横竖时间不一")


    def test_31_missing_deliverable(self):
        src, out = self.gen(base())
        (out / "字幕.srt").unlink()
        r = run("check", src, "--dir", out)
        self.assertEqual(r.returncode, 1)
        self.assertIn("缺件", r.stdout)


    def test_32_verify_docs_drift(self):
        src, out = self.gen(base())
        script = out / "口播稿.md"
        script.write_text(script.read_text(encoding="utf-8").replace("打开GPT-SoVITS", "打开好GPT-SoVITS"),
                          encoding="utf-8")
        r = run("verify-docs", src, script, out / "字幕.srt")
        self.assertEqual(r.returncode, 1)
        self.assertIn("文字漂移", r.stdout)


        # 复原后改 SRT 时间
        self.gen(base())
        srt = out / "字幕.srt"
        srt.write_text(srt.read_text(encoding="utf-8").replace("00:00:03,200 --> 00:00:07,500",
                                                               "00:00:03,700 --> 00:00:07,500"),
                       encoding="utf-8")
        r = run("verify-docs", src, out / "口播稿.md", srt)
        self.assertEqual(r.returncode, 1)
        self.assertIn("时间漂移", r.stdout)


    # ---------- 问题2：plan / merge / check --approved ----------
    @unittest.skipUnless(RAG_SOURCE.is_file(), f"缺 RAG 内容单（用 RAG_SOURCE 指定只读原件）：{RAG_SOURCE}")
    def test_40_plan_real_content_list(self):
        """真实 RAG 内容单：70 句/8 章，画面示例与概述不混入，末句 CTA 正确。"""
        out = TMP / "rag_plan.json"
        r = run("plan", RAG_SOURCE, "--out", out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        p = json.loads(out.read_text(encoding="utf-8"))
        s = p["sentences"]
        self.assertEqual(len(s), 70)
        self.assertEqual(len(p["chapters"]), 8)
        self.assertEqual(s[0]["id"], "s01")
        self.assertEqual([x["id"] for x in s], ["s%02d" % i for i in range(1, 71)])
        src_text = RAG_SOURCE.read_text(encoding="utf-8")
        for x in s:
            self.assertIn(x["text"], src_text, "口播句必须逐句出自原稿引用行")
        self.assertTrue(s[-1]["text"].endswith("。"))
        self.assertEqual([c["first_sentence"] for c in p["chapters"]],
                         ["s01", "s04", "s15", "s23", "s31", "s38", "s50", "s67"])
        joined = "|".join(x["text"] for x in s)
        for bad in ("概述", "画面", "复述"):
            self.assertNotIn(bad, joined, f"不应混入「{bad}」")
        self.assertEqual(p["source"]["mode"], "content-list")
        self.assertEqual(len(p["source"]["sha256"]), 64)

    def test_41_plan_plain_script(self):
        """普通逐句稿：每行一句，去行首编号 / 列表标记 / 句ID 前缀。"""
        ap = write_text("plain.txt", "1. 第一句话。\n- 第二句话。\n* 第三句话。\ns04 第四句话。\n\n")
        out = TMP / "plain_plan.json"
        r = run("plan", ap, "--out", out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        p = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual([x["text"] for x in p["sentences"]],
                         ["第一句话。", "第二句话。", "第三句话。", "第四句话。"])
        self.assertEqual(p["source"]["mode"], "plain")

    def test_42_plan_excludes_visual_examples(self):
        """内容单里「画面设计」的 > 引用行不得混入口播。"""
        ap = write_text("visual.md", content_list(["第一句。", "第二句。"]))
        out = TMP / "visual_plan.json"
        r = run("plan", ap, "--out", out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        texts = [x["text"] for x in json.loads(out.read_text(encoding="utf-8"))["sentences"]]
        self.assertEqual(texts, ["第一句。", "第二句。"])
        self.assertFalse(any("画面里的示例文字" in t for t in texts))

    def test_43_chain_positive_with_approved_and_dir(self):
        """全链路 plan->merge->check --approved，且 --approved 可与 --dir 并用。"""
        sents = ["为什么报销标准答不对？", "明明涨到了600元却只说500元。", "这就是答案。"]
        ap, proj, meas, tl = chain(content_list(sents))
        r = run("check", tl, "--approved", ap)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = TMP / "chain_docs"
        r = run("generate", tl, "--dir", out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = run("check", tl, "--dir", out, "--approved", ap)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = json.loads(tl.read_text(encoding="utf-8"))
        self.assertEqual([x["source"] for x in data["sentences"]], ["measured"] * 3)

    def test_44_merge_id_mismatch(self):
        """实测缺句ID / 多出ID 必须拒绝，且不写盘。"""
        ap, proj, meas, tl = chain(content_list(["第一句。", "第二句。"]))
        m = json.loads(meas.read_text(encoding="utf-8"))
        m["sentences"][1]["id"] = "s99"
        bad = write_src("meas_bad_id.json", m)
        out = TMP / "merge_bad_id.json"
        r = run("merge", proj, bad, "--out", out)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("实测缺句ID", r.stdout)
        self.assertIn("实测多出ID", r.stdout)
        self.assertFalse(out.exists())

    def test_45_merge_text_mismatch(self):
        """实测文字与项目不符必须拒绝。"""
        ap, proj, meas, tl = chain(content_list(["第一句。", "第二句。"]))
        m = json.loads(meas.read_text(encoding="utf-8"))
        m["sentences"][0]["text"] = "完全不同的句子。"
        bad = write_src("meas_bad_text.json", m)
        out = TMP / "merge_bad_text.json"
        r = run("merge", proj, bad, "--out", out)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("文字不符", r.stdout)
        self.assertFalse(out.exists())

    def test_46_approved_extra_in_timeline(self):
        """内容单删掉一句 -> timeline 多出该句 -> 报「增句」。"""
        sents = ["第一句。", "第二句。", "第三句。"]
        ap, proj, meas, tl = chain(content_list(sents))
        bad = write_text("approved_missing_line.md", content_list(["第一句。", "第三句。"]))
        r = run("check", tl, "--approved", bad)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("增句", r.stdout)

    def test_47_approved_missing_in_timeline(self):
        """内容单多出一句 -> timeline 漏句 -> 报「漏句」。"""
        sents = ["第一句。", "第二句。", "第三句。"]
        ap, proj, meas, tl = chain(content_list(sents))
        bad = write_text("approved_extra_line.md", content_list(["第一句。", "第二句。", "第三句。", "多出来的一句。"]))
        r = run("check", tl, "--approved", bad)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("漏句", r.stdout)

    def test_48_approved_number_drift(self):
        """数字被改（600->500）必须报「改数字」。"""
        sents = ["明明涨到了600元。", "第二句正常。"]
        ap, proj, meas, tl = chain(content_list(sents))
        bad = write_text("approved_num.md", content_list(["明明涨到了500元。", "第二句正常。"]))
        r = run("check", tl, "--approved", bad)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("改数字", r.stdout)

    def test_49_approved_disorder(self):
        """两句文字互换 -> 报「错序」。"""
        sents = ["第一句内容。", "第二句内容完全不同。"]
        ap, proj, meas, tl = chain(content_list(sents))
        bad = write_text("approved_disorder.md", content_list([sents[1], sents[0]]))
        r = run("check", tl, "--approved", bad)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("错序", r.stdout)

    def test_50_approved_cta_drift(self):
        """末句 CTA 被改必须报「CTA 不符」。"""
        sents = ["第一句。", "这就是 RAG，检索增强生成。"]
        ap, proj, meas, tl = chain(content_list(sents))
        bad = write_text("approved_cta.md", content_list(["第一句。", "换成了别的结尾口号。"]))
        r = run("check", tl, "--approved", bad)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("CTA 不符", r.stdout)

    def test_51_merge_requires_valid_timeline(self):
        """project.json 没补 meta/shots 时 merge 不写盘（validate 不过）。"""
        ap = write_text("novalid_approved.md", content_list(["第一句。", "第二句。"]))
        proj_json = TMP / "novalid_proj.json"
        r = run("plan", ap, "--out", proj_json)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        proj = json.loads(proj_json.read_text(encoding="utf-8"))
        meas = write_src("novalid_meas.json", measured_from(proj))
        out = TMP / "novalid_timeline.json"
        r = run("merge", proj_json, meas, "--out", out)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertFalse(out.exists())
    @unittest.skipUnless(RAG_SOURCE.is_file(), f"缺 RAG 内容单（用 RAG_SOURCE 指定只读原件）：{RAG_SOURCE}")
    def test_52_plan_title(self):
        """plan 自动提取标题：真实内容单取「| 视频标题 |」表行；无表时取首个一级标题。"""
        out = TMP / "title_plan.json"
        r = run("plan", RAG_SOURCE, "--out", out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        p = json.loads(out.read_text(encoding="utf-8"))
        src = RAG_SOURCE.read_text(encoding="utf-8")
        row = re.search(r"\|\s*视频标题\s*\|\s*(.*?)\s*\|", src)
        self.assertIsNotNone(row, "内容单缺「| 视频标题 |」行")
        self.assertEqual(p["meta"]["title"], row.group(1))
        ap = write_text("title_h1.md", "# 我的小片子" + chr(10) + chr(10) + "### 口播文案" + chr(10) + chr(10) + "> 第一句。" + chr(10))
        out2 = TMP / "title_plan2.json"
        r = run("plan", ap, "--out", out2)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        p2 = json.loads(out2.read_text(encoding="utf-8"))
        self.assertEqual(p2["meta"]["title"], "我的小片子")
        self.assertIn("第一句。", [x["text"] for x in p2["sentences"]])

    def test_53_plan_refuses_overwrite(self):
        """plan --out 已存在：拒绝覆盖（返回 2），原文件不被改动。"""
        ap = write_text("ow_approved.md", content_list(["第一句。"]))
        out = TMP / "ow_proj.json"
        out.write_text('{"sentences": []}', encoding="utf-8")
        r = run("plan", ap, "--out", out)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("拒绝覆盖", r.stdout)
        self.assertEqual(out.read_text(encoding="utf-8"), '{"sentences": []}')

    # ---------- 风格行：01 模块解析、--style 库校验与自定义根 ----------
    def test_60_style_line_legacy_no_flag(self):
        """旧用法（不给 --style）不因风格行报错：候选/库外照常 plan，meta 不塞 style。"""
        for name, value in (("s60_cand.md", "候选：黑底大字快剪 / 炭黑"),
                            ("s60_custom.md", "我的自创风格")):
            ap = write_text(name, style_content_list(value))
            out = TMP / (name + ".json")
            r = run("plan", ap, "--out", out)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertNotIn("风格绑定", r.stdout)
            self.assertNotIn("style", json.loads(out.read_text(encoding="utf-8"))["meta"])

    def test_61_style_conflict_and_candidate(self):
        ap = write_text("s61_single.md", style_content_list("A · 黑底大字快剪型"))
        r = run("plan", ap, "--style", "b-cream-cards", "--out", TMP / "s61_a.json")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("风格冲突", r.stdout)
        self.assertIn("a-black-boldcut", r.stdout)
        ap = write_text("s61_cand.md", style_content_list("候选：黑底大字快剪 / 炭黑"))
        out = TMP / "s61_b.json"
        r = run("plan", ap, "--style", "a-black-boldcut", "--out", out)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("候选不能静默绑定", r.stdout)
        self.assertFalse(out.exists())

    def test_62_style_fuzzy_text_and_other_modules(self):
        """不明文本（「不要奶油卡片」）不得被子串猜成 B；01 之外的「字幕风格」行不参与。"""
        ap = write_text("s62_nomatch.md", style_content_list("不要奶油卡片"))
        out = TMP / "s62_a.json"
        r = run("plan", ap, "--style", "b-cream-cards", "--out", out)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("无法识别", r.stdout)
        self.assertFalse(out.exists())
        extra = ["## 03 字幕与排版", "", "| 字段 | 内容 |", "| --- | --- |",
                 "| 字幕风格 | b-cream-cards |"]
        ap = write_text("s62_sub.md", style_content_list("待确认（制片端列库选）", extra=extra))
        out = TMP / "s62_b.json"
        r = run("plan", ap, "--style", "b-cream-cards", "--out", out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["meta"]["style"], "b-cream-cards")

    @unittest.skipUnless((STYLE_FIXTURE / "fixture-style" / "style.json").is_file(),
                         f"缺新版完整包夹具（用 STYLE_FIXTURE_ROOT 指定库根）：{STYLE_FIXTURE}")
    def test_63_style_custom_root_full_package(self):
        """新版完整包（fixture-style）：--styles-root 指向该库时列库/绑定通过，别的风格冲突拒绝。"""
        r = run("styles", "--styles-root", STYLE_FIXTURE)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("[增量] fixture-style", r.stdout)
        ap = write_text("s63_fix.md", style_content_list("fixture-style"))
        out = TMP / "s63_a.json"
        r = run("plan", ap, "--style", "fixture-style", "--styles-root", STYLE_FIXTURE, "--out", out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["meta"]["style"], "fixture-style")
        out = TMP / "s63_b.json"
        r = run("plan", ap, "--style", "a-black-boldcut", "--styles-root", STYLE_FIXTURE, "--out", out)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("风格冲突", r.stdout)
        self.assertFalse(out.exists())

    @unittest.skipUnless((STYLE_FIXTURE / "fixture-style").is_dir(),
                         f"缺新版完整包夹具（用 STYLE_FIXTURE_ROOT 指定库根）：{STYLE_FIXTURE}")
    def test_64_style_incomplete_package_rejected(self):
        """新版包不完整（五件齐全但 style.json/examples 不合规）：不列库，plan --style 报原因、不写盘。"""
        src = STYLE_FIXTURE / "fixture-style"
        root = TMP / "incroot"
        d = root / "broken-style"
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)
        for name in ("theme.json", "规范简版.md", "规范完整.md", "组件动效清单.md", "技术实现规范.md"):
            shutil.copyfile(src / name, d / name)
        reg = json.loads((src / "_registration.json").read_text(encoding="utf-8"))
        reg["slug"] = "broken-style"
        (d / "_registration.json").write_text(json.dumps(reg, ensure_ascii=False), encoding="utf-8")
        (d / "style.json").write_text('{"schema": "not-video-style"}', encoding="utf-8")
        r = run("styles", "--styles-root", root)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("未通过校验", r.stdout)
        self.assertIn("broken-style", r.stdout)
        self.assertNotIn("[增量] broken-style", r.stdout)
        ap = write_text("s64.md", style_content_list("broken-style"))
        out = TMP / "s64.json"
        r = run("plan", ap, "--style", "broken-style", "--styles-root", root, "--out", out)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("通过校验的增量风格", r.stdout)
        self.assertIn("examples/manifest.json", r.stdout)
        self.assertFalse(out.exists())


if __name__ == "__main__":
    res = unittest.main(verbosity=2, exit=False).result
    if res.wasSuccessful() and _tmp_created:
        shutil.rmtree(TMP, ignore_errors=True)  # 只删自己创建的唯一目录
    elif not res.wasSuccessful():
        print(f"[提示] 有用例失败，临时目录保留在 {TMP} 供排查")
    sys.exit(0 if res.wasSuccessful() else 1)
