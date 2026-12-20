#!/usr/bin/env python3
# -*- coding: utf-8 -*-
'''视觉验收.py — 成片像素级机械验收（纯 Python 标准库 + ffmpeg/ffprobe，不联网、不装依赖）。

输入：
  视频.mp4        单版成片（横或竖，画幅须与 timeline meta 的 landscape/portrait 之一一致）
  --timeline      timeline.json（字段契约见 时间轴.md；本工具复用 时间轴.py 的 validate）
  --boxes         逐帧坐标 boxes.jsonl，每行：
                  {'frame':0,'shot':'sc01','boxes':[{'role':'subtitle','id':'s01','rect':[x1,y1,x2,y2]},
                                                    {'role':'text','id':'t','rect':[...]}]}
                  实际文件请用标准 JSON 双引号；像素坐标，frame 从 0 起全片连续；
                  无字帧也要留 boxes: [] 的行。
                  role: subtitle=字幕(id=句ID) | text=正文文字 | decoration=装饰（重叠时区别对待）。
  --report        输出报告 JSON，分 machine（机器检查项）与 manual（人工项）。

机器检查：
  ffmpeg/ffprobe：全片黑场（blackdetect）、连续冻结（freezedetect）、首镜与各镜早帧（前 0.3s）可见性，
                  每项按镜号/时间/帧号定位；时间轴 validate；画幅/帧率/时长核对；
  逐帧坐标：双版安全区（横 左右4.7/上17.6/下11.1%，竖 左5.5/右17.9/上14/下22.8%）、文字越界、
                   字幕同句 rect 逐帧固定（含宽高与微小渐移）、字幕×正文最小净距（30px×短边/1080，含 0 间距）、
                   各镜前 0.12s 正文可见证据（正文框 + ffmpeg 内容区亮度对比抽样，不判语义）、字幕与句帧窗（round(start*fps)..round(end*fps) 左闭右开）一致、
                   逐帧覆盖（缺帧/漏字幕/空白布局不得全过）。

退出码：严格模式（默认）有 error 退出码 1；--no-strict 只出报告退出码 0；工具自身失败退出码 2。
警告只进报告与人工项，不影响退出码。

声明：本工具只做像素级机械检查，像素检查不等于语义，也不替代人工视觉审核（见 视觉验收.md）。
测试：python3 工具/test_visual.py
'''
import argparse, json, math, re, shutil, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from 时间轴 import validate  # noqa: E402  复用单源校验，保证与时间轴工具同一套契约

FFMPEG = shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg'
FFPROBE = shutil.which('ffprobe') or '/opt/homebrew/bin/ffprobe'

# 播放安全区（左/右/上/下占比，来自 画板1/画板2 实测；1080P 字幕底边 竖y<=1482、横y<=959 与占比一致）
SAFE = {'landscape': (0.047, 0.047, 0.176, 0.111), 'portrait': (0.055, 0.179, 0.14, 0.228)}
GAP_PX_PER_1080 = 30.0  # 字幕与正文最小净距 = 30px × 短边/1080（含 0 间距也报）
TEXT_EVIDENCE_S = 0.12   # 各镜开场正文可见证据窗口（秒）
TEXT_CONTRAST_MIN = 8    # 正文框区域 YMAX-YMIN 对比下限（低于视为正文不可见）
BLACK_MIN = 0.1      # blackdetect 最短黑场（秒）
FREEZE_MIN = 1.0     # freezedetect 最短冻结（秒）
MAX_ITEMS = 200      # 每类检查项在报告里的条数上限（超出折叠计数）
ROLES = ('subtitle', 'text', 'decoration')


class ToolFail(Exception):
    '''工具自身失败（输入读不了、ffmpeg 缺失等）：退出码 2。'''


def add(items, check, severity, detail, shot=None, frame=None, time_s=None):
    if sum(1 for i in items if i['check'] == check) >= MAX_ITEMS:
        return
    items.append({'check': check, 'severity': severity, 'detail': detail,
                  'shot': shot, 'frame': frame, 'time_s': time_s})


