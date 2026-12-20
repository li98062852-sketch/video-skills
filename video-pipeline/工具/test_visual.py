#!/usr/bin/env python3
# -*- coding: utf-8 -*-
'''test_visual.py — 视觉验收.py 正反例测试（纯标准库 unittest + 子进程 + ffmpeg 合成短样）。

运行： python3 test_visual.py     （在 工具/ 目录内）
临时目录：remake/_selftest/tmp_visual_<uuid8>（唯一命名，绝不删除已有目录；成功后只清理自己，失败保留供排查）。
样片全部用 ffmpeg lavfi 合成：testsrc2 动画背景（正例）/ 纯黑 / 纯色静止（反例），不联网、不装依赖。
'''
import json, shutil, subprocess, sys, unittest, uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE / '视觉验收.py'
PY = sys.executable or 'python3'
FFMPEG = shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg'
W, H, FPS, DUR = 640, 360, 30, 4.0
N_FRAMES = int(DUR * FPS)   # 120

_tmp_name = 'tmp_visual_' + uuid.uuid4().hex[:8]
TMP = HERE.parent.parent / "remake" / "_selftest" / _tmp_name
_tmp_created = False


def ensure_tmp():
    global _tmp_created
    if _tmp_created:
        return
    if TMP.exists():  # 唯一名碰撞（概率趋零）：换名，绝不删除已有目录
        raise RuntimeError('临时目录已存在，拒绝复用或删除：%s' % TMP)
    TMP.mkdir(parents=True)
    _tmp_created = True


def timeline():
    '''合规样例时间轴（正例基准）：2 句 2 镜，共 4s / 120 帧。'''
    return {
        'meta': {'title': '视觉验收样片', 'fps': FPS, 'narration': 'tts', 'style': 'grid-black-ai',
                 'total_seconds': DUR,
                 'landscape': {'width': W, 'height': H},
                 'portrait': {'width': 1080, 'height': 1920}},
        'sentences': [
            {'id': 's01', 'text': '先看左边这条正文', 'start': 0.0, 'end': 2.0, 'source': 'measured'},
            {'id': 's02', 'text': '再看底部这句字幕', 'start': 2.0, 'end': 4.0, 'source': 'measured'}],
        'shots': [
            {'id': 'sc01', 'sentences': ['s01'], 'function': '正文引入',
             'description': '上方正文块滑入',
             'action_result': '念到「先看」时正文滑入',
             'layout': {'landscape': {'text': '正文在上字幕在下'},
                        'portrait': {'text': '正文在上字幕在下'}}},
            {'id': 'sc02', 'sentences': ['s02'], 'function': '字幕演示',
             'description': '底部字幕条稳定显示',
             'action_result': '念到「再看」时字幕点亮',
             'layout': {'landscape': {'text': '字幕条居底'},
                        'portrait': {'text': '字幕条居底'}}}],
    }


SUB_OK = (200, 290, 440, 310)    # 安全区内（landscape 640x360 安全区 x<609.9 y<320.0）
TEXT_OK = (100, 80, 540, 120)


