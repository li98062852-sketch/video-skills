#!/usr/bin/env python3
"""vsa.py v0.3 回归测试 · 仅标准库 unittest。临时文件落在调用者工作目录或 VSA_TEST_TMP 指定目录，不写安装目录。"""
import copy
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import warnings

VSA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vsa.py")
# 临时文件跟随调用者工作目录（或 VSA_TEST_TMP 指定的隔离目录），
# 不写入 Skill 安装目录；解压到任意位置都能独立运行。
SELFTEST = os.path.abspath(os.environ.get("VSA_TEST_TMP") or os.path.join(os.getcwd(), ".vsa-test-tmp"))
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"


def run(*args, timeout=110):
    p = subprocess.run([sys.executable, VSA] + list(args), stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def base_candidate():
    dim = {}
    for i, k in enumerate(["01_定位","02_叙事","03_文案","04_镜头","05_视觉","06_构图",
                           "07_动画","08_剪辑","09_字幕","10_素材","11_声音","12_视听协同"]):
        dim[k] = {"classification": "实测", "evidence_id": "E%03d" % (i + 1),
                  "timecode": "0.%03d" % (i + 10), "value": "维度%d结论" % (i + 1)}
    rules = []
    for name in ["定位","叙事","文案","视觉","布局","镜头","动画","素材","字幕","声音","节奏","组件","示例正误","验收"]:
        rules.append({"name": name, "rule": name + "具体规则", "applies_when": "适用条件说明",
                      "forbids": "禁项说明", "horizontal": "横版布局说明", "vertical": "竖版布局说明"})
    return {
        "schema_version": "vsa-candidate-v0.2", "slug": "test-style", "style_name": "测试风格",
        "created": "2026-01-01", "version": "v0.1", "reviewer": "人工审核员",
        "review_status": "approved", "approved": True, "technical_acceptance": True,
        "manual_review_note": "人工语义审核通过",
        "source_samples": ["samples/h.mp4", "samples/v.mp4"],
        "rounds": {"R1_整片": "定位与主张", "R2_分段": ["段一", "段二"],
                   "R3_逐秒": {"secondtable_ref": "evidence/secondtable.md", "cut_count": 2, "info_event_count": 3},
                   "R4_关键帧": {"keyframes_ref": "evidence/keyframes.md"},
                   "R5_跨片归纳": "稳定/条件/偶然结论"},
        "dimensions": dim,
        "features": [
            {"id": "F01", "description": "稳定项", "scope": "稳定", "classification": "实测", "evidence_id": "F001", "timecode": "0.100"},
            {"id": "F02", "description": "条件项", "scope": "条件", "classification": "推断", "evidence_id": "E001", "timecode": "0.200"},
            {"id": "F03", "description": "偶然项", "scope": "偶然", "classification": "实测", "evidence_id": "F003", "timecode": "0.300"}],
        "tokens": {k: "#123456" for k in ["page","surface","field","text","muted","accent","border"]},
        "fonts": "SANS 主标题/正文，MONO 数字",
        "component_cards": ["证据卡片", "时间线卡"],
        "animation_specs": [{"component": "证据卡片", "trigger": "出现", "duration": "0.4s",
                             "easing": "ease-out", "enter": "淡入", "exit": "淡出"}],
        "rules": rules, "anti_examples_checked": True,
        "pilot_horizontal": "pilots/horizontal.mp4", "pilot_vertical": "pilots/vertical.mp4",
        "private_evidence_root": "private",
        "score": {"视觉辨识":15,"色字":10,"构图":10,"动画":15,"剪辑":15,"视听":15,"素材":10,"声音":5,"横竖":5},
        "notes": ""}


class VsaV03Test(unittest.TestCase):
    def test_null_review_and_missing_evidence(self):
        c = base_candidate()
        c["manual_review_note"] = None
        del c["dimensions"]["01_定位"]["evidence_id"]
        p = self.write_candidate(c, "null-review.json")
        rc, out, _ = run("candidate", "validate", p, "--mode", "strict")
        self.assertNotEqual(rc, 0)
        errors = json.loads(out)["errors"]
        self.assertTrue(any("人工审核记录" in e for e in errors))
        self.assertTrue(any("evidence_id" in e for e in errors))

    @classmethod
    def setUpClass(cls):
        os.makedirs(SELFTEST, exist_ok=True)
        cls.tmp = tempfile.mkdtemp(prefix="vsa-v03-test-", dir=SELFTEST)
        cls.pilot_dir = os.path.join(cls.tmp, "pilots")
        os.makedirs(cls.pilot_dir, exist_ok=True)
        for name, size in [("horizontal", "160x90"), ("vertical", "90x160")]:
            subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i",
                            "testsrc=size=%s:rate=2" % size, "-frames:v", "4", "-c:v",
                            "libx264", "-pix_fmt", "yuv420p",
                            os.path.join(cls.pilot_dir, name + ".mp4")], check=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        cls.samples_dir = os.path.join(cls.tmp, "samples")
        os.makedirs(cls.samples_dir, exist_ok=True)
        # 两份样本必须内容不同：v.mp4 用竖版，不能复制横版
        shutil.copy(os.path.join(cls.pilot_dir, "horizontal.mp4"), os.path.join(cls.samples_dir, "h.mp4"))
        shutil.copy(os.path.join(cls.pilot_dir, "vertical.mp4"), os.path.join(cls.samples_dir, "v.mp4"))
        cls.evidence = os.path.join(cls.tmp, "evidence")
        os.makedirs(cls.evidence, exist_ok=True)
        for n in ("secondtable.md", "keyframes.md"):
            with open(os.path.join(cls.evidence, n), "w", encoding="utf-8") as f:
                f.write("# 证据骨架\n| s000 | 0.000-0.999 | F00001 | 否 | 人工语义结论 | 01 | E001 |\n")
        os.makedirs(os.path.join(cls.tmp, "private"), exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def write_candidate(self, c, name="candidate.json"):
        p = os.path.join(self.tmp, name)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(c, f, ensure_ascii=False)
        return p

    def styles(self):
        return os.path.join(self.tmp, "styles_" + self._testMethodName)

    def test_01_probe_real_video(self):
        rc, out, err = run("probe", os.path.join(self.pilot_dir, "horizontal.mp4"), "--ffprobe", FFPROBE)
        self.assertEqual(rc, 0, err)
        d = json.loads(out)
        self.assertEqual((d["width"], d["height"]), (160, 90))

    def test_02_frames_scale_and_manifest(self):
        d = os.path.join(self.tmp, "frames")
        rc, out, err = run("frames", os.path.join(self.pilot_dir, "horizontal.mp4"), "--dir", d,
                           "--fps", "2", "--scale", "--ffmpeg", FFMPEG, "--ffprobe", FFPROBE)
        self.assertEqual(rc, 0, err)
        with open(os.path.join(d, "manifest.json"), encoding="utf-8") as fh:
            m = json.load(fh)
        self.assertGreater(m["frame_count"], 0)
        self.assertTrue(m["frames"][0]["id"].startswith("F"))

    def test_03_keyframes_and_secondtable(self):
        d = os.path.join(self.tmp, "frames")
        mf = os.path.join(d, "manifest.json")
        kf = os.path.join(self.evidence, "keyframes2.md")
        rc, out, err = run("keyframes", "--manifest", mf, "--out", kf, "--every", "2")
        self.assertEqual(rc, 0, err)
        st = os.path.join(self.evidence, "secondtable2.md")
        rc, out, err = run("secondtable", "--manifest", mf, "--out", st)
        self.assertEqual(rc, 0, err)
        with open(st, encoding="utf-8") as fh:
            self.assertIn("切镜点", fh.read())

    def test_reject_external_reference_before_registration(self):
        c = base_candidate()
        c["manual_review_note"] = "审核通过，详见 second-by-second/说明.md"
        rc, _, err = run("register", self.write_candidate(c), "--styles", self.styles(),
                         "--approve", "--reviewer", "人工审核员")
        self.assertEqual(rc, 2, err)
        self.assertIn("外部引用", err)
        self.assertFalse(os.path.exists(self.styles()))

    def test_04_full_valid_register_then_theme_load(self):
        c = base_candidate()
        p = self.write_candidate(c)
        st = self.styles()
        rc, out, err = run("register", p, "--styles", st, "--approve", "--reviewer", "人工审核员")
        self.assertEqual(rc, 0, err)
        self.assertIn("REGISTER_OK", out)
        with open(os.path.join(st, "test-style", "theme.json"), encoding="utf-8") as fh:
            theme = json.load(fh)
        self.assertEqual(len(theme), 7)
        with open(os.path.join(st, "test-style", "_registration.json"), encoding="utf-8") as fh:
            receipt = json.load(fh)
        self.assertTrue(receipt["approved"])
        self.assertEqual(receipt["score"], 100)
        self.assertFalse(receipt["rehearsal"])
        for text in [receipt[k] for k in ("slug", "style_name")]:
            self.assertTrue("/Users/" not in text and "/tmp/" not in text)
        with open(os.path.join(st, "test-style", "规范完整.md"), encoding="utf-8") as fh:
            full = fh.read()
        self.assertIn("执行规范（14 项", full)
        self.assertNotIn("evidence/secondtable.md", full)
        self.assertNotIn("evidence/keyframes.md", full)
        self.assertIn("cut_count: 2", full)
        self.assertIn("视觉辨识", full)
        self.assertIn("字体", full)
        self.assertNotIn("{component}", full)
        # 自包含校验：七色均为合法十六进制色值，不依赖任何外部组件库。
        import re as _re
        self.assertTrue(all(_re.fullmatch(r"#[0-9a-fA-F]{6}", v) for v in theme.values()))

    def test_05_missing_evidence_and_wrong_pilot_direction(self):
        c = base_candidate()
        bad = copy.deepcopy(c)
        bad["pilot_horizontal"] = "pilot_vertical.mp4"
        bad["pilot_vertical"] = "pilot_horizontal.mp4"
        shutil.copy(os.path.join(self.pilot_dir, "horizontal.mp4"), os.path.join(self.tmp, "pilot_horizontal.mp4"))
        shutil.copy(os.path.join(self.pilot_dir, "vertical.mp4"), os.path.join(self.tmp, "pilot_vertical.mp4"))
        p = self.write_candidate(bad, "bad_direction.json")
        rc, out, err = run("register", p, "--styles", self.styles(), "--approve", "--reviewer", "人工审核员")
        self.assertEqual(rc, 2)
        self.assertIn("方向错误", err)
        bad2 = copy.deepcopy(c)
        bad2["rounds"]["R3_逐秒"]["secondtable_ref"] = "不存在.md"
        p2 = self.write_candidate(bad2, "missing.json")
        rc, out, err = run("register", p2, "--styles", self.styles(), "--approve", "--reviewer", "人工审核员")
        self.assertEqual(rc, 2)
        self.assertIn("逐秒表不存在", err)

    def test_06_approval_bypass_and_bad_scores(self):
        c = base_candidate()
        p = self.write_candidate(c, "no_approve.json")
        rc, out, err = run("register", p, "--styles", self.styles(), "--reviewer", "人工审核员")
        self.assertEqual(rc, 2)
        self.assertIn("--approve", err)
        bad = copy.deepcopy(c)
        bad["score"]["声音"] = -1
        bad["approved"] = "true"
        p2 = self.write_candidate(bad, "bad_score.json")
        rc, out, err = run("score", p2)
        self.assertEqual(rc, 1)
        rc, out, err = run("register", p2, "--styles", self.styles(), "--approve", "--reviewer", "人工审核员")
        self.assertEqual(rc, 2)
        self.assertIn("非 true", err)

    def test_07_duplicate_evidence_and_samples(self):
        c = base_candidate()
        c["dimensions"]["02_叙事"]["evidence_id"] = c["dimensions"]["01_定位"]["evidence_id"]
        c["dimensions"]["02_叙事"]["timecode"] = c["dimensions"]["01_定位"]["timecode"]
        c["source_samples"] = ["samples/h.mp4", "samples/h.mp4"]
        p = self.write_candidate(c, "dup.json")
        rc, out, err = run("register", p, "--styles", self.styles(), "--approve", "--reviewer", "人工审核员")
        self.assertEqual(rc, 2)
        self.assertIn("证据 ID+时码重复", err)
        self.assertIn("样本内容重复", err)

    def test_08_placeholder_residue_rejected(self):
        c = base_candidate()
        c["rules"][0]["rule"] = "TODO 待补"
        p = self.write_candidate(c, "placeholder.json")
        rc, out, err = run("candidate", "validate", p)
        self.assertEqual(rc, 1)
        self.assertTrue(any("执行规范" in e for e in json.loads(out)["errors"]))

    def test_09_collision_and_no_overwrite(self):
        c = base_candidate()
        p = self.write_candidate(c, "collide.json")
        st = self.styles()
        os.makedirs(st)
        with open(os.path.join(st, "test-style.md"), "w") as f:
            f.write("已存在")
        rc, out, err = run("register", p, "--styles", st, "--approve", "--reviewer", "人工审核员")
        self.assertEqual(rc, 2)
        self.assertIn("撞名", err)
        with open(os.path.join(st, "test-style.md")) as f:
            self.assertEqual(f.read(), "已存在")

    def test_10_rollback_keeps_backup(self):
        c = base_candidate()
        p = self.write_candidate(c, "rollback.json")
        st = self.styles()
        run("register", p, "--styles", st, "--approve", "--reviewer", "人工审核员")
        rc, out, err = run("rollback", "--styles", st, "--slug", "test-style")
        self.assertEqual(rc, 0, err)
        self.assertFalse(os.path.exists(os.path.join(st, "test-style")))
        self.assertTrue(any("rolled-back" in x for x in os.listdir(st)))

    def test_11_status_and_score_views(self):
        c = base_candidate()
        p = self.write_candidate(c, "status.json")
        rc, out, err = run("status", p)
        self.assertEqual(rc, 0, err)
        self.assertIn("候选状态", out)
        rc, out, err = run("score", p, "--view", "table")
        self.assertEqual(rc, 0, err)
        self.assertIn("评分总表", out)

    def test_12_write_guard_candidate_init(self):
        out = os.path.join(self.tmp, "init-twice.json")
        rc, _, err = run("candidate", "init", out, "--slug", "guard-style")
        self.assertEqual(rc, 0, err)
        rc, _, err = run("candidate", "init", out, "--slug", "guard-style")
        self.assertEqual(rc, 2)
        self.assertIn("拒绝覆盖", err)
        rc, _, err = run("candidate", "init", out, "--slug", "guard-style", "--force")
        self.assertEqual(rc, 0, err)

    def test_13_frames_stale_guard(self):
        d = os.path.join(self.tmp, "frames-guard")
        v = os.path.join(self.pilot_dir, "vertical.mp4")
        rc, _, err = run("frames", v, "--dir", d, "--fps", "2", "--ffmpeg", FFMPEG, "--ffprobe", FFPROBE)
        self.assertEqual(rc, 0, err)
        rc, _, err = run("frames", v, "--dir", d, "--fps", "2", "--ffmpeg", FFMPEG, "--ffprobe", FFPROBE)
        self.assertEqual(rc, 2)
        self.assertIn("拒绝混用", err)
        rc, _, err = run("frames", v, "--dir", d, "--fps", "2", "--ffmpeg", FFMPEG, "--ffprobe", FFPROBE, "--force")
        self.assertEqual(rc, 0, err)

    def test_14_pilot_overwrite_guard(self):
        d = os.path.join(self.tmp, "pilot-guard")
        rc, _, err = run("pilot", "--dir", d, "--ffmpeg", FFMPEG)
        self.assertEqual(rc, 0, err)
        rc, _, err = run("pilot", "--dir", d, "--ffmpeg", FFMPEG)
        self.assertEqual(rc, 2)
        self.assertIn("拒绝覆盖", err)
        rc, _, err = run("pilot", "--dir", d, "--ffmpeg", FFMPEG, "--force")
        self.assertEqual(rc, 0, err)

    def test_15_sample_content_dedup(self):
        c = base_candidate()
        dup = os.path.join(self.samples_dir, "h-copy.mp4")
        shutil.copy(os.path.join(self.samples_dir, "h.mp4"), dup)
        c["source_samples"] = ["samples/h.mp4", "samples/h-copy.mp4"]
        p = self.write_candidate(c, "dup-content.json")
        rc, _, err = run("register", p, "--styles", self.styles(), "--approve", "--reviewer", "人工审核员")
        self.assertEqual(rc, 2)
        self.assertIn("内容重复", err)

    def test_16_decode_first_frame_helper(self):
        spec = importlib.util.spec_from_file_location("vsa_under_test", VSA)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        ok, _ = mod.decode_first_frame(os.path.join(self.pilot_dir, "horizontal.mp4"), FFMPEG)
        self.assertTrue(ok)
        bad = os.path.join(self.tmp, "garbage.mp4")
        with open(bad, "wb") as f:
            f.write(b"this is not a decodable video")
        ok2, _ = mod.decode_first_frame(bad, FFMPEG)
        self.assertFalse(ok2)

    def test_17_rule_names_unique(self):
        c = base_candidate()
        c["rules"][1]["name"] = c["rules"][0]["name"]
        p = self.write_candidate(c, "dup-rule.json")
        rc, _, err = run("register", p, "--styles", self.styles(), "--approve", "--reviewer", "人工审核员")
        self.assertEqual(rc, 2)
        self.assertIn("名称不得重复", err)

    def test_18_rollback_guards(self):
        c = base_candidate()
        p = self.write_candidate(c, "rollback-guard.json")
        st = self.styles()
        self.assertEqual(run("register", p, "--styles", st, "--approve", "--reviewer", "人工审核员")[0], 0)
        # (a) 软链目录拒绝
        link = os.path.join(st, "linkstyle")
        os.symlink(os.path.join(st, "test-style"), link)
        rc, _, err = run("rollback", "--styles", st, "--slug", "linkstyle")
        self.assertEqual(rc, 2)
        self.assertIn("软链", err)
        os.remove(link)
        # (b) 非本工具收据拒绝
        rp = os.path.join(st, "test-style", "_registration.json")
        with open(rp, encoding="utf-8") as fh:
            good = fh.read()
        with open(rp, "w", encoding="utf-8") as f:
            f.write(json.dumps({"schema": "foreign", "slug": "test-style", "approved": True, "score": 100}))
        rc, _, err = run("rollback", "--styles", st, "--slug", "test-style")
        self.assertEqual(rc, 2)
        self.assertIn("非本工具收据", err)
        with open(rp, "w", encoding="utf-8") as f:
            f.write(good)
        # (c) 已有备份不覆盖，改用递增后缀
        from datetime import date
        stamp = date.today().isoformat()
        first_bak = os.path.join(st, "test-style.rolled-back-" + stamp)
        os.makedirs(first_bak, exist_ok=True)
        marker = os.path.join(first_bak, "MARKER")
        with open(marker, "w") as f:
            f.write("do-not-overwrite")
        rc, out, err = run("rollback", "--styles", st, "--slug", "test-style")
        self.assertEqual(rc, 0, err)
        with open(marker) as f:
            self.assertEqual(f.read(), "do-not-overwrite")
        self.assertTrue(os.path.isdir(os.path.join(st, "test-style.rolled-back-" + stamp + "-2")))

    def test_19_rehearsal_marker(self):
        c = base_candidate()
        c["slug"] = "rehearsal-style"
        p = self.write_candidate(c, "rehearsal.json")
        st = self.styles()
        rc, _, err = run("register", p, "--styles", st, "--approve", "--reviewer", "人工审核员", "--rehearsal")
        self.assertEqual(rc, 0, err)
        with open(os.path.join(st, "rehearsal-style", "_registration.json"), encoding="utf-8") as f:
            self.assertTrue(json.load(f)["rehearsal"] is True)



    # ===== v0.4 复审小修正反例测试 =====
    def test_20_feature_id_required_unique(self):
        c = base_candidate()
        c["features"][1]["id"] = c["features"][0]["id"]
        p = self.write_candidate(c, "dup-feat-id.json")
        rc, out, err = run("candidate", "validate", p, "--mode", "strict")
        d = json.loads(out)
        self.assertTrue(any("特征 ID 重复" in e for e in d["errors"]), d)
        c2 = base_candidate()
        del c2["features"][0]["id"]
        p2 = self.write_candidate(c2, "missing-feat-id.json")
        rc, out, err = run("candidate", "validate", p2, "--mode", "draft")
        d = json.loads(out)
        self.assertTrue(any("缺 id" in e for e in (d["errors"] + d["warnings"])), d)

    def test_21_draft_single_and_strict_two_samples(self):
        c = base_candidate()
        c["source_samples"] = ["samples/h.mp4"]
        c["features"] = [{"id":"F01","description":"偶然项","scope":"偶然",
                           "classification":"推断","evidence_id":"E001","timecode":"0.100"}]
        p = self.write_candidate(c, "single-draft.json")
        rc, out, err = run("candidate", "validate", p, "--mode", "draft")
        d = json.loads(out)
        self.assertFalse(any("至少 2 份" in e for e in d["errors"]), d)
        self.assertFalse(any("缺少稳定类特征" in e for e in d["errors"]), d)
        rc, out, err = run("candidate", "validate", p, "--mode", "strict")
        d = json.loads(out)
        self.assertTrue(any("至少 2 份" in e or "缺少稳定类特征" in e for e in d["errors"]), d)

    def test_22_profile_removed_wizard_runs(self):
        rc, out, err = run("profile", "init", "x", "--out", "y")
        self.assertNotEqual(rc, 0)
        outp = os.path.join(self.tmp, "wizard.json")
        stdin = "\n".join(["wiz-style", "向导风格", "审核人", "samples/h.mp4",
                            "samples/v.mp4", "pilots/horizontal.mp4", "pilots/vertical.mp4", ""])
        p = subprocess.run([sys.executable, VSA, "wizard", "--out", outp], input=stdin,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                           encoding="utf-8", errors="replace", timeout=110)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(os.path.isfile(outp))

    def test_23_frames_invalid_range_and_no_delete(self):
        v = os.path.join(self.pilot_dir, "horizontal.mp4")
        for j, args in enumerate((["--fps","0"], ["--fps","-1"], ["--start","-1"],
                     ["--start","5","--end","5"], ["--start","5","--end","3"])):
            d = os.path.join(self.tmp, "frames-bad-" + str(j))
            rc, out, err = run("frames", v, "--dir", d, "--ffmpeg", FFMPEG, "--ffprobe", FFPROBE, *args)
            self.assertEqual(rc, 2, (args, out, err))
        d = os.path.join(self.tmp, "frames-force")
        self.assertEqual(run("frames", v, "--dir", d, "--fps", "2", "--ffmpeg", FFMPEG, "--ffprobe", FFPROBE)[0], 0)
        user_file = os.path.join(d, "USER_DATA.txt")
        with open(user_file, "w", encoding="utf-8") as f: f.write("keep-me")
        rc, out, err = run("frames", v, "--dir", d, "--fps", "2", "--ffmpeg", FFMPEG, "--ffprobe", FFPROBE, "--force")
        self.assertEqual(rc, 0, err)
        self.assertTrue(os.path.isfile(user_file), "--force 不得删除用户文件")
        self.assertTrue(any(x.startswith(".backup") for x in os.listdir(d)), "旧帧应备份而非删除")

    def test_24_secondtable_real_window(self):
        v = os.path.join(self.pilot_dir, "horizontal.mp4")
        d = os.path.join(self.tmp, "frames-win")
        rc, out, err = run("frames", v, "--dir", d, "--fps", "2", "--start", "0.5",
                           "--ffmpeg", FFMPEG, "--ffprobe", FFPROBE)
        self.assertEqual(rc, 0, err)
        mf = os.path.join(d, "manifest.json")
        st = os.path.join(self.evidence, "secondtable-win.md")
        rc, out, err = run("secondtable", "--manifest", mf, "--out", st)
        self.assertEqual(rc, 0, err)
        with open(st, encoding="utf-8") as fh: content = fh.read()
        self.assertIn("0.500", content, content)
        self.assertIn("实际首末采样帧", content)



class VsaV05Test(unittest.TestCase):
    """v0.5：implementation 统一实现参数（候选 v0.3）、register 扩展输出（收据 v0.4）、
    preview 预演导出、pilot --candidate 内容卡、export-examples 参考示例。"""

    @classmethod
    def setUpClass(cls):
        os.makedirs(SELFTEST, exist_ok=True)
        cls.tmp = tempfile.mkdtemp(prefix="vsa-v05-test-", dir=SELFTEST)
        cls.pilot_dir = os.path.join(cls.tmp, "pilots")
        os.makedirs(cls.pilot_dir, exist_ok=True)
        for name, size in [("horizontal", "160x90"), ("vertical", "90x160")]:
            subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i",
                            "testsrc=size=%s:rate=2" % size, "-frames:v", "4", "-c:v",
                            "libx264", "-pix_fmt", "yuv420p",
                            os.path.join(cls.pilot_dir, name + ".mp4")], check=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        cls.samples_dir = os.path.join(cls.tmp, "samples")
        os.makedirs(cls.samples_dir, exist_ok=True)
        shutil.copy(os.path.join(cls.pilot_dir, "horizontal.mp4"),
                    os.path.join(cls.samples_dir, "h.mp4"))
        shutil.copy(os.path.join(cls.pilot_dir, "vertical.mp4"),
                    os.path.join(cls.samples_dir, "v.mp4"))
        cls.evidence = os.path.join(cls.tmp, "evidence")
        os.makedirs(cls.evidence, exist_ok=True)
        for n in ("secondtable.md", "keyframes.md"):
            with open(os.path.join(cls.evidence, n), "w", encoding="utf-8") as f:
                f.write("# 证据骨架\n| s000 | 0.000-0.999 | F00001 | 否 | 人工语义结论 | 01 | E001 |\n")
        os.makedirs(os.path.join(cls.tmp, "private"), exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def write_candidate(self, c, name="candidate.json"):
        p = os.path.join(self.tmp, name)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(c, f, ensure_ascii=False)
        return p

    def styles(self):
        d = os.path.join(self.tmp, "styles_" + self._testMethodName)
        os.makedirs(d, exist_ok=True)
        return d

    def impl_candidate(self):
        c = base_candidate()
        c["schema_version"] = "vsa-candidate-v0.3"
        c["features"][0]["description"] = "左右对比布局"
        c["component_cards"] = ["证据卡片", "时间线卡", "对比卡"]
        c["implementation"] = {
            "layout": {"cardRadius": 24, "cardPadding": 32, "cardGap": 16, "evidence_ref": "E006"},
            "typography": {"titleSize": 72, "bodySize": 32, "evidence_ref": "E005"},
            "animation": {"enterDuration": 0.4, "exitDuration": 0.3, "staggerDelay": 0.1,
                          "easing": "easeOutCubic", "evidence_ref": "E007"},
            "camera": {"zoomScale": 1.05, "zoomDuration": 0.6, "evidence_ref": "E004"},
            "rhythm": {"minShotDuration": 1.2, "maxShotDuration": 6.0,
                       "informationInterval": 4.0, "evidence_ref": "E008"},
            "bindings": {"对比": "对比卡"}}
        return c

    def expect_errors(self, path, mode="draft"):
        rc, out, _ = run("candidate", "validate", path, "--mode", mode)
        self.assertNotEqual(rc, 0)
        return json.loads(out)["errors"]

    def test_25_impl_valid_draft_and_strict(self):
        p = self.write_candidate(self.impl_candidate())
        rc, out, err = run("candidate", "validate", p, "--mode", "draft")
        self.assertEqual(rc, 0, out + err)
        rc, out, err = run("candidate", "validate", p, "--mode", "strict")
        self.assertEqual(rc, 0, out + err)

    def test_26_impl_missing_and_extra_keys(self):
        c = self.impl_candidate(); del c["implementation"]["layout"]
        errs = self.expect_errors(self.write_candidate(c, "impl-missing.json"))
        self.assertTrue(any("implementation 缺字段" in e and "layout" in e for e in errs), errs)
        c = self.impl_candidate(); c["implementation"]["foo"] = 1
        errs = self.expect_errors(self.write_candidate(c, "impl-extra.json"))
        self.assertTrue(any("implementation 多余字段" in e and "foo" in e for e in errs), errs)
        c = self.impl_candidate(); c["implementation"]["camera"]["zoomExtra"] = 1
        errs = self.expect_errors(self.write_candidate(c, "impl-sub-extra.json"))
        self.assertTrue(any("implementation.camera 多余字段" in e for e in errs), errs)

    def test_27_impl_bad_values(self):
        def bad(mut, name):
            c = self.impl_candidate(); mut(c["implementation"])
            errs = self.expect_errors(self.write_candidate(c, name))
            self.assertTrue(errs, name)
            return errs
        self.assertTrue(any("easing" in e for e in
                            bad(lambda i: i["animation"].update(easing="bounce"), "impl-easing.json")))
        self.assertTrue(any("布尔" in e for e in
                            bad(lambda i: i["animation"].update(enterDuration=True), "impl-bool.json")))
        self.assertTrue(any("implementation.camera.zoomScale" in e for e in
                            bad(lambda i: i["camera"].update(zoomScale=1.5), "impl-range.json")))
        self.assertTrue(any("implementation.layout.cardPadding" in e for e in
                            bad(lambda i: i["layout"].update(cardPadding=-5), "impl-neg.json")))
        self.assertTrue(any("NaN" in e for e in
                            bad(lambda i: i["layout"].update(cardPadding=float("nan")), "impl-nan.json")))
        self.assertTrue(any("titleSize" in e for e in
                            bad(lambda i: i["typography"].update(titleSize=16), "impl-typo.json")))
        self.assertTrue(any("minShotDuration" in e for e in
                            bad(lambda i: i["rhythm"].update(minShotDuration=6.0,
                                maxShotDuration=1.2), "impl-rhythm.json")))

    def test_28_impl_on_v02_rejected(self):
        c = base_candidate()
        c["implementation"] = {"layout": {"cardRadius": 1, "cardPadding": 1, "cardGap": 1}}
        errs = self.expect_errors(self.write_candidate(c, "impl-v02.json"))
        self.assertTrue(any("vsa-candidate-v0.3" in e for e in errs), errs)

    def test_29_impl_null_rejected(self):
        c = self.impl_candidate(); c["implementation"] = None
        errs = self.expect_errors(self.write_candidate(c, "impl-null.json"))
        self.assertTrue(any("implementation 不得为 null" in e for e in errs), errs)

    def test_30_impl_evidence_strict_only(self):
        c = self.impl_candidate()
        for grp in c["implementation"]:
            if isinstance(c["implementation"][grp], dict):
                c["implementation"][grp].pop("evidence_ref", None)
        p = self.write_candidate(c, "impl-noref.json")
        rc, out, err = run("candidate", "validate", p, "--mode", "draft")
        self.assertEqual(rc, 0, out + err)
        errs = self.expect_errors(p, "strict")
        self.assertTrue(any("缺 evidence_ref" in e for e in errs), errs)
        c = self.impl_candidate(); c["implementation"]["layout"]["evidence_ref"] = "E999"
        errs = self.expect_errors(self.write_candidate(c, "impl-badref.json"), "strict")
        self.assertTrue(any("未命中候选证据" in e for e in errs), errs)

    def test_31_impl_bindings_strict(self):
        c = self.impl_candidate(); c["implementation"]["bindings"] = {"对比": "不存在卡"}
        errs = self.expect_errors(self.write_candidate(c, "impl-bindval.json"), "strict")
        self.assertTrue(any("component_cards" in e for e in errs), errs)
        c = self.impl_candidate(); c["implementation"]["bindings"] = {"没有语义": "对比卡"}
        errs = self.expect_errors(self.write_candidate(c, "impl-bindkey.json"), "strict")
        self.assertTrue(any("未命中候选语义" in e for e in errs), errs)

    def test_32_register_v04_receipt_and_rollback(self):
        styles = self.styles()
        p = self.write_candidate(self.impl_candidate())
        rc, out, err = run("register", p, "--approve", "--reviewer", "人工审核员",
                           "--styles", styles)
        self.assertEqual(rc, 0, out + err)
        target = os.path.join(styles, "test-style")
        with open(os.path.join(target, "_registration.json"), encoding="utf-8") as f:
            receipt = json.load(f)
        self.assertEqual(receipt["schema"], "vsa-receipt-v0.4")
        self.assertEqual(receipt["impl_schema"], "video-style/1")
        self.assertEqual(receipt["extras"], ["style.json", "技术实现规范.md"])
        with open(os.path.join(target, "style.json"), encoding="utf-8") as f:
            style = json.load(f)
        self.assertEqual(set(style), {"schema", "slug", "version", "layout", "typography",
                                      "animation", "camera", "rhythm", "bindings"})
        self.assertEqual(style["schema"], "video-style/1")
        self.assertEqual(set(style["layout"]), {"cardRadius", "cardPadding", "cardGap"})
        self.assertEqual(style["bindings"], {"对比": "对比卡"})
        with open(os.path.join(target, "技术实现规范.md"), encoding="utf-8") as f:
            doc = f.read()
        self.assertIn("cardRadius", doc)
        self.assertIn("easeOutCubic", doc)
        self.assertIn("对比卡", doc)
        rc, out, err = run("rollback", "--styles", styles, "--slug", "test-style")
        self.assertEqual(rc, 0, out + err)
        self.assertFalse(os.path.isdir(target))

    def test_33_register_old_candidate_keeps_v03(self):
        styles = self.styles()
        p = self.write_candidate(base_candidate())
        rc, out, err = run("register", p, "--approve", "--reviewer", "人工审核员",
                           "--styles", styles)
        self.assertEqual(rc, 0, out + err)
        target = os.path.join(styles, "test-style")
        with open(os.path.join(target, "_registration.json"), encoding="utf-8") as f:
            receipt = json.load(f)
        self.assertEqual(receipt["schema"], "vsa-receipt-v0.3")
        self.assertFalse(os.path.isfile(os.path.join(target, "style.json")))
        self.assertFalse(os.path.isfile(os.path.join(target, "技术实现规范.md")))

    def test_34_preview_rehearsal_only(self):
        styles = self.styles()
        c = self.impl_candidate(); c["review_status"] = "draft"
        p = self.write_candidate(c, "preview-cand.json")
        slug = c["slug"]
        out_dir = os.path.join(self.tmp, slug)
        rc, out, err = run("preview", p, "--out", out_dir, "--styles", styles)
        self.assertEqual(rc, 0, out + err)
        self.assertIn("预演", out)
        for n in ("theme.json", "规范简版.md", "规范完整.md", "组件动效清单.md",
                  "style.json", "技术实现规范.md", "_preview.json"):
            self.assertTrue(os.path.isfile(os.path.join(out_dir, n)), n)
        with open(os.path.join(out_dir, "_preview.json"), encoding="utf-8") as f:
            marker = json.load(f)
        self.assertFalse(marker["approved"])
        self.assertEqual(marker["schema"], "vsa-preview-v0.5")
        self.assertEqual(set(marker["extras"]), {
            "theme.json", "规范简版.md", "规范完整.md", "组件动效清单.md",
            "style.json", "技术实现规范.md"})
        with open(os.path.join(out_dir, "theme.json"), encoding="utf-8") as f:
            theme = json.load(f)
        self.assertEqual(set(theme), set(c["tokens"]))
        rc, out, err = run("preview", p, "--out", out_dir, "--styles", styles)
        self.assertNotEqual(rc, 0)
        rc, out, err = run("preview", p, "--out", out_dir, "--styles", styles, "--force")
        self.assertEqual(rc, 0, out + err)
        rc, out, err = run("preview", p, "--out", os.path.join(self.tmp, "preview-out"),
                           "--styles", styles)
        self.assertNotEqual(rc, 0)
        self.assertIn("slug", err)
        rc, out, err = run("preview", p, "--out", os.path.join(styles, slug),
                           "--styles", styles)
        self.assertNotEqual(rc, 0)
        c2 = self.impl_candidate(); c2["review_status"] = "draft"
        del c2["implementation"]
        p2 = self.write_candidate(c2, "preview-noimpl.json")
        rc, out, err = run("preview", p2, "--out", os.path.join(self.tmp, slug))
        self.assertNotEqual(rc, 0)

    def test_35_pilot_candidate_content_cards(self):
        c = self.impl_candidate()
        p = self.write_candidate(c)
        d = os.path.join(self.tmp, "cards-pilot")
        rc, out, err = run("pilot", "--dir", d, "--candidate", p, "--ffmpeg", FFMPEG)
        self.assertEqual(rc, 0, out + err)
        self.assertIn("content-cards", out)
        for name, size in (("horizontal.mp4", (640, 360)), ("vertical.mp4", (360, 640))):
            mp4 = os.path.join(d, name)
            rc, out, err = run("probe", mp4, "--ffprobe", FFPROBE)
            self.assertEqual(rc, 0, err)
            info = json.loads(out)
            self.assertEqual((info["width"], info["height"]), size, name)
        # 取横版首帧：角像素应接近 tokens.page（#123456），证明是内容卡而非彩条
        frame = os.path.join(self.tmp, "card-frame.png")
        subprocess.run([FFMPEG, "-y", "-v", "error", "-i", os.path.join(d, "horizontal.mp4"),
                        "-frames:v", "1", frame], check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        from PIL import Image
        with Image.open(frame) as img:
            px = img.convert("RGB").getpixel((0, 0))
        page = (0x12, 0x34, 0x56)
        self.assertTrue(all(abs(a - b) <= 10 for a, b in zip(px, page)),
                        "角像素 %s 应接近 page 色 %s" % (px, page))
        c2 = self.impl_candidate(); del c2["implementation"]
        p2 = self.write_candidate(c2, "pilot-noimpl.json")
        rc, out, err = run("pilot", "--dir", os.path.join(self.tmp, "cards-pilot2"),
                           "--candidate", p2, "--ffmpeg", FFMPEG)
        self.assertNotEqual(rc, 0)

    def test_36_export_examples_flow_and_guards(self):
        styles = self.styles()
        p = self.write_candidate(self.impl_candidate())
        exdir = os.path.join(styles, "test-style", "examples")
        rc, out, err = run("export-examples", p, "--approve", "--styles", styles,
                           "--ffmpeg", FFMPEG, "--ffprobe", FFPROBE)
        self.assertEqual(rc, 0, out + err)
        with open(os.path.join(exdir, "manifest.json"), encoding="utf-8") as f:
            manifest = json.load(f)
        self.assertEqual(manifest["schema"], "style-references/1")
        self.assertEqual(len(manifest["items"]), 8)
        self.assertEqual(sorted(i["role"] for i in manifest["items"]),
                         ["end", "end", "key", "key", "motion", "motion", "opening", "opening"])
        for it in manifest["items"]:
            self.assertEqual((it["side"] in ("landscape", "portrait")), True, it)
            fp = os.path.join(exdir, it["file"])
            self.assertEqual(os.path.basename(it["file"]), it["file"], it)
            self.assertTrue(os.path.isfile(fp) and os.path.getsize(fp) > 0, fp)
        self.assertFalse(os.path.exists(exdir + ".staging"), "暂存目录应清理")
        rc, out, err = run("export-examples", p, "--approve", "--styles", styles,
                           "--ffmpeg", FFMPEG, "--ffprobe", FFPROBE)
        self.assertNotEqual(rc, 0)
        # 软链越界拒绝（独立 styles 根，避免先被 examples 已存在拦截）
        styles2 = os.path.join(self.tmp, "styles_link_" + self._testMethodName)
        os.makedirs(styles2, exist_ok=True)
        link = os.path.join(self.tmp, "link.mp4")
        if os.path.lexists(link):
            os.remove(link)
        os.symlink("/tmp/vsa-escape-target.mp4", link)
        c2 = self.impl_candidate(); c2["pilot_horizontal"] = "link.mp4"
        p2 = self.write_candidate(c2, "ex-link.json")
        rc, out, err = run("export-examples", p2, "--approve", "--styles", styles2,
                           "--ffmpeg", FFMPEG, "--ffprobe", FFPROBE)
        self.assertNotEqual(rc, 0)
        self.assertIn("软链", err, err)
        # 绝对路径拒绝
        styles3 = os.path.join(self.tmp, "styles_abs_" + self._testMethodName)
        os.makedirs(styles3, exist_ok=True)
        c3 = self.impl_candidate()
        c3["pilot_horizontal"] = os.path.join(self.pilot_dir, "horizontal.mp4")
        p3 = self.write_candidate(c3, "ex-abs.json")
        rc, out, err = run("export-examples", p3, "--approve", "--styles", styles3,
                           "--ffmpeg", FFMPEG, "--ffprobe", FFPROBE)
        self.assertNotEqual(rc, 0)
        self.assertIn("绝对路径", err, err)

    def test_37_export_examples_requires_review_and_approve(self):
        styles = self.styles()
        c = self.impl_candidate()
        p = self.write_candidate(c)
        rc, out, err = run("export-examples", p, "--styles", styles,
                           "--ffmpeg", FFMPEG, "--ffprobe", FFPROBE)
        self.assertNotEqual(rc, 0)
        self.assertIn("--approve", err, err)
        c2 = self.impl_candidate(); c2["review_status"] = "draft"
        p2 = self.write_candidate(c2, "ex-draft.json")
        rc, out, err = run("export-examples", p2, "--approve", "--styles", styles,
                           "--ffmpeg", FFMPEG, "--ffprobe", FFPROBE)
        self.assertNotEqual(rc, 0)
        self.assertIn("approved", err, err)



class VsaV06Test(unittest.TestCase):
    """复审加固：试片 commonpath 越界拒绝、slug 目录软链拒绝、唯一暂存目录不
    误删已有 .staging、试片画幅与 side 校验、重导出一致性（防串风格）、
    preview --force 只覆盖自产文件、register 悬空软链友好拒绝。"""

    @classmethod
    def setUpClass(cls):
        os.makedirs(SELFTEST, exist_ok=True)
        cls.tmp = tempfile.mkdtemp(prefix="vsa-v06-test-", dir=SELFTEST)
        cls.pilot_dir = os.path.join(cls.tmp, "pilots")
        os.makedirs(cls.pilot_dir, exist_ok=True)
        for name, size in [("horizontal", "160x90"), ("vertical", "90x160")]:
            subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i",
                            "testsrc=size=%s:rate=2" % size, "-frames:v", "4", "-c:v",
                            "libx264", "-pix_fmt", "yuv420p",
                            os.path.join(cls.pilot_dir, name + ".mp4")], check=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        cls.samples_dir = os.path.join(cls.tmp, "samples")
        os.makedirs(cls.samples_dir, exist_ok=True)
        shutil.copy(os.path.join(cls.pilot_dir, "horizontal.mp4"),
                    os.path.join(cls.samples_dir, "h.mp4"))
        shutil.copy(os.path.join(cls.pilot_dir, "vertical.mp4"),
                    os.path.join(cls.samples_dir, "v.mp4"))
        cls.evidence = os.path.join(cls.tmp, "evidence")
        os.makedirs(cls.evidence, exist_ok=True)
        for n in ("secondtable.md", "keyframes.md"):
            with open(os.path.join(cls.evidence, n), "w", encoding="utf-8") as f:
                f.write("# 证据骨架\n| s000 | 0.000-0.999 | F00001 | 否 | 人工语义结论 | 01 | E001 |\n")
        os.makedirs(os.path.join(cls.tmp, "private"), exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def write_candidate(self, c, name="candidate.json"):
        p = os.path.join(self.tmp, name)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(c, f, ensure_ascii=False)
        return p

    def styles(self):
        d = os.path.join(self.tmp, "styles_" + self._testMethodName)
        os.makedirs(d, exist_ok=True)
        return d

    def impl_candidate(self):
        c = base_candidate()
        c["schema_version"] = "vsa-candidate-v0.3"
        c["features"][0]["description"] = "左右对比布局"
        c["component_cards"] = ["证据卡片", "时间线卡", "对比卡"]
        c["implementation"] = {
            "layout": {"cardRadius": 24, "cardPadding": 32, "cardGap": 16, "evidence_ref": "E006"},
            "typography": {"titleSize": 72, "bodySize": 32, "evidence_ref": "E005"},
            "animation": {"enterDuration": 0.4, "exitDuration": 0.3, "staggerDelay": 0.1,
                          "easing": "easeOutCubic", "evidence_ref": "E007"},
            "camera": {"zoomScale": 1.05, "zoomDuration": 0.6, "evidence_ref": "E004"},
            "rhythm": {"minShotDuration": 1.2, "maxShotDuration": 6.0,
                       "informationInterval": 4.0, "evidence_ref": "E008"},
            "bindings": {"对比": "对比卡"}}
        return c

    def _export(self, p, styles):
        return run("export-examples", p, "--approve", "--styles", styles,
                   "--ffmpeg", FFMPEG, "--ffprobe", FFPROBE)

    def test_38_pilot_ref_escape_rejected(self):
        """../ 越界：ref 解析后落在候选目录外（无软链）也必须拒绝。"""
        outside = os.path.join(SELFTEST, "v06-outside-38")
        os.makedirs(outside, exist_ok=True)
        shutil.copy(os.path.join(self.pilot_dir, "horizontal.mp4"),
                    os.path.join(outside, "x.mp4"))
        c = self.impl_candidate()
        c["pilot_horizontal"] = "../v06-outside-38/x.mp4"
        p = self.write_candidate(c, "escape.json")
        rc, out, err = self._export(p, self.styles())
        self.assertNotEqual(rc, 0)
        self.assertIn("越界", err, err)

    def test_39_slug_symlink_rejected(self):
        styles = self.styles()
        os.makedirs(os.path.join(self.tmp, "link-target"), exist_ok=True)
        os.symlink(os.path.join(self.tmp, "link-target"),
                   os.path.join(styles, "test-style"))
        p = self.write_candidate(self.impl_candidate())
        rc, out, err = self._export(p, styles)
        self.assertNotEqual(rc, 0)
        self.assertIn("软链", err, err)

    def test_40_existing_examples_and_staging_guard(self):
        """目标 examples 已存在（含用户文件）一律拒绝且原文件保留；
        旧暂存目录与哨兵文件不得被清理；导出用唯一暂存。"""
        styles = self.styles()
        slugdir = os.path.join(styles, "test-style")
        staging = os.path.join(slugdir, "examples.staging")
        os.makedirs(staging, exist_ok=True)
        sentinel = os.path.join(staging, "sentinel.txt")
        with open(sentinel, "w", encoding="utf-8") as f:
            f.write("keep")
        p = self.write_candidate(self.impl_candidate())
        rc, out, err = self._export(p, styles)
        self.assertEqual(rc, 0, out + err)
        self.assertTrue(os.path.isfile(sentinel), "已有暂存目录不得清理")
        self.assertTrue(os.path.isfile(os.path.join(slugdir, "examples", "manifest.json")))
        self.assertEqual([n for n in os.listdir(slugdir)
                          if n.startswith("test-style-examples-staging-")], [],
                         "唯一暂存目录应改名不残留")

        # 目标 examples 已存在（含用户文件）：一律拒绝，不删除、不改写任何已有文件
        exdir = os.path.join(slugdir, "examples")
        note = os.path.join(exdir, "user-note.txt")
        with open(note, "w", encoding="utf-8") as f:
            f.write("user data")
        before = set(os.listdir(exdir))
        rc, out, err = self._export(p, styles)
        self.assertNotEqual(rc, 0)
        self.assertIn("拒绝覆盖", err, err)
        self.assertTrue(os.path.isfile(note), "已有 examples 不得删除或改写")
        self.assertEqual(set(os.listdir(exdir)), before, "拒绝时不得写入任何文件")
        self.assertEqual([n for n in os.listdir(slugdir)
                          if n.startswith("test-style-examples-staging-")], [],
                         "拒绝路径不得残留暂存目录")

    def test_41_side_aspect_mismatch_rejected(self):
        styles = self.styles()
        c = self.impl_candidate()
        c["pilot_horizontal"] = "pilots/vertical.mp4"
        p = self.write_candidate(c, "aspect-h.json")
        rc, out, err = self._export(p, styles)
        self.assertNotEqual(rc, 0)
        self.assertIn("画幅", err, err)
        styles2 = self.styles()
        c2 = self.impl_candidate()
        c2["pilot_vertical"] = "pilots/horizontal.mp4"
        p2 = self.write_candidate(c2, "aspect-v.json")
        rc, out, err = self._export(p2, styles2)
        self.assertNotEqual(rc, 0)
        self.assertIn("画幅", err, err)

    def test_42_registered_match_guard(self):
        """上级已登记时首次创建 examples 也须与候选 slug/version/参数一致；
        目标已存在一律拒绝且原件哈希不变（不做重导出）。"""
        styles = self.styles()
        slugdir = os.path.join(styles, "test-style")
        exdir = os.path.join(slugdir, "examples")
        style_p = os.path.join(slugdir, "style.json")
        reg_p = os.path.join(slugdir, "_registration.json")
        p = self.write_candidate(self.impl_candidate())
        rc, out, err = run("register", p, "--approve", "--reviewer", "人工审核员",
                           "--styles", styles)
        self.assertEqual(rc, 0, out + err)

        # 参数不一致：拒绝写入 examples（防串风格），不得创建目录
        c2 = self.impl_candidate()
        c2["implementation"]["layout"]["cardRadius"] = 26
        p2 = self.write_candidate(c2, "reexp-params.json")
        rc, out, err = self._export(p2, styles)
        self.assertNotEqual(rc, 0)
        self.assertIn("不一致", err, err)
        self.assertFalse(os.path.exists(exdir), "拒绝时不得创建 examples")
        # version 不一致：拒绝
        c3 = self.impl_candidate()
        c3["version"] = "v0.2"
        p3 = self.write_candidate(c3, "reexp-version.json")
        rc, out, err = self._export(p3, styles)
        self.assertNotEqual(rc, 0)
        self.assertIn("不一致", err, err)
        # 手改 style.json version 后按新版本候选导出：登记收据校验拒绝
        with open(style_p, encoding="utf-8") as f:
            original_style = f.read()
        st = json.loads(original_style)
        st["version"] = "v0.2"
        with open(style_p, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False)
        rc, out, err = self._export(p3, styles)
        self.assertNotEqual(rc, 0)
        self.assertIn("收据", err, err)
        with open(style_p, "w", encoding="utf-8") as f:
            f.write(original_style)
        # 部分登记（有 style.json 无收据）：拒绝写入 examples
        os.rename(reg_p, reg_p + ".hold")
        rc, out, err = self._export(p, styles)
        self.assertNotEqual(rc, 0)
        self.assertIn("登记收据", err, err)
        os.rename(reg_p + ".hold", reg_p)
        # 一致候选：已登记首次创建 examples 成功
        rc, out, err = self._export(p, styles)
        self.assertEqual(rc, 0, out + err)
        mf = os.path.join(exdir, "manifest.json")
        self.assertTrue(os.path.isfile(mf))
        with open(mf, encoding="utf-8") as f:
            self.assertEqual(len(json.load(f)["items"]), 8)
        # 重复导出：一律拒绝，原件哈希不变（不做重导出）
        def _hashes():
            h = {}
            for n in sorted(os.listdir(exdir)):
                fp = os.path.join(exdir, n)
                if os.path.isfile(fp):
                    with open(fp, "rb") as f:
                        h[n] = hashlib.sha256(f.read()).hexdigest()
            return h
        before = _hashes()
        rc, out, err = self._export(p, styles)
        self.assertNotEqual(rc, 0)
        self.assertIn("拒绝覆盖", err, err)
        self.assertEqual(_hashes(), before, "重复导出不得改动已有文件")

    def test_43_preview_force_preserves_foreign_files(self):
        styles = self.styles()
        p = self.write_candidate(self.impl_candidate())
        out = os.path.join(self.tmp, "pv-" + self._testMethodName, "test-style")
        rc, out_s, err = run("preview", p, "--out", out, "--styles", styles)
        self.assertEqual(rc, 0, out_s + err)
        keep = os.path.join(out, "keepme.txt")
        with open(keep, "w", encoding="utf-8") as f:
            f.write("user data")
        old_stage = out + ".preview-staging"
        os.makedirs(old_stage, exist_ok=True)
        sentinel = os.path.join(old_stage, "sentinel.txt")
        with open(sentinel, "w", encoding="utf-8") as f:
            f.write("keep")
        rc, out_s, err = run("preview", p, "--out", out, "--force", "--styles", styles)
        self.assertEqual(rc, 0, out_s + err)
        self.assertTrue(os.path.isfile(keep), "--force 不得删除外来文件")
        self.assertTrue(os.path.isfile(sentinel), "旧预演暂存目录不得清理")
        self.assertTrue(os.path.isfile(os.path.join(out, "style.json")))
        self.assertEqual([n for n in os.listdir(os.path.dirname(out))
                          if "preview-staging-" in n], [], "唯一暂存应改名不残留")

    def test_44_register_dangling_symlink_rejected(self):
        styles = self.styles()
        os.symlink(os.path.join(styles, "ghost"), os.path.join(styles, "test-style"))
        p = self.write_candidate(self.impl_candidate())
        rc, out, err = run("register", p, "--approve", "--reviewer", "人工审核员",
                           "--styles", styles)
        self.assertNotEqual(rc, 0)
        self.assertIn("REGISTER_BLOCKED", err, err)
        self.assertIn("软链", err, err)

    def write_manifest(self, videos, name="样本清单.json", samples_dir="samples",
                       schema="creator-samples-v1", platform="bilibili", metric="play"):
        m = {"schema": schema, "platform": platform, "creator": "测试博主",
             "metric": metric, "samples_dir": samples_dir, "videos": videos}
        p = os.path.join(self.tmp, name)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False)
        return p

    def run_init_from_manifest(self, manifest, name):
        out = os.path.join(self.tmp, name)
        rc, stdout, stderr = run("candidate", "init", out, "--slug",
                                 "manifest-style", "--from-manifest", manifest)
        report = json.loads(stdout.strip().splitlines()[-1]) if stdout.strip() else None
        return rc, stdout, stderr, out, report

    def test_45_manifest_init_dedupes_and_keeps_failure_rank(self):
        shutil.copy(os.path.join(self.samples_dir, "h.mp4"),
                    os.path.join(self.samples_dir, "dup.mp4"))
        mf = self.write_manifest([
            {"rank": 1, "url": "https://example.invalid/样本1", "status": "ok", "file": "h.mp4"},
            {"rank": 2, "url": "https://example.invalid/样本2", "status": "ok", "file": "v.mp4"},
            {"rank": 3, "url": "https://example.invalid/样本3", "status": "ok", "file": "dup.mp4"},
            {"rank": 4, "url": "https://example.invalid/样本4", "status": "failed",
             "error": "下载失败"},
        ])
        rc, stdout, stderr, out, report = self.run_init_from_manifest(
            mf, "candidate-manifest-dedupe.json")
        self.assertEqual(rc, 0, stdout + stderr)
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["denominator"], 2, "分母应为去重排坏后的入选数")
        self.assertEqual(report["downloaded"], 3, "下载成功条数单独计数")
        self.assertEqual([x["rank"] for x in report["selected"]], [1, 2])
        self.assertEqual([x["rank"] for x in report["excluded"]], [3, 4])
        self.assertIn("内容重复", report["excluded"][0]["reason"])
        self.assertIn("下载失败", report["excluded"][1]["reason"])
        with open(out, encoding="utf-8") as f:
            c = json.load(f)
        self.assertEqual(c["source_samples"], ["samples/h.mp4", "samples/v.mp4"])
        self.assertIn("实际分母：2", c["notes"])
        self.assertIn("下载成功 3", c["notes"])
        self.assertNotIn("https://", c["notes"], "候选 notes 不写来源链接")
        # 既有 draft 校验不因清单样本被误判为同路径重复
        rc2, out2, err2 = run("candidate", "validate", out, "--mode", "draft")
        self.assertNotIn("源样本重复", out2)
        self.assertNotIn("样本文件不存在", out2)

    def test_46_manifest_init_single_and_zero(self):
        mf = self.write_manifest([
            {"rank": 1, "url": "https://example.invalid/样本1", "status": "ok", "file": "h.mp4"},
        ], name="single.json")
        rc, stdout, stderr, out, report = self.run_init_from_manifest(
            mf, "candidate-manifest-single.json")
        self.assertEqual(rc, 0, stdout + stderr)
        self.assertEqual(report["status"], "single")
        self.assertEqual(report["downloaded"], 1)
        with open(out, encoding="utf-8") as f:
            c = json.load(f)
        self.assertEqual(len(c["source_samples"]), 1)
        self.assertIn("单片提示", c["notes"])
        rc2, out2, _ = run("candidate", "validate", out, "--mode", "strict")
        self.assertNotEqual(rc2, 0)
        self.assertIn("至少 2 份不同源样本", out2, out2)

        zero = self.write_manifest([
            {"rank": 1, "url": "https://example.invalid/样本1", "status": "failed",
             "error": "网络失败"},
        ], name="zero.json")
        rc0, stdout0, stderr0, out0, report0 = self.run_init_from_manifest(
            zero, "candidate-manifest-zero.json")
        self.assertEqual(rc0, 2, stdout0 + stderr0)
        self.assertEqual(report0["status"], "empty")
        self.assertEqual(report0["denominator"], 0)
        self.assertEqual(report0["downloaded"], 0)
        self.assertFalse(os.path.exists(out0), "0 份不得生成空候选")
        self.assertIn("CANDIDATE_INIT_EMPTY", stderr0)
        # 清单结构错误直接拒绝
        bad = self.write_manifest([], name="bad-schema.json", schema="wrong")
        rc_bad, _, err_bad, out_bad, _ = self.run_init_from_manifest(
            bad, "candidate-manifest-bad.json")
        self.assertEqual(rc_bad, 2)
        self.assertIn("MANIFEST_INVALID", err_bad)
        self.assertFalse(os.path.exists(out_bad))

    def test_47_manifest_init_rejects_link_absolute_outside_symlink_and_undecodable(self):
        shutil.copy(os.path.join(self.samples_dir, "h.mp4"),
                    os.path.join(self.tmp, "outside.mp4"))
        os.symlink(os.path.join(self.samples_dir, "h.mp4"),
                   os.path.join(self.samples_dir, "link.mp4"))
        with open(os.path.join(self.samples_dir, "bad.mp4"), "w", encoding="utf-8") as f:
            f.write("not a video")
        mf = self.write_manifest([
            {"rank": 1, "url": "https://x/1", "status": "ok", "file": "https://x/a.mp4"},
            {"rank": 2, "url": "https://x/2", "status": "ok",
             "file": os.path.join(self.samples_dir, "h.mp4")},
            {"rank": 3, "url": "https://x/3", "status": "ok", "file": "../outside.mp4"},
            {"rank": 4, "url": "https://x/4", "status": "ok", "file": "link.mp4"},
            {"rank": 5, "url": "https://x/5", "status": "ok", "file": "bad.mp4"},
            {"rank": 6, "url": "https://x/6", "status": "ok", "file": "v.mp4"},
        ], name="reject.json")
        rc, stdout, stderr, out, report = self.run_init_from_manifest(
            mf, "candidate-manifest-reject.json")
        self.assertEqual(rc, 0, stdout + stderr)
        self.assertEqual([x["rank"] for x in report["selected"]], [6])
        reasons = "；".join(x["reason"] for x in report["excluded"])
        for word in ("链接", "绝对路径", "不是正常相对路径", "软链", "不可探测"):
            self.assertIn(word, reasons)
        self.assertEqual(report["denominator"], 1)
        self.assertEqual(report["downloaded"], 6)

    def test_48_manifest_init_refuses_overwrite_without_force(self):
        mf = self.write_manifest([
            {"rank": 1, "url": "https://x/1", "status": "ok", "file": "h.mp4"},
            {"rank": 2, "url": "https://x/2", "status": "ok", "file": "v.mp4"},
        ], name="overwrite.json")
        rc, stdout, stderr, out, _ = self.run_init_from_manifest(
            mf, "candidate-manifest-overwrite.json")
        self.assertEqual(rc, 0, stdout + stderr)
        with open(out, "rb") as f:
            before = hashlib.sha256(f.read()).hexdigest()
        rc2, _, err2, _, _ = self.run_init_from_manifest(
            mf, "candidate-manifest-overwrite.json")
        self.assertEqual(rc2, 2)
        self.assertIn("REFUSE_OVERWRITE", err2)
        with open(out, "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest(), before)

if __name__ == "__main__":
    warnings.simplefilter("ignore", ResourceWarning)
    unittest.main(verbosity=2)