def probe_video(video):
    if not Path(FFPROBE).exists() and shutil.which('ffprobe') is None:
        raise ToolFail('找不到 ffprobe')
    p = subprocess.run([FFPROBE, '-v', 'error', '-select_streams', 'v:0',
                        '-show_entries', 'stream=width,height,r_frame_rate',
                        '-show_entries', 'format=duration', '-of', 'json', str(video)],
                       capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise ToolFail('ffprobe 失败：' + p.stderr.strip()[:300])
    d = json.loads(p.stdout)
    st = (d.get('streams') or [{}])[0]
    num, _, den = st.get('r_frame_rate', '0/1').partition('/')
    fps = float(num) / float(den or 1) if float(den or 1) else 0.0
    return {'width': st.get('width'), 'height': st.get('height'), 'fps': fps,
            'duration': float(d.get('format', {}).get('duration') or 0)}


def run_filter(video, vf):
    if not Path(FFMPEG).exists() and shutil.which('ffmpeg') is None:
        raise ToolFail('找不到 ffmpeg')
    p = subprocess.run([FFMPEG, '-nostdin', '-v', 'info', '-i', str(video), '-vf', vf,
                        '-an', '-f', 'null', '-'], capture_output=True, text=True, timeout=120)
    return p.stderr


def parse_intervals(stderr, kind, dur):
    '''从 ffmpeg 日志提取黑场/冻结区间 [(start,end)]；开放到片尾的冻结 end=dur。'''
    out = []
    if kind == 'black':
        for m in re.finditer(r'black_start:([\d.]+) black_end:([\d.]+)', stderr):
            out.append((float(m.group(1)), float(m.group(2))))
    else:
        pend = None
        for line in stderr.splitlines():
            ms = re.search(r'freeze_start:\s*([\d.]+)', line)
            if ms:
                if pend is not None:
                    out.append((pend, dur))
                pend = float(ms.group(1))
                continue
            me = re.search(r'freeze_end:\s*([\d.]+)', line)
            if me and pend is not None:
                out.append((pend, float(me.group(1))))
                pend = None
        if pend is not None:
            out.append((pend, dur))
    return out


def load_jsonl(path, items):
    rows, seen = [], {}
    with open(path, encoding='utf-8') as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError as e:
                add(items, 'boxes_parse', 'error', '第%d行不是合法 JSON：%s' % (n, e))
                continue
            fr, shot, boxes = r.get('frame'), r.get('shot'), r.get('boxes')
            if not isinstance(fr, int) or isinstance(fr, bool) or fr < 0:
                add(items, 'boxes_parse', 'error', '第%d行 frame 非法：%r' % (n, fr))
                continue
            if not isinstance(shot, str) or not shot:
                add(items, 'boxes_parse', 'error', '第%d行 shot 缺失' % n, frame=fr)
                continue
            if not isinstance(boxes, list):
                add(items, 'boxes_parse', 'error', '第%d行 boxes 不是数组' % n, frame=fr)
                continue
            ok = True
            for b in boxes:
                rect = (b or {}).get('rect')
                if ((b or {}).get('role') not in ROLES or not isinstance((b or {}).get('id'), str)
                        or not isinstance(rect, list) or len(rect) != 4
                        or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in rect)):
                    add(items, 'boxes_parse', 'error',
                        '第%d行 box 非法（role 须为 %s，id 须字符串，rect 须四个有限数 [x1,y1,x2,y2]）：%r' % (n, '/'.join(ROLES), b),
                        frame=fr)
                    ok = False
                elif rect[2] <= rect[0] or rect[3] <= rect[1]:
                    add(items, 'boxes_parse', 'error',
                        '第%d行 rect 空或倒挂：%r' % (n, rect), shot=shot, frame=fr)
                    ok = False
            if fr in seen:
                add(items, 'boxes_dup_frame', 'error',
                    'frame %d 重复出现（第%d行 与 第%d行）' % (fr, seen[fr], n), shot=shot, frame=fr)
            seen[fr] = n
            if ok:
                rows.append({'frame': fr, 'shot': shot, 'boxes': boxes, 'line': n})
    return rows