def boxes_text(sub=None, text=None, deco=None, empty=False, skip=(),
               shot_fn=None, sub_id_fn=None, extra_lines=(), frames=None):
    '''生成 boxes.jsonl 文本。sub/text/deco(frame)->rect 或 None；
    skip=剔除的帧；shot_fn(frame)->镜号；sub_id_fn(frame)->字幕句ID；extra_lines 追加原始行。'''
    sub = sub or (lambda f: SUB_OK)
    text = text or (lambda f: TEXT_OK)
    sid0 = sub_id_fn or (lambda f: 's01' if f < N_FRAMES // 2 else 's02')
    shot0 = shot_fn or (lambda f: 'sc01' if f < N_FRAMES // 2 else 'sc02')
    out = []
    for fr in (frames if frames is not None else range(N_FRAMES)):
        if fr in skip:
            continue
        boxes = []
        if not empty:
            r = sub(fr)
            if r:
                boxes.append({'role': 'subtitle', 'id': sid0(fr), 'rect': list(r)})
            r = text(fr)
            if r:
                boxes.append({'role': 'text', 'id': 't', 'rect': list(r)})
            if deco:
                r = deco(fr)
                if r:
                    boxes.append({'role': 'decoration', 'id': 'd', 'rect': list(r)})
        out.append(json.dumps({'frame': fr, 'shot': shot0(fr), 'boxes': boxes}, ensure_ascii=False))
    return '\n'.join(out + list(extra_lines)) + '\n'


class VisualAcceptanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ensure_tmp()
        cls.tl_path = TMP / 'timeline.json'
        cls.tl_path.write_text(json.dumps(timeline(), ensure_ascii=False), encoding='utf-8')
        cls.good = TMP / 'good.mp4'
        cls.black = TMP / 'black.mp4'
        cls.frozen = TMP / 'frozen.mp4'
        cls.lateblack = TMP / 'lateblack.mp4'
        for out, src in ((
                (cls.good, 'testsrc2=d=%s:s=%dx%d:r=%d' % (DUR, W, H, FPS)),
                (cls.black, 'color=c=black:d=%s:s=%dx%d:r=%d' % (DUR, W, H, FPS)),
                (cls.frozen, 'color=c=0x4060c0:d=%s:s=%dx%d:r=%d' % (DUR, W, H, FPS)))):
            p = subprocess.run([FFMPEG, '-y', '-v', 'error', '-f', 'lavfi', '-i', src,
                                '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p',
                                str(out)], capture_output=True, text=True, timeout=120)
            if p.returncode != 0:
                raise RuntimeError('合成样片失败 %s：%s' % (out, p.stderr[:300]))
        # 后段黑场（前 3s 动画 + 尾 1s 全黑）用于验证「黑场全片一律报错」
        p = subprocess.run([FFMPEG, '-y', '-v', 'error', '-f', 'lavfi',
                            '-i', 'testsrc2=d=3:s=%dx%d:r=%d' % (W, H, FPS),
                            '-f', 'lavfi', '-i', 'color=black:d=1:s=%dx%d:r=%d' % (W, H, FPS),
                            '-filter_complex', '[0:v][1:v]concat=n=2:v=1:a=0[out]', '-map', '[out]',
                            '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p',
                            str(cls.lateblack)], capture_output=True, text=True, timeout=120)
        if p.returncode != 0:
            raise RuntimeError('合成后段黑场样片失败：%s' % p.stderr[:300])

    @classmethod
    def tearDownClass(cls):
        # 三个样片都在 = 全部样片构建成功；此时清理自己创建的临时目录，失败则保留供排查
        if _tmp_created and all(p.exists() for p in (cls.good, cls.black, cls.frozen, cls.lateblack)):
            shutil.rmtree(TMP)

    def run_case(self, name, video, jsonl, tl_text=None, extra_args=()):
        bx = TMP / (name + '.jsonl')
        rep = TMP / (name + '.report.json')
        bx.write_text(jsonl, encoding='utf-8')
        tl = self.tl_path
        if tl_text is not None:
            tl = TMP / (name + '.timeline.json')
            tl.write_text(tl_text, encoding='utf-8')
        cmd = [PY, str(TOOL), str(video), '--timeline', str(tl),
               '--boxes', str(bx), '--report', str(rep), *extra_args]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        self.assertTrue(rep.exists(), '报告未生成：%s' % p.stderr[:300])
        r = json.loads(rep.read_text(encoding='utf-8'))
        checks = {i['check'] for i in r['machine']}
        return p.returncode, r, checks

    # ---- 正例 ----
    def test_positive_passes(self):
        rc, r, checks = self.run_case('pos', self.good, boxes_text())
        self.assertEqual(rc, 0, str(r['machine']))
        self.assertTrue(r['summary']['pass'])
        self.assertEqual(r['summary']['errors'], 0)
        self.assertFalse(checks & {'safe_area', 'overlap', 'gap', 'subtitle_jump',
                                   'coverage_missing', 'coverage_blank', 'black_field',
                                   'out_of_bounds', 'subtitle_time', 'text_evidence_missing'})

    def test_decoration_overlap_is_warning_only(self):
        rc, r, checks = self.run_case('deco', self.good,
                                      boxes_text(deco=lambda f: (150, 90, 350, 110)))
        self.assertEqual(rc, 0)
        self.assertTrue(r['summary']['pass'])
        self.assertIn('overlap_decoration', checks)
        self.assertNotIn('overlap', checks)

    def test_no_strict_returns_zero(self):
        bad = lambda f: (200, 325, 440, 345)  # 越出下安全区
        rc, r, checks = self.run_case('nostrict', self.good, boxes_text(sub=bad),
                                      extra_args=('--no-strict',))
        self.assertEqual(rc, 0)
        self.assertFalse(r['summary']['pass'])
        self.assertIn('safe_area', checks)

    # ---- 逐帧坐标反例 ----
    def test_safe_area(self):
        bad = lambda f: (200, 325, 440, 345)
        rc, r, checks = self.run_case('safe', self.good, boxes_text(sub=bad))
        self.assertEqual(rc, 1)
        self.assertIn('safe_area', checks)

    def test_out_of_bounds(self):
        bad = lambda f: (500, 290, 700, 310)
        rc, r, checks = self.run_case('oob', self.good, boxes_text(sub=bad))
        self.assertEqual(rc, 1)
        self.assertIn('out_of_bounds', checks)

    def test_overlap_subtitle_text(self):
        t = lambda f: (200, 270, 440, 310)  # 与 SUB_OK 重叠
        rc, r, checks = self.run_case('ovl', self.good, boxes_text(text=t))
        self.assertEqual(rc, 1)
        self.assertIn('overlap', checks)

    def test_gap_too_small(self):
        t = lambda f: (200, 240, 440, 288)  # 底边距字幕顶 2px < 10.8px
        rc, r, checks = self.run_case('gap', self.good, boxes_text(text=t))
        self.assertEqual(rc, 1)
        self.assertIn('gap', checks)

    def test_subtitle_jump(self):
        sub = lambda f: (300, 290, 540, 310) if f >= 30 else SUB_OK
        rc, r, checks = self.run_case('jump', self.good, boxes_text(sub=sub))
        self.assertEqual(rc, 1)
        self.assertIn('subtitle_jump', checks)

    def test_subtitle_time_mismatch(self):
        rc, r, checks = self.run_case('stime', self.good,
                                      boxes_text(sub_id_fn=lambda f: 's02'))
        self.assertEqual(rc, 1)
        self.assertIn('subtitle_time', checks)
        self.assertIn('subtitle_missing', checks)  # s01 时段反过来缺字幕

    def test_subtitle_id_unknown(self):
        rc, r, checks = self.run_case('sid', self.good,
                                      boxes_text(sub_id_fn=lambda f: 's99'))
        self.assertEqual(rc, 1)
        self.assertIn('subtitle_id', checks)

    # ---- 覆盖/结构反例 ----
    def test_coverage_missing(self):
        rc, r, checks = self.run_case('miss', self.good,
                                      boxes_text(skip=set(range(10, 21))))
        self.assertEqual(rc, 1)
        self.assertIn('coverage_missing', checks)

    def test_coverage_blank_never_passes(self):
        rc, r, checks = self.run_case('blank', self.good, boxes_text(empty=True))
        self.assertEqual(rc, 1)
        self.assertIn('coverage_blank', checks)
        self.assertIn('subtitle_missing', checks)
        self.assertFalse(r['summary']['pass'])

    def test_shot_mismatch(self):
        rc, r, checks = self.run_case('shot', self.good,
                                      boxes_text(shot_fn=lambda f: 'sc02' if f == 0 else
                                                 ('sc01' if f < N_FRAMES // 2 else 'sc02')))
        self.assertEqual(rc, 1)
        self.assertIn('boxes_shot_mismatch', checks)

    def test_frame_out_of_range(self):
        extra = [json.dumps({'frame': N_FRAMES, 'shot': 'sc02', 'boxes': []}, ensure_ascii=False)]
        rc, r, checks = self.run_case('range', self.good, boxes_text(extra_lines=extra))
        self.assertEqual(rc, 1)
        self.assertIn('boxes_frame_range', checks)

    def test_malformed_jsonl(self):
        rc, r, checks = self.run_case('bad', self.good, boxes_text(extra_lines=['这不是JSON']))
        self.assertEqual(rc, 1)
        self.assertIn('boxes_parse', checks)

    # ---- ffmpeg 反例 ----
    def test_black_video(self):
        rc, r, checks = self.run_case('blk', self.black, boxes_text())
        self.assertEqual(rc, 1)
        self.assertIn('black_field', checks)  # 全片黑场一律 error

    def test_frozen_video(self):
        rc, r, checks = self.run_case('frz', self.frozen, boxes_text())
        self.assertEqual(rc, 0)  # 冻结降 warning 交人工判读
        self.assertIn('freeze', checks)
        self.assertTrue(r['summary']['pass'])  # warning 不影响 pass/退出码
        self.assertGreater(r['summary']['warnings'], 0)

    # ---- 异常输入 ----
    def test_missing_video(self):
        rc, r, checks = self.run_case('novid', TMP / 'nope.mp4', boxes_text())
        self.assertEqual(rc, 2)
        self.assertIn('tool_fail', checks)

    def test_invalid_timeline(self):
        bad_tl = json.dumps({'meta': {'title': '缺字段'}})  # 缺 fps/narration/画幅
        rc, r, checks = self.run_case('badtl', self.good, boxes_text(), tl_text=bad_tl)
        self.assertEqual(rc, 2)
        self.assertIn('timeline_validate', checks)
        self.assertIn('tool_fail', checks)

    # ---- v3.1.1 对齐视觉规范：新增边界测试 ----
    def test_late_black_field_is_error(self):
        rc, r, checks = self.run_case('lateblk', self.lateblack, boxes_text())
        self.assertEqual(rc, 1)
        self.assertIn('black_field', checks)  # 非早帧黑场也一律 error

    def test_subtitle_one_pixel_drift(self):
        sub = lambda f: (200, 290, 440, 310) if f < 30 else (201, 290, 440, 310)
        rc, r, checks = self.run_case('pixdrift', self.good, boxes_text(sub=sub))
        self.assertEqual(rc, 1)
        self.assertIn('subtitle_jump', checks)  # 1px 渐移也不允许

    def test_gap_zero_touching(self):
        # 正文在字幕正上方，正文底边=字幕顶边(290)：净距 0 < 10px，不重叠（端点相接）→ 只报 gap
        t = lambda f: (200, 270, 440, 290)
        rc, r, checks = self.run_case('gap0', self.good, boxes_text(text=t))
        self.assertEqual(rc, 1)
        self.assertIn('gap', checks)

    def test_subtitle_time_fractional_rounding(self):
        # round(1.98*30)=59：帧58 属 s01、帧59 属 s02，不用 t=fr/fps 浮点比较
        tl = timeline()
        tl['sentences'][0]['end'] = 1.98
        tl['sentences'][1]['start'] = 1.98
        rc, r, checks = self.run_case('frac', self.good,
                                      boxes_text(shot_fn=lambda f: 'sc01' if f < 59 else 'sc02',
                                                 sub_id_fn=lambda f: 's01' if f < 59 else 's02'),
                                      tl_text=json.dumps(tl, ensure_ascii=False))
        self.assertEqual(rc, 0, str(r['machine'][:5]))
        self.assertNotIn('subtitle_time', checks)

    def test_non_finite_rect(self):
        rows = []
        for f in range(N_FRAMES):
            half = f < 60
            rect = [200, 290, float('nan'), 310] if f == 5 else [200, 290, 440, 310]
            boxes = [{'role': 'subtitle', 'id': 's01' if half else 's02', 'rect': rect}]
            rows.append(json.dumps({'frame': f, 'shot': 'sc01' if half else 'sc02', 'boxes': boxes}, ensure_ascii=False))
        rc, r, checks = self.run_case('nan', self.good, '\n'.join(rows) + '\n')
        self.assertEqual(rc, 1)
        self.assertIn('boxes_parse', checks)  # NaN 非有限数

    def test_text_evidence_missing(self):
        # 镜 sc02 前 0.12s 只有字幕、无正文 text 框 → 证据缺失 error
        boxes = []
        for f in range(N_FRAMES):
            half = f < 60
            b = [{'role': 'subtitle', 'id': 's01' if half else 's02', 'rect': list(SUB_OK)}]
            if half:
                b.append({'role': 'text', 'id': 't', 'rect': list(TEXT_OK)})
            boxes.append(json.dumps({'frame': f, 'shot': 'sc01' if half else 'sc02', 'boxes': b}, ensure_ascii=False))
        rc, r, checks = self.run_case('txev', self.good, '\n'.join(boxes) + '\n')
        self.assertEqual(rc, 1)
        self.assertIn('text_evidence_missing', checks)


if __name__ == '__main__':
    unittest.main()