def check_coordinates(rows, ctx, vw, vh, items):
    '''逐帧坐标检查：安全区/越界/遮挡/净距/字幕逐帧固定与句帧窗一致。'''
    meta, fps = ctx['meta'], ctx['fps']
    side = None
    for name in ('landscape', 'portrait'):
        wh = meta.get(name) or {}
        if wh.get('width') == vw and wh.get('height') == vh:
            side = name
    if side is None:
        add(items, 'video_dims', 'error',
            '视频 %sx%s 与 timeline meta 双版画幅均不一致，安全区检查跳过' % (vw, vh))
    safe = None
    if side:
        l, r, t, b = SAFE[side]
        safe = (vw * l, vh * t, vw * (1 - r), vh * (1 - b))
    short = min(vw, vh) or 1080
    min_gap = GAP_PX_PER_1080 * short / 1080.0
    by_sent = {s['id']: s for s in (ctx['by_id'][i] for i in ctx['order'])}

    # 句时间窗按 round(t*fps) 左闭右开（与时间轴.py 帧推导同源），不用 t=fr/fps 浮点比较
    sent_win = [(sid, int(round(by_sent[sid]['start'] * fps)), int(round(by_sent[sid]['end'] * fps)))
                for sid in ctx['order']]

    def active(fr):
        for sid, a, b in sent_win:
            if a <= fr < b:
                return sid
        return None

    trail, deco_hits, miss_sub, history = [], 0, {}, {}
    for row in rows:
        fr, boxes = row['frame'], row['boxes']
        t = fr / fps
        sid_now = active(fr)
        subs = [b for b in boxes if b['role'] == 'subtitle']
        texts = [b for b in boxes if b['role'] == 'text']
        decos = [b for b in boxes if b['role'] == 'decoration']
        if len(subs) > 1:
            add(items, 'multi_subtitle', 'warning',
                'frame %d 同帧 %d 条字幕，人工确认拆句是否合理' % (fr, len(subs)),
                shot=row['shot'], frame=fr, time_s=round(t, 3))
        for b in subs:
            if b['id'] not in by_sent:
                add(items, 'subtitle_id', 'error',
                    'frame %d 字幕 id「%s」不是 timeline 句ID' % (fr, b['id']),
                    shot=row['shot'], frame=fr, time_s=round(t, 3))
            elif b['id'] != sid_now:
                add(items, 'subtitle_time', 'error',
                    'frame %d 字幕「%s」不在其句时段（当句=%s）' % (fr, b['id'], sid_now or '无'),
                    shot=row['shot'], frame=fr, time_s=round(t, 3))
        if sid_now and not any(b['id'] == sid_now for b in subs):
            m = miss_sub.setdefault(sid_now, {'first': fr, 'count': 0, 'shot': row['shot']})
            m['count'] += 1
        for b in subs + texts:
            x1, y1, x2, y2 = b['rect']
            if x1 < 0 or y1 < 0 or x2 > vw or y2 > vh:
                add(items, 'out_of_bounds', 'error',
                    'frame %d %s「%s」越出画面 %s（画幅 %dx%d）' % (fr, b['role'], b['id'], b['rect'], vw, vh),
                    shot=row['shot'], frame=fr, time_s=round(t, 3))
            elif safe and (x1 < safe[0] or y1 < safe[1] or x2 > safe[2] or y2 > safe[3]):
                add(items, 'safe_area', 'error',
                    'frame %d %s「%s」%s 越出%s安全区 %s' % (fr, b['role'], b['id'], b['rect'], side, [round(v, 1) for v in safe]),
                    shot=row['shot'], frame=fr, time_s=round(t, 3))
        for sb in subs:
            for tb in texts:
                ox = min(sb['rect'][2], tb['rect'][2]) - max(sb['rect'][0], tb['rect'][0])
                oy = min(sb['rect'][3], tb['rect'][3]) - max(sb['rect'][1], tb['rect'][1])
                if ox > 1e-6 and oy > 1e-6:
                    add(items, 'overlap', 'error',
                        'frame %d 字幕「%s」与正文「%s」遮挡（重叠 %.0fx%.0fpx）' % (fr, sb['id'], tb['id'], ox, oy),
                        shot=row['shot'], frame=fr, time_s=round(t, 3))
                elif ox > 1e-6:
                    gap = max(tb['rect'][1] - sb['rect'][3], sb['rect'][1] - tb['rect'][3])
                    if gap < min_gap:  # 含间距为 0 / 贴边
                        add(items, 'gap', 'error',
                            'frame %d 字幕「%s」与正文「%s」净距 %.1fpx < %.1fpx（30px×短边/1080，含 0 间距）' % (fr, sb['id'], tb['id'], gap, min_gap),
                            shot=row['shot'], frame=fr, time_s=round(t, 3))
        for db in decos:
            for b in subs + texts:
                ox = min(db['rect'][2], b['rect'][2]) - max(db['rect'][0], b['rect'][0])
                oy = min(db['rect'][3], b['rect'][3]) - max(db['rect'][1], b['rect'][1])
                if ox > 1e-6 and oy > 1e-6:
                    deco_hits += 1
                    trail.append('frame %d 装饰「%s」压住 %s「%s」' % (fr, db['id'], b['role'], b['id']))
        for b in subs:
            history.setdefault(b['id'], []).append((fr, b['rect'], row['shot']))
    # 整句字幕 rect 必须逐帧完全一致（含宽高、1px 渐移也不允许）
    for sid, occ in history.items():
        occ.sort()
        base = occ[0][1]
        for (f1, r1, s1), (f2, r2, s2) in zip(occ, occ[1:]):
            if list(base) != list(r2):
                add(items, 'subtitle_jump', 'error',
                    '字幕「%s」frame %d (%s) -> frame %d (%s) rect 变化（整句各帧须固定，含宽高/渐移）' % (sid, f1, base, f2, r2),
                    shot=s2, frame=f2, time_s=round(f2 / fps, 3))
    for sid, m in miss_sub.items():
        add(items, 'subtitle_missing', 'error',
            '句「%s」时段缺字幕：%d 帧无该句字幕（首见 frame %d）' % (sid, m['count'], m['first']),
            shot=m['shot'], frame=m['first'], time_s=round(m['first'] / fps, 3))
    if trail:
        add(items, 'overlap_decoration', 'warning',
            '装饰与文字重叠 %d 处（装饰按规则不判遮挡，人工确认是否干扰阅读）；示例：%s' % (deco_hits, '；'.join(trail[:3])))


def shot_of_frame(ctx, fr):
    for (sid, _, _), (a, b) in zip(ctx['shots'], ctx['frames'] or []):
        if a <= fr < b:
            return sid
    return ctx['shots'][-1][0] if ctx['shots'] else None


def check_coverage(rows, ctx, items):
    '''逐帧覆盖：缺帧/漏字幕/空白布局不得全过。'''
    total_frames, fps = ctx['total_frames'], ctx['fps']
    have = {r['frame'] for r in rows}
    missing = [f for f in range(total_frames) if f not in have]
    if missing:
        runs, start, prev = [], None, None
        for f in missing:
            if start is None:
                start = prev = f
            elif f == prev + 1:
                prev = f
            else:
                runs.append((start, prev))
                start = prev = f
        if start is not None:
            runs.append((start, prev))
        shown = 0
        for a, b in runs[:20]:
            add(items, 'coverage_missing', 'error',
                '缺逐帧坐标 frame %d-%d（%d 帧，shot=%s，t≈%.2fs）' % (a, b, b - a + 1, shot_of_frame(ctx, a), a / fps),
                shot=shot_of_frame(ctx, a), frame=a, time_s=round(a / fps, 3))
            shown += b - a + 1
        if shown < len(missing):
            add(items, 'coverage_missing', 'error',
                '缺逐帧坐标共 %d 帧，其余 %d 帧同类折叠' % (len(missing), len(missing) - shown))
    for fr in sorted(f for f in have if f < 0 or f >= total_frames)[:MAX_ITEMS]:
        add(items, 'boxes_frame_range', 'error',
            'frame %d 超出全片范围 [0,%d)' % (fr, total_frames),
            shot=shot_of_frame(ctx, fr), frame=fr)
    for r in rows:
        sid = shot_of_frame(ctx, r['frame'])
        if sid and r['shot'] != sid:
            add(items, 'boxes_shot_mismatch', 'error',
                'frame %d 标注 shot=%s，但按时间轴应属 %s' % (r['frame'], r['shot'], sid),
                shot=sid, frame=r['frame'], time_s=round(r['frame'] / fps, 3))
    if not rows or all(not r['boxes'] for r in rows):
        add(items, 'coverage_blank', 'error',
            '空白布局：全部逐帧坐标为空 boxes，不得全过（缺/漏布局）')


def parse_signalstats(text):
    '''从 metadata=print:file=- 的 stdout 抽每帧 YMIN/YMAX；返回 [(frame_idx, ymin, ymax)]。'''
    out, cur = [], {}
    for line in text.splitlines():
        if line.startswith('frame:'):
            if cur.get('ymin') is not None and cur.get('ymax') is not None:
                out.append((len(out), cur['ymin'], cur['ymax']))
            cur = {}
        elif 'signalstats.YMIN=' in line:
            try:
                cur['ymin'] = float(line.split('signalstats.YMIN=', 1)[1])
            except ValueError:
                pass
        elif 'signalstats.YMAX=' in line:
            try:
                cur['ymax'] = float(line.split('signalstats.YMAX=', 1)[1])
            except ValueError:
                pass
    if cur.get('ymin') is not None and cur.get('ymax') is not None:
        out.append((len(out), cur['ymin'], cur['ymax']))
    return out


def check_text_evidence(video, ctx, rows, vw, vh, items):
    '''每镜前 0.12s 正文可见证据：非装饰正文框 + ffmpeg 内容区亮度/方差抽样。不判语义。'''
    fps = ctx['fps']
    frames = {r['frame']: r for r in rows}
    for (sid, _, _), (a, b) in zip(ctx['shots'], ctx['frames'] or []):
        w = max(1, min(int(round(TEXT_EVIDENCE_S * fps)), b - a))
        win = list(range(a, a + w))
        if not any(f in frames and any(x['role'] == 'text' for x in frames[f]['boxes']) for f in win):
            add(items, 'text_evidence_missing', 'error',
                '镜「%s」前 %.2fs（frame %d-%d）无正文 text 框（非装饰），正文可见性证据缺失' % (sid, TEXT_EVIDENCE_S, a, a + w - 1),
                shot=sid, frame=a, time_s=round(a / fps, 3))
            continue
        # ffmpeg 内容区（画面去安全区边）亮度极差抽样；动画/文字造成 YMAX-YMIN>=8 视为有可见内容
        sx, sy = int(round(vw * 0.05)), int(round(vh * 0.05))
        sw, sh = vw - 2 * sx, vh - 2 * sy
        if sw <= 0 or sh <= 0:
            continue
        try:
            p = subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-ss', '%.6f' % (a / fps),
                                '-i', str(video), '-frames:v', str(max(1, w)),
                                '-vf', 'crop=%d:%d:%d:%d,signalstats,metadata=print:file=-' % (sw, sh, sx, sy),
                                '-an', '-f', 'null', '-'],
                               capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired:
            raise ToolFail('正文可见性亮度抽样超时')
        stats = parse_signalstats(p.stdout) if p.returncode == 0 else []
        if not stats:
            continue  # 抽样失败只记人工，不额外报错（正文框证据仍有效）
        ok = any(ymax - ymin >= TEXT_CONTRAST_MIN for _, ymin, ymax in stats)
        if not ok:
            add(items, 'text_evidence_flat', 'warning',
                '镜「%s」前 %.2fs 内容区亮度极差 < %d，正文可见性待人工判读（静态卡需明确处理）' % (sid, TEXT_EVIDENCE_S, TEXT_CONTRAST_MIN),
                shot=sid, frame=a, time_s=round(a / fps, 3))


def check_av(video, ctx, dur, items):
    '''ffmpeg：全片黑场一律 error；连续冻结列人工判读（warning）。'''
    fps = ctx['fps']
    try:
        black = parse_intervals(run_filter(video, 'blackdetect=d=%s:pix_th=0.10' % BLACK_MIN), 'black', dur)
        freeze = parse_intervals(run_filter(video, 'freezedetect=n=0.003:d=%s' % FREEZE_MIN), 'freeze', dur)
    except subprocess.TimeoutExpired:
        raise ToolFail('blackdetect/freezedetect 检测超时')
    for a, b in black:  # 全片黑场一律 error（不按早帧窗口降级）
        add(items, 'black_field', 'error',
            '全片黑场 t=%.2f-%.2fs（frame %d-%d）：黑场一律判错，须修复' % (a, b, round(a * fps), round(b * fps)),
            frame=round(a * fps), time_s=round(a, 3))
    for a, b in freeze:  # 冻结只列人工判读
        add(items, 'freeze', 'warning',
            '连续冻结 t=%.2f-%.2fs（frame %d-%d）：静态卡/转场是否有意设计须人工判读' % (a, b, round(a * fps), round(b * fps)),
            frame=round(a * fps), time_s=round(a, 3))


MANUAL = [
    {'item': '构图与可读性', 'why': '像素检查只判几何位置，不判字号大小、断行、对比度与观感'},
    {'item': '语义一致性', 'why': '像素检查不等于语义：正文框与亮度抽样只证明「有内容」，不证明文字正确性；功能标签/语义六要素须逐镜视听复核'},
    {'item': '各镜前 %.2fs 正文可见性' % TEXT_EVIDENCE_S, 'why': '正文框存在 + 内容区亮度极差抽样只能作证据，是否为正文、是否清晰可读须人工判读；静态卡需明确处理'},
    {'item': '装饰元素干扰', 'why': '装饰与文字重叠只记录不判错，是否影响阅读由人工判断'},
    {'item': '连续冻结段', 'why': '冻结不自动判错：静态卡/转场可能有意设计，须人工判读'},
]


def main(argv=None):
    p = argparse.ArgumentParser(description='成片像素级机械验收（严格模式默认：有 error 退出码非零）')
    p.add_argument('video')
    p.add_argument('--timeline', required=True)
    p.add_argument('--boxes', required=True)
    p.add_argument('--report', required=True)
    p.add_argument('--no-strict', action='store_true', help='只出报告，不因 error 改变退出码')
    args = p.parse_args(argv)
    items, tl_info = [], {}
    try:
        video = Path(args.video)
        if not video.is_file():
            raise ToolFail('视频不存在：%s' % video)
        if not Path(args.boxes).is_file():
            raise ToolFail('boxes 文件不存在：%s' % args.boxes)
        tl = json.loads(Path(args.timeline).read_text(encoding='utf-8'))
        errs, warns, ctx = validate(tl)
        for e in errs:
            add(items, 'timeline_validate', 'error', 'timeline 校验：' + e)
        for w in warns:
            add(items, 'timeline_warn', 'warning', 'timeline 警告：' + w)
        if errs or ctx is None:
            raise ToolFail('timeline 校验未通过，无法继续（详见报告 timeline_validate）')
        fps, total = ctx['fps'], ctx['total']
        info = probe_video(video)
        vw, vh = info['width'], info['height']
        if abs(info['fps'] - fps) > 0.01:
            add(items, 'video_fps', 'error',
                '视频帧率 %.3f 与 timeline meta.fps=%s 不一致，帧映射失准' % (info['fps'], fps))
        if info['duration'] and info['duration'] < total - 0.05:
            add(items, 'video_duration', 'error',
                '视频时长 %.2fs < timeline 总时长 %.2fs，尾部帧不存在' % (info['duration'], total))
        elif info['duration'] and info['duration'] > total + 0.5:
            add(items, 'video_duration', 'warning',
                '视频时长 %.2fs > 总时长 %.2fs（尾卡/富余），人工确认' % (info['duration'], total))
        rows = load_jsonl(args.boxes, items)
        check_av(video, ctx, info['duration'] or total, items)
        check_coverage(rows, ctx, items)
        if vw and vh:
            check_coordinates(rows, ctx, vw, vh, items)
            check_text_evidence(video, ctx, rows, vw, vh, items)
        tl_info = {'fps': fps, 'total_seconds': total, 'total_frames': ctx['total_frames'],
                   'shots': len(ctx['shots']), 'video': dict(info)}
    except ToolFail as e:
        add(items, 'tool_fail', 'error', str(e))
    except json.JSONDecodeError as e:
        add(items, 'tool_fail', 'error', 'timeline JSON 解析失败：%s' % e)
    except OSError as e:
        add(items, 'tool_fail', 'error', '读输入失败：%s' % e)

    errors = [i for i in items if i['severity'] == 'error']
    warnings = [i for i in items if i['severity'] == 'warning']
    report = {
        'tool': '视觉验收.py v3.1.1',
        'strict': not args.no_strict,
        'timeline': tl_info,
        'summary': {'errors': len(errors), 'warnings': len(warnings),
                    'pass': not errors and not any(i['check'] == 'tool_fail' for i in items)},
        'machine': items,
        'manual': MANUAL,
        'notes': ['像素检查不等于语义：本工具只做像素级机械检查，不替代人工视觉审核。',
                  '黑场全片一律 error；连续冻结只列 warning 交人工判读（静态卡需明确处理）。',
                  '各镜前 %.2fs 正文可见性以非装饰正文框 + 内容区亮度抽样作证据，不判语义。' % TEXT_EVIDENCE_S],
    }
    try:
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    except OSError as e:
        print('报告写不了：%s' % e, file=sys.stderr)
        return 2
    if args.no_strict:
        return 0
    if any(i['check'] == 'tool_fail' for i in items):
        return 2
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
