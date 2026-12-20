#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""风格验收.py — 风格参数落地验收（试片 pilot / 成片 final）。

读取 工具/风格执行.py 的 plan.json + 时间轴 + 风格包参考清单，实际解码两版 MP4（ffmpeg 抽帧、
逐帧差、像素色板/构图/字形/推近测量），并调用 工具/视觉验收.py 复用坐标/安全区/黑场验收。
产出 <试片|成片>报告.md + 对应 JSON + refs/ 参考对照图 + frames/ 实测帧。

铁律（写进报告，也写在这里）：
  1. 技术通过 ≠ 主观确认：需人工感知项留清单，工具不代填、不代签。
  2. 配置不能当实测：声明值只进「声明」列；实测列只放解码出来的像素/流数据，
     没有实测时如实标「执行证据」或「需人工感知」，不拿 style.json 冒充实测。
  3. 候选（rehearsal）/未登记风格不得进成片验收（stage=final 直接拒绝，退出码 3）。
  4. 旧五件包（legacy）与内置六套不假装完整新风格：参数不可对照时列缺口，不判「实测通过」。

用法：
  /usr/bin/python3 -B 工具/风格验收.py --plan <plan.json> --media-dir <双版 mp4+jsonl 目录>
      --out <报告目录> --stage pilot|final

退出码：0 通过 / 1 有 error 级问题 / 2 工具自身失败 / 3 stage 门禁拒绝（候选冒充正式等）。
"""
import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageStat

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"
QC = HERE / "视觉验收.py"

SIDES = {"landscape": "horizontal", "portrait": "vertical"}
VIDEOS = {"landscape": "horizontal.mp4", "portrait": "vertical.mp4"}
JSONLS = {"landscape": "horizontal.jsonl", "portrait": "vertical.jsonl"}
SAFE = {"landscape": {"left": 0.047, "top": 0.176, "right": 0.047, "bottom": 0.111},
        "portrait": {"left": 0.055, "top": 0.140, "right": 0.179, "bottom": 0.228}}
LOGICAL_W = {"landscape": 1920, "portrait": 1080}
REPORT_MD = {"pilot": "风格实现验收报告.md", "final": "成片风格验收报告.md"}
REPORT_JS = {"pilot": "风格实现验收.json", "final": "成片风格验收.json"}
DIMS = [("palette", "色板"), ("layout", "构图布局"), ("typography", "字号"),
        ("components", "组件"), ("animation", "动画"), ("camera", "推近"),
        ("rhythm", "节拍"), ("subtitle", "字幕"), ("audio", "声音")]

ANALYSIS_W = 960      # 实测抽帧宽度（色板/构图/字形）
THR_CHANGE = 0.45     # 切镜/镜内二次变化的帧差阈值（320 宽灰度均值）
THR_RAMP = 0.06       # 入退场斜坡逐帧差阈值
THR_GLYPH = 0.04      # 字形行的像素覆盖率阈值
THR_BG = 18           # 与页面底色差异阈值（判内容像素）
TOL_TOKEN = 30        # 色板匹配 RGB 距离容差
TOL_MARGIN = 0.006    # 安全区容差（比例）
GLYPH_RANGE = (0.45, 1.20)  # 字形高 / 声明字号 合理区间


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def die(msg, code=2):
    print(json.dumps({"ok": False, "error": str(msg)}, ensure_ascii=False, indent=2))
    sys.exit(code)


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dump(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def table(headers, rows):
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        cells = ["" if c is None else str(c).replace("|", "/") for c in r]
        out.append("| " + " | ".join(cells) + " |")
    return out


def run(cmd, timeout=170):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout or ""), (p.stderr or "")


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def probe(video):
    rc, out, err = run([FFPROBE, "-v", "error", "-show_entries",
                        "stream=codec_type,codec_name,width,height,r_frame_rate,sample_rate,"
                        "channels,bit_rate,duration:format=duration,size", "-of", "json", str(video)])
    if rc != 0:
        return None, (err or out).strip()[-400:]
    try:
        j = json.loads(out or "{}")
    except ValueError:
        return None, "ffprobe 输出非 JSON"
    res = {"video": None, "audio": None, "format": j.get("format") or {}}
    for st in j.get("streams") or []:
        kind = st.get("codec_type")
        if kind == "video" and res["video"] is None:
            fps = 0.0
            fr = str(st.get("r_frame_rate") or "")
            if "/" in fr:
                num, den = fr.split("/", 1)
                try:
                    fps = float(num) / float(den or 1)
                except (ValueError, ZeroDivisionError):
                    fps = 0.0
            elif fr:
                fps = _float(fr) or 0.0
            res["video"] = {"codec": st.get("codec_name"), "width": _int(st.get("width")),
                            "height": _int(st.get("height")), "fps": round(fps, 3),
                            "duration": _float(st.get("duration"))}
        elif kind == "audio":
            res["audio"] = {"codec": st.get("codec_name"), "sample_rate": _int(st.get("sample_rate")),
                            "channels": _int(st.get("channels")), "bit_rate": _int(st.get("bit_rate")),
                            "duration": _float(st.get("duration"))}
    return res, None


def volume(video, dur=None, limit_s=120):
    """volumedetect 实测平均/峰值音量；长片只抽前 60s，报告里注明抽检。"""
    pre = [] if (dur or 0) <= limit_s else ["-t", "60"]
    cmd = [FFMPEG, "-v", "info", "-nostdin"] + pre + ["-i", str(video), "-vn",
           "-af", "volumedetect", "-f", "null", os.devnull]
    rc, out, err = run(cmd)
    txt = (err or "") + (out or "")
    res = {"sampled": bool(pre), "returncode": rc}
    for key, pat in (("mean_volume", r"mean_volume:\s+(-?\d+(?:\.\d+)?) dB"),
                     ("max_volume", r"max_volume:\s+(-?\d+(?:\.\d+)?) dB")):
        m = re.search(pat, txt)
        res[key] = float(m.group(1)) if m else None
    if rc != 0 and res["mean_volume"] is None:
        res["error"] = txt.strip()[-300:]
    return res


def grab(video, t, width, out_png):
    """按时间点抽 1 帧（缩到 width 宽）并返回 RGB Image。"""
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    cmd = [FFMPEG, "-v", "error", "-nostdin", "-ss", "%.4f" % max(0.0, float(t)),
           "-i", str(video), "-frames:v", "1",
           "-vf", "scale=%d:-2:flags=area" % int(width), "-y", str(out_png)]
    rc, out, err = run(cmd)
    if rc != 0 or not out_png.is_file() or out_png.stat().st_size == 0:
        return None, (err or out).strip()[-300:]
    try:
        return Image.open(out_png).convert("RGB"), None
    except (OSError, ValueError) as e:
        return None, "抽帧不可读：%s" % e


REF_VIDEO_EXT = (".mp4", ".mov", ".m4v", ".mkv", ".webm")


def ref_image(path, side, role, outdir, width):
    """读风格参考：图片直接开，视频（motion 类）取 50% 时刻真实解码帧。

    manifest 允许 motion 角色用 .mp4；把 mp4 当图片读会失败，且不能据此判「缺参考」。
    返回 (Image|None, 错误文本, 取材说明|None)。
    """
    p = Path(path)
    if p.suffix.lower() not in REF_VIDEO_EXT:
        try:
            return Image.open(p).convert("RGB"), None, None
        except (OSError, ValueError) as e:
            return None, "%s（%s）" % (e, p.name), None
    info, perr = probe(str(p))
    dur = float(((info or {}).get("format") or {}).get("duration") or 0.0)
    if dur <= 0 or perr:
        return None, "参考视频时长不可读（%s）：%s" % (p.name, str(perr)[:120]), None
    t = dur * 0.5
    img, gerr = grab(str(p), t, width, Path(outdir) / ("ref_src_%s_%s.png" % (side, role)))
    if img is None:
        return None, "参考视频抽帧失败（%s）：%s" % (p.name, gerr), None
    return img, None, "参考为视频，取 %.2f s（50%% 处）真实解码帧" % t


def grab_window(video, t0, count, width, outdir, tag):
    """连续窗口抽帧（一次 ffmpeg 调用），返回 [(序号, Image)]；用于入退场/推近测量。"""
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    pattern = str(outdir / (tag + "_%03d.png"))
    cmd = [FFMPEG, "-v", "error", "-nostdin", "-ss", "%.4f" % max(0.0, float(t0)),
           "-i", str(video), "-frames:v", str(max(1, int(count))), "-start_number", "0",
           "-vf", "scale=%d:-2:flags=area" % int(width), "-y", pattern]
    rc, out, err = run(cmd)
    imgs = []
    for p in sorted(outdir.glob(tag + "_*.png")):
        try:
            k = int(p.stem.rsplit("_", 1)[-1])
            imgs.append((k, Image.open(p).convert("RGB")))
        except (OSError, ValueError):
            continue
    if not imgs:
        return [], (err or out).strip()[-300:]
    return imgs, None


def small(img, width=320):
    h = max(1, int(round(img.height * float(width) / float(img.width or 1))))
    return img.resize((int(width), h), Image.LANCZOS)


def diff(a, b, box=None):
    """两帧灰度平均绝对差（0..255）。"""
    if box:
        a, b = a.crop(box), b.crop(box)
    d = ImageChops.difference(a.convert("RGB"), b.convert("RGB")).convert("L")
    return round(float(ImageStat.Stat(d).mean[0]), 3)


def hexc(c):
    return "#%02x%02x%02x" % (int(c[0]), int(c[1]), int(c[2]))


def rgb_of(h):
    if isinstance(h, str) and re.match(r"^#[0-9a-fA-F]{6}$", h):
        return [int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)]
    return None


def dist(c1, c2):
    return math.sqrt(sum((float(a) - float(b)) ** 2 for a, b in zip(c1, c2)))


def palette(imgs, step=16, top=8):
    """把若干帧缩到 160 宽做颜色聚类；色块取 bin 内实测像素均值，避免格子中心把底色带偏。"""
    cnt = Counter()
    acc = {}
    total = 0
    for img in imgs:
        s = small(img, 160)
        for px in s.getdata():
            b = tuple((v // step) * step for v in px)
            cnt[b] += 1
            a = acc.get(b)
            if a is None:
                acc[b] = [float(px[0]), float(px[1]), float(px[2])]
            else:
                a[0] += px[0]
                a[1] += px[1]
                a[2] += px[2]
            total += 1
    rows = []
    for b, n in cnt.most_common(top):
        a = acc[b]
        rgb = [int(round(a[i] / float(n or 1))) for i in range(3)]
        rows.append({"hex": hexc(rgb), "rgb": rgb, "share": round(n / float(total or 1), 4)})
    return rows


MIN_SHARE = {"page": 0.10, "surface": 0.03, "field": 0.01, "text": 0.004,
             "muted": 0.001, "border": 0.002, "accent": 0.002}
CRITICAL = {"page", "surface", "text"}


def token_share(imgs, rgb, tol=TOL_TOKEN, width=240):
    """声明色在实测帧里的命中像素占比（RGB 逐通道容差）。"""
    hit = tot = 0
    for img in imgs:
        s = small(img, width)
        for px in s.getdata():
            tot += 1
            if abs(px[0] - rgb[0]) <= tol and abs(px[1] - rgb[1]) <= tol and abs(px[2] - rgb[2]) <= tol:
                hit += 1
    return round(hit / float(tot or 1), 4)


def exclusive_shares(imgs, named, tol=TOL_TOKEN, width=240):
    """字节板级颜色按「最近声明色」独占归属。

    深色风格的 page/surface/field 常常只差 10-20/通道，落在 ±30 容差里会互相吞并：
    page=#0F1720 的像素同时算 surface=#1B2530 命中，surface 就虚高到 96%。最近色归属后，
    每个像素只计给最接近的那个声明色，占比才是真实的落地面积。
    """
    names = list(named)
    cnt = {n: 0 for n in names}
    tot = 0
    for img in imgs:
        s = small(img, width)
        for px in s.getdata():
            tot += 1
            best, bd = None, tol
            for n in names:
                c = named[n]
                d = max(abs(px[0] - c[0]), abs(px[1] - c[1]), abs(px[2] - c[2]))
                if d <= bd:
                    best, bd = n, d
            if best:
                cnt[best] += 1
    return {n: round(cnt[n] / float(tot or 1), 4) for n in names}


def content_bbox(img, bg, tol=THR_BG):
    """非底色像素的外接框 + 覆盖率（页面底色由实测色板给出）。"""
    d = ImageChops.difference(img.convert("RGB"),
                              Image.new("RGB", img.size, tuple(bg))).convert("L")
    mask = d.point(lambda v: 255 if v > tol else 0)
    bb = mask.getbbox()
    share = round(float(ImageStat.Stat(mask).mean[0]) / 255.0, 4)
    return ([int(v) for v in bb] if bb else None), share


def clamp_rect(rect, w, h):
    x0, y0, x1, y1 = [int(v) for v in rect]
    x0, x1 = max(0, min(w, x0)), max(0, min(w, x1))
    y0, y1 = max(0, min(h, y0)), max(0, min(h, y1))
    if x1 - x0 < 4 or y1 - y0 < 4:
        return None
    return (x0, y0, x1, y1)


def dominant_in(img, rect, top=1):
    """指定矩形内的主色（实测）。"""
    box = clamp_rect(rect, img.width, img.height)
    if not box:
        return None
    crop = img.crop(box)
    p = palette([crop], top=top)
    return p[0]["rgb"] if p else None


def glyph_band(img, rect, surface, tol=22):
    """矩形内字形实高：逐行统计与底色有差异的像素占比。"""
    box = clamp_rect(rect, img.width, img.height)
    if not box:
        return None
    reg = img.crop(box)
    d = ImageChops.difference(reg, Image.new("RGB", reg.size, tuple(surface))).convert("L")
    mask = d.point(lambda v: 255 if v > tol else 0)
    rows = [float(ImageStat.Stat(mask.crop((0, y, mask.width, y + 1))).mean[0]) / 255.0
            for y in range(mask.height)]
    hit = [i for i, r in enumerate(rows) if r >= THR_GLYPH]
    if not hit:
        return {"height": 0, "band": None}
    cols = [float(ImageStat.Stat(mask.crop((x, 0, x + 1, mask.height))).mean[0]) / 255.0
            for x in range(mask.width)]
    chit = [i for i, c in enumerate(cols) if c >= THR_GLYPH]
    return {"height": hit[-1] - hit[0] + 1, "band": [hit[0], hit[-1] + 1],
            "width": (chit[-1] - chit[0] + 1) if chit else 0}


def share_inside(img, rect, base, tol=THR_BG):
    """矩形内与 base 色不同的像素占比（判组件/装饰是否真的在画）。"""
    box = clamp_rect(rect, img.width, img.height)
    if not box:
        return None
    crop = img.crop(box)
    d = ImageChops.difference(crop, Image.new("RGB", crop.size, tuple(base))).convert("L")
    mask = d.point(lambda v: 255 if v > tol else 0)
    return round(float(ImageStat.Stat(mask).mean[0]) / 255.0, 4)


def load_boxes(path):
    rows, bad = {}, 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                fr = int(rec.get("frame"))
            except (ValueError, TypeError, AttributeError):
                bad += 1
                continue
            rows[fr] = rec
    return rows, bad


def getp(plan, section, key, default=None):
    v = ((plan.get("style") or {}).get("params") or {}).get(section) or {}
    if not isinstance(v, dict):
        return default
    val = v.get(key)
    return default if val is None else val


def sample_frames(plan):
    """抽帧集合：每镜首/中/末 + 入场后基线 + 退场前基线（用于镜内二次变化判定）。"""
    fps = int(plan["fps"])
    total = int(plan["total_frames"])
    enter = float(getp(plan, "animation", "enterDuration", 0.3))
    stag = float(getp(plan, "animation", "staggerDelay", 0.0))
    exitd = float(getp(plan, "animation", "exitDuration", 0.2))
    sel = set()
    for s in plan.get("shots") or []:
        a, b = int(s["frames"][0]), int(s["frames"][1])
        n = b - a
        if n <= 1:
            continue
        sel.add(a)
        if n > 2:
            sel.add(a + n // 2)
        sel.add(b - 1)
        settle = int(round((enter + stag * 2 + 0.05) * fps)) + 2
        if n > settle + int(round(exitd * fps)) + 8:
            sel.add(min(b - 2, a + settle))
            sel.add(max(a + 1, b - 2 - int(round(exitd * fps))))
    return sorted(f for f in sel if 0 <= f < total)


def tokens_of(plan):
    t = (plan.get("style") or {}).get("tokens") or {}
    return {k: v for k, v in t.items() if isinstance(v, str)}


def tok(tokens, names):
    for n in names:
        v = tokens.get(n)
        if isinstance(v, str) and rgb_of(v):
            return v
    return None


SEV = {"pass": None, "deviation": "warn", "evidence_only": "info",
       "manual": "info", "skipped": "info", "error": "error", "unsupported": "info"}


def mk(dim, check, status, measured=None, declared=None, note=""):
    return {"dim": dim, "check": check, "status": status,
            "severity": SEV.get(status, "info"),
            "measured": measured, "declared": declared, "note": note}


def rect_scaled(rect, k):
    return [int(round(v * k)) for v in rect]


def boxes_for(rec, sid=None, role=None, bid=None):
    for b in (rec or {}).get("boxes") or []:
        if bid is not None and b.get("id") == bid:
            return b
        if role is not None and b.get("role") == role and (sid is None or str(b.get("id", "")) == sid):
            return b
    return None


def dim_palette(mids, tokens):
    imgs = [im for _, _, im in mids]
    sampled = palette(imgs, top=10)
    checks = []
    keys = [("page", ["page", "paper", "bg", "background"]),
            ("surface", ["surface", "card"]), ("field", ["field"]),
            ("text", ["text", "ink"]), ("muted", ["muted"]),
            ("border", ["border"]), ("accent", ["accent", "stamp", "highlight"])]
    shares = {}
    tok_rgb = {}
    for name, aliases in keys:
        v = tok(tokens, aliases)
        if v and rgb_of(v):
            tok_rgb[name] = rgb_of(v)
    tok_ex = exclusive_shares(imgs, tok_rgb) if (len(tok_rgb) >= 2 and imgs) else {}
    for name, aliases in keys:
        v = tok(tokens, aliases)
        if not v:
            checks.append(mk("palette", "token " + name, "unsupported", None, None,
                             "风格未声明 %s 色" % name))
            continue
        rgb = rgb_of(v)
        if not rgb or not imgs:
            continue
        if name in tok_ex:
            share = tok_ex[name]
            how = "独占占比 %.3f%%（最近声明色归属，容差 ±%d/通道）"
        else:
            share = token_share(imgs, rgb)
            how = "命中占比 %.3f%%（容差 ±%d/通道）"
        shares[name] = share
        thr = MIN_SHARE.get(name, 0.002)
        if share >= thr:
            st = "pass"
        elif name in CRITICAL and share < thr * 0.3:
            st = "error"
        else:
            st = "deviation"
        checks.append(mk("palette", "token " + name, st,
                         how % (share * 100.0, TOL_TOKEN),
                         "%s = %s（期望 ≥ %.1f%%）" % (name, v, thr * 100.0),
                         "" if st == "pass" else "声明色在实测帧里落地面积过小：可能未应用、被相邻色吞并或只用于极小块"))
    manual = ["色板观感是否符合风格参考（冷暖/明度/饱和度关系）"]
    return {"checks": checks, "sampled": sampled, "shares": shares, "manual": manual}


def safe_px(side, logical_w, logical_h):
    s = SAFE[side]
    return {"left": s["left"] * logical_w, "top": s["top"] * logical_h,
            "right": s["right"] * logical_w, "bottom": s["bottom"] * logical_h}


def dim_layout(plan, side, mids, boxes_rows, tokens, logical_w, logical_h, k, bs, page_rgb):
    """版面验收：像素外接框只用于交叉校验，安全区按当帧 boxes 的 role 判。

    口径与 视觉验收.py 一致：text/subtitle 越界 = error；decoration/component 越界只提示
    （项目不把装饰压边当拦截，见 视觉验收.py 的 overlap_decoration 只记 warning）。
    """
    checks = []
    saf = safe_px(side, logical_w, logical_h)
    tol = max(TOL_MARGIN * logical_w, 3.0)
    role_bad = 0
    empty = 0
    for sid, fr, img in mids:
        bb, share = content_bbox(img, page_rgb or (0, 0, 0))
        if not bb:
            empty += 1
            checks.append(mk("layout", "%s 内容外接框" % sid, "deviation", "整帧等于底色", None,
                             "该镜没有可测内容像素"))
            continue
        lb = [bb[0] * k, bb[1] * k, bb[2] * k, bb[3] * k]
        rec = boxes_rows.get(fr) or {}
        boxes = rec.get("boxes") or []
        if boxes:
            miss, off = [], []
            for b in boxes:
                if b.get("role") not in ("text", "subtitle"):
                    continue
                rr = clamp_rect(rect_scaled(b.get("rect") or [], bs), img.width, img.height)
                if not rr:
                    continue
                ibb, _ = content_bbox(img.crop(rr), page_rgb or (0, 0, 0))
                if ibb is None:
                    miss.append(str(b.get("id")))
                    continue
                w = max(1.0, rr[2] - rr[0])
                h = max(1.0, rr[3] - rr[1])
                dx = abs(((ibb[0] + ibb[2]) / 2.0 - w / 2.0) / w)
                dy = abs(((ibb[1] + ibb[3]) / 2.0 - h / 2.0) / h)
                if dx > 0.35 or dy > 0.35:
                    off.append("%s(偏移 %.0f%%/%.0f%%)" % (b.get("id"), dx * 100.0, dy * 100.0))
            n_txt = len([b for b in boxes if b.get("role") in ("text", "subtitle")])
            if miss:
                checks.append(mk("layout", "%s 文字框内有内容" % sid, "error",
                                 "boxes 指定的文字区无内容像素：%s" % ", ".join(miss),
                                 "当帧 boxes 来自 %s" % rec.get("source", "jsonl"),
                                 "成片与 boxes/jsonl 不是同一版：本镜的版面/字号/组件结论不可信"))
            elif off:
                checks.append(mk("layout", "%s 文字框对位" % sid, "deviation",
                                 "文字墨迹中心相对框偏移过大：%s" % ", ".join(off),
                                 "容差 35% 框宽/框高",
                                 "文字对齐/换行可能与 boxes 假设不同：需人工看该镜排版"))
            else:
                checks.append(mk("layout", "%s 文字框对位" % sid, "pass",
                                 "%d 个文字/字幕框内都有内容像素，墨迹中心与框中心偏差 <35%%" % n_txt,
                                 "boxes 来自 %s" % rec.get("source", "jsonl")))
        for b in boxes:
            role = str(b.get("role") or "")
            if role not in ("text", "subtitle", "decoration", "component"):
                continue
            rect = b.get("rect") or []
            if len(rect) < 4:
                continue
            over = [rect[0] - saf["left"], rect[1] - saf["top"],
                    (logical_w - rect[2]) - saf["right"], (logical_h - rect[3]) - saf["bottom"]]
            out = [n for n, v in zip(("左", "上", "右", "下"), over) if v < -tol]
            if not out:
                continue
            msg = "%s 外框 %.0f/%.0f/%.0f/%.0f 越过安全区：%s" % (
                b.get("id"), rect[0], rect[1], rect[2], rect[3], "/".join(out))
            if role in ("text", "subtitle"):
                role_bad += 1
                checks.append(mk("layout", "%s 文字安全区" % b.get("id"), "error", msg,
                                 "安全区 %.0f/%.0f/%.0f/%.0f px" % (saf["left"], saf["top"], saf["right"], saf["bottom"]),
                                 "文字/字幕越界：手机端会被裁或被 UI 遮挡，必须改布局"))
            else:
                checks.append(mk("layout", "%s 装饰安全区" % b.get("id"), "deviation", msg,
                                 "安全区 %.0f/%.0f/%.0f/%.0f px" % (saf["left"], saf["top"], saf["right"], saf["bottom"]),
                                 "装饰/组件越界（视觉验收.py 只对文字字幕判越界）：需人工确认观感，不算拦截项"))
        if not boxes:
            margins = [lb[0], lb[1], logical_w - lb[2], logical_h - lb[3]]
            over = [margins[0] - saf["left"], margins[1] - saf["top"],
                    margins[2] - saf["right"], margins[3] - saf["bottom"]]
            bad = [n for n, v in zip(("左", "上", "右", "下"), over) if v < -tol]
            checks.append(mk("layout", "%s 安全区内缩" % sid, "pass" if not bad else "error",
                             "当帧无 boxes，退回像素外接框内缩 %.0f/%.0f/%.0f/%.0f px%s" % (
                                 margins[0], margins[1], margins[2], margins[3],
                                 "；越界方向 %s" % "/".join(bad) if bad else ""),
                             "安全区 %.0f/%.0f/%.0f/%.0f px" % (saf["left"], saf["top"], saf["right"], saf["bottom"]),
                             "无 boxes 时只能用像素外接框（含装饰）判安全区：结果偏保守"))
        if share > 0.9:
            checks.append(mk("layout", "%s 版面留白" % sid, "deviation",
                             "内容像素占比 %.1f%%" % (share * 100.0), None,
                             "几乎整帧都是内容像素：底色与内容边界分辨不出，留白无法验证"))
    if role_bad == 0 and mids:
        checks.append(mk("layout", "文字/字幕安全区", "pass",
                         "%d 个抽样镜的文字与字幕外框都在安全区内（boxes 口径）" % len(mids),
                         "安全区 %.0f/%.0f/%.0f/%.0f px" % (saf["left"], saf["top"], saf["right"], saf["bottom"])))
    surf = tok(tokens, ["surface", "card"])
    for sid in [s.get("id") for s in plan.get("shots") or []]:
        card = None
        for fr, rec in boxes_rows.items():
            if rec.get("shot") != sid:
                continue
            card = boxes_for(rec, bid="%s-card" % sid)
            if card:
                break
        if not card:
            continue
        img = next((im for s2, _, im in mids if s2 == sid), None)
        if img is None or page_rgb is None:
            continue
        rr = rect_scaled(card["rect"], bs)
        dom = dominant_in(img, rr)
        sep = round(dist(dom, page_rgb), 1) if dom else 0.0
        st = "pass" if sep >= 12 else "deviation"
        checks.append(mk("layout", "%s 卡面区分度" % sid, st,
                         "卡面主色 %s，与页面底色距离 %.1f" % (hexc(dom) if dom else "无", sep),
                         "page = %s / surface = %s" % (hexc(page_rgb), surf or "未声明"),
                         "" if st == "pass" else "卡面与页面底色过于接近：只靠圆角/描边区分，浅色投屏会糊成一片"))
        if surf and rgb_of(surf):
            dom = dominant_in(img, rr)
            if dom:
                dd = round(dist(dom, rgb_of(surf)), 1)
                checks.append(mk("layout", "%s 卡面主色" % sid,
                                 "pass" if dd <= TOL_TOKEN else ("deviation" if dd <= 120 else "error"),
                                 "卡内主色 %s，距离 %.1f" % (hexc(dom), dd), "surface = %s" % surf,
                                 "" if dd <= TOL_TOKEN else "卡面主色与声明 surface 不一致"))
    if mids and empty == len(mids):
        checks.append(mk("layout", "整片内容像素", "error", "%d/%d 个抽样帧全等于底色" % (empty, len(mids)),
                         None, "整片无内容像素：疑似黑片/空片，或页面底色判错"))
    if not checks:
        checks.append(mk("layout", "版面", "unsupported", None, None, "无可用帧或未声明底色"))
    manual = ["卡片圆角半径观感（%s）" % (getp(plan, "layout", "cardRadius", "未声明")),
              "卡内外留白比例与呼吸感（cardPadding=%s / cardGap=%s）" % (
                  getp(plan, "layout", "cardPadding", "未声明"),
                  getp(plan, "layout", "cardGap", "未声明")),
              "横竖版构图对位与视觉重心"]
    return {"checks": checks, "manual": manual}


def dim_typography(plan, mids, boxes_rows, tokens, bs, k, logical_w):
    checks = []
    surf = tok(tokens, ["surface", "card", "field"])
    surf_rgb = rgb_of(surf) if surf else None
    got = 0
    for sid, fr, img in mids:
        rec = boxes_rows.get(fr) or {}
        for role, key, dim in (("%s-title" % sid, "titleSize", "标题"),
                               ("%s-body" % sid, "bodySize", "正文")):
            b = boxes_for(rec, bid=role)
            if not b:
                continue
            base = surf_rgb or dominant_in(img, rect_scaled(b["rect"], bs))
            if base is None:
                continue
            band = glyph_band(img, rect_scaled(b["rect"], bs), base)
            if not band or not band.get("height"):
                checks.append(mk("typography", "%s %s字形实高" % (sid, dim), "manual",
                                 "未测到字形像素", "%s = %s" % (key, getp(plan, "typography", key, "未声明")),
                                 "字色贴底色或该镜无字：字号只能人工看"))
                continue
            hh = band["height"] * k
            decl = _float(getp(plan, "typography", key))
            if not decl:
                checks.append(mk("typography", "%s %s字形实高" % (sid, dim), "unsupported",
                                 "实测 %.0f px" % hh, None, "风格未声明 %s" % key))
                continue
            ratio = hh / decl
            if GLYPH_RANGE[0] <= ratio <= GLYPH_RANGE[1]:
                st, note = "pass", ""
            elif 0.30 <= ratio < GLYPH_RANGE[0] or GLYPH_RANGE[1] < ratio <= 1.80:
                st, note = "deviation", "字形实高与声明字号偏差较大（含字体差异/行高遮挡）"
            else:
                st, note = "error", "字形实高严重偏离声明字号"
            got += 1
            checks.append(mk("typography", "%s %s字形实高" % (sid, dim), st,
                             "实测 %.0f px（比值 %.2f）" % (hh, ratio),
                             "%s = %s px" % (key, decl), note))
    if not got:
        checks.append(mk("typography", "字形实高", "manual", "无数可测字形", None,
                         "字号需人工对照参考帧"))
    manual = ["字体家族与字重是否为风格参考同款（titleSize=%s / bodySize=%s）" % (
        getp(plan, "typography", "titleSize", "未声明"),
        getp(plan, "typography", "bodySize", "未声明")),
              "字距、行距、单行字数的断行观感"]
    return {"checks": checks, "manual": manual}


def dim_components(plan, mids, boxes_rows, tokens, bs, page_rgb):
    checks = []
    page = page_rgb
    bindings = ((plan.get("style") or {}).get("params") or {}).get("bindings") or {}
    if not isinstance(bindings, dict):
        bindings = {}
    seen = set()
    for s in plan.get("shots") or []:
        sid = str(s.get("id"))
        comp = s.get("component")
        fn = s.get("function")
        img = next((im for s2, _, im in mids if s2 == sid), None)
        rec = next((r for fr, r in boxes_rows.items() if r.get("shot") == sid), None)
        if img is not None and rec is not None:
            cb = boxes_for(rec, bid="%s-comp" % sid)
            if cb:
                share = share_inside(img, rect_scaled(cb["rect"], bs), page)
                st = "pass" if share is not None and share >= 0.01 else "deviation"
                if cb["rect"][2] - cb["rect"][0] < 20 or cb["rect"][3] - cb["rect"][1] < 20:
                    st = "manual"
                checks.append(mk("components", "%s 组件区绘制" % sid, st,
                                 "组件区非底色像素占比 %.2f%%" % ((share or 0) * 100.0),
                                 "component = %s" % comp,
                                 "" if st == "pass" else "组件区几乎没有像素：组件可能空白或只画了边框"))
        hit = None
        for k2, v2 in (bindings or {}).items():
            if isinstance(v2, str) and k2 and k2 in (fn or ""):
                hit = (k2, v2)
                break
        if hit:
            st = "pass" if comp == hit[1] else "deviation"
            checks.append(mk("components", "%s 绑定落地" % sid, st,
                             "实际 component = %s" % comp,
                             "bindings[%s] = %s（镜功能「%s」）" % (hit[0], hit[1], fn),
                             "" if st == "pass" else "绑定的组件与实际渲染组件不一致：风格绑定未驱动该镜"))
        elif bindings:
            checks.append(mk("components", "%s 绑定落地" % sid, "evidence_only",
                             "实际 component = %s" % comp,
                             "bindings 无匹配「%s」的键" % fn, "该镜功能标签未被任何风格绑定覆盖"))
        if comp:
            seen.add("%s@%s" % (comp, s.get("component_version")) )
    checks.append(mk("components", "用到的组件版本", "evidence_only",
                     "、".join(sorted(seen)) or "无", None,
                     "版本取自 plan，未在此处重新对 registry 校验"))
    manual = ["组件内部元素（图标/箭头/分支线）是否与风格参考同形态",
              "组件在横竖两版的重排是否合理（同一语义不同布局）"]
    return {"checks": checks, "manual": manual}


def content_share(img, page_rgb):
    return share_inside(img, [0, 0, img.width, img.height], page_rgb) or 0.0


def ramp_shares(video, t0, count, page_rgb, outdir, tag):
    imgs, err = grab_window(video, t0, count, ANALYSIS_W, outdir, tag)
    if not imgs:
        return [], err
    return [round(content_share(im, page_rgb), 4) for _, im in imgs], None


def dim_animation(plan, side, video, fps, page_rgb, outdir, shots):
    checks = []
    enter = float(getp(plan, "animation", "enterDuration", 0.3))
    exitd = float(getp(plan, "animation", "exitDuration", 0.2))
    stag = float(getp(plan, "animation", "staggerDelay", 0.12))
    easing = getp(plan, "animation", "easing", "easeOutCubic")
    got = 0
    for s in shots:
        sid = str(s.get("id"))
        a, b = int(s["frames"][0]), int(s["frames"][1])
        n = b - a
        if n < 4:
            continue
        cnt = max(4, min(14, n))
        seq, err = ramp_shares(video, a / float(fps), cnt, page_rgb, outdir, "an_e_" + side + "_" + sid)
        if not seq:
            checks.append(mk("animation", "%s 入场上采样" % sid, "unsupported", None, None, err or "抽帧失败"))
            continue
        hi = max(seq)
        if hi < 0.01:
            checks.append(mk("animation", "%s 入场" % sid, "manual", "镜内几乎无内容像素",
                             "enterDuration = %s s" % enter, "该镜无可见内容，入场时长无法测"))
            continue
        i10 = next((i for i, v in enumerate(seq) if v >= 0.15 * hi), None)
        i90 = next((i for i, v in enumerate(seq) if v >= 0.90 * hi), None)
        if i90 is None:
            i90 = len(seq) - 1
        i10 = 0 if i10 is None else i10
        em = round((i90 - i10) / float(fps), 3)
        lo = max(0.0, enter - 0.10)
        high = enter + 2.0 * stag + 0.10
        st = "pass" if lo <= em <= high else "deviation"
        checks.append(mk("animation", "%s 入场时长" % sid, st,
                         "实测 %.2f s（内容占比 15%%→90%%）" % em,
                         "enterDuration = %.2f s（含两次错峰上限 %.2f s）" % (enter, high),
                         "" if st == "pass" else "入场节奏与声明不符：可能未生效或叠加了错峰"))
        got += 1
        t0 = (b - 1 - cnt + 1) / float(fps)
        seq2, err2 = ramp_shares(video, t0, cnt, page_rgb, outdir, "an_x_" + side + "_" + sid)
        if not seq2:
            checks.append(mk("animation", "%s 退场上采样" % sid, "unsupported", None, None, err2 or "抽帧失败"))
            continue
        hi2 = max(seq2)
        if hi2 < 0.01:
            checks.append(mk("animation", "%s 退场" % sid, "manual", "镜尾几乎无内容像素",
                             "exitDuration = %s s" % exitd, "该镜无可见内容，退场时长无法测"))
            continue
        full = [i for i, v in enumerate(seq2) if v >= 0.90 * hi2]
        xm = round((len(seq2) - 1 - full[-1]) / float(fps), 3) if full else round((len(seq2) - 1) / float(fps), 3)
        st2 = "pass" if abs(xm - exitd) <= 0.12 else "deviation"
        checks.append(mk("animation", "%s 退场时长" % sid, st2,
                         "实测 %.2f s（满幅帧到镜尾）" % xm, "exitDuration = %.2f s" % exitd,
                         "" if st2 == "pass" else "退场节奏与声明不符"))
    if not got:
        checks.append(mk("animation", "入场/退场", "manual", None, None, "无足够帧可测"))
    checks.append(mk("animation", "错峰与缓动", "evidence_only", None,
                     "staggerDelay = %s s / easing = %s" % (stag, easing),
                     "错峰间隔与缓动曲线取 plan 的声明值；像素只能证明总时长，无法分辨曲线"))
    manual = ["入场手感（是否有硬切、错峰是否自然、缓动是否过冲）",
              "退场是否干脆、有无拖尾"]
    return {"checks": checks, "manual": manual}


def card_bounds(img, rect, page_rgb, pad=0.10):
    x0, y0, x1, y1 = rect
    dx = max(6, int((x1 - x0) * pad))
    dy = max(6, int((y1 - y0) * pad))
    box = clamp_rect([x0 - dx, y0 - dy, x1 + dx, y1 + dy], img.width, img.height)
    if not box:
        return None
    bb, _ = content_bbox(img.crop(box), page_rgb)
    if not bb:
        return None
    return [bb[2] - bb[0], bb[3] - bb[1]]


def dim_camera(plan, side, video, fps, page_rgb, bs, boxes_rows, outdir, shots):
    checks = []
    used = 0
    for s in shots:
        cam = s.get("camera") or {}
        sid = str(s.get("id"))
        if not cam.get("enabled"):
            continue
        win = cam.get("window") or {}
        sf, ef = _int(win.get("startFrame")), _int(win.get("endFrame"))
        zoom = _float(cam.get("zoomScale")) or 1.0
        dur = _float(cam.get("zoomDuration"))
        if sf is None or ef is None:
            checks.append(mk("camera", "%s 推近峰值" % sid, "manual", None,
                             "zoomScale = %.2f" % zoom, "该镜声明推近但没有窗口，无法定位实测帧"))
            continue
        rec = next((r for fr, r in boxes_rows.items() if r.get("shot") == sid), None)
        card = boxes_for(rec, bid="%s-card" % sid) if rec else None
        if not card:
            checks.append(mk("camera", "%s 推近峰值" % sid, "unsupported", None, None,
                             "该镜无卡片框，推近只能人工看"))
            continue
        base = grab(video, max(0, sf - 1) / float(fps), ANALYSIS_W, outdir / ("cam_" + side + "_" + sid + "_0.png"))[0]
        peak = grab(video, max(sf, ef - 1) / float(fps), ANALYSIS_W, outdir / ("cam_" + side + "_" + sid + "_1.png"))[0]
        if base is None or peak is None:
            checks.append(mk("camera", "%s 推近峰值" % sid, "unsupported", None, None, "抽帧失败"))
            continue
        rr = rect_scaled(card["rect"], bs)
        b1 = card_bounds(base, rr, page_rgb)
        b2 = card_bounds(peak, rr, page_rgb)
        if not b1 or not b2 or b1[0] < 8 or b1[1] < 8:
            checks.append(mk("camera", "%s 推近峰值" % sid, "manual", None,
                             "zoomScale = %.2f" % zoom, "卡框像素不足，无法测缩放比"))
            continue
        rw = round(b2[0] / float(b1[0]), 3)
        rh2 = round(b2[1] / float(b1[1]), 3)
        d = max(abs(rw - zoom), abs(rh2 - zoom))
        st = "pass" if d <= 0.04 else "deviation"
        checks.append(mk("camera", "%s 推近倍率" % sid, st,
                         "实测宽 %.3f×、高 %.3f×（窗口 %d-%d 帧 / %.2f s）" % (
                             rw, rh2, sf, ef, (ef - sf) / float(fps)),
                         "zoomScale = %.2f / zoomDuration = %s s" % (zoom, dur),
                         "" if st == "pass" else "推近倍率与声明不符：窗口位置或裁切方式可能不同"))
        used += 1
    if not used:
        checks.append(mk("camera", "推近", "skipped", None, None,
                         "plan 中无 camera.enabled 的镜头：本片未声明推近"))
    manual = ["推近的落点是否落在语义重点上", "推近过程中的画面稳定度与裁切边缘"]
    return {"checks": checks, "manual": manual}


def dim_rhythm(plan, side, video, fps, total, page_rgb, probe, outdir, shots):
    checks = []
    step = max(1, int(round(fps * 0.4)))
    grid = list(range(0, total, step))
    shares = []
    for f in grid:
        img = grab(video, f / float(fps), 320, outdir / ("gr_" + side + "_%04d.png" % f))[0]
        if img is None:
            continue
        shares.append((f, content_share(img, page_rgb), small(img, 320)))
    pairs = []
    for i in range(1, len(shares)):
        pairs.append((shares[i][0], diff(shares[i - 1][2], shares[i][2])))
    run, best = 0, (0.0, None)
    for f, dv in pairs:
        cut = any(int(s["frames"][0]) == f for s in shots)
        if dv < THR_CHANGE and not cut:
            run += 1
        else:
            sec = run * step / float(fps)
            if sec > best[0]:
                best = (sec, f)
            run = 0
    sec = run * step / float(fps)
    if sec > best[0]:
        best = (sec, grid[-1] if grid else 0)
    interval = _float(getp(plan, "rhythm", "informationInterval"))
    if interval and pairs:
        st = "pass" if best[0] <= interval + 0.5 else "deviation"
        checks.append(mk("rhythm", "最长静态段", st,
                         "%.1f s（止于第 %s 帧，采样步长 %.1f s）" % (best[0], best[1], step / float(fps)),
                         "informationInterval = %.1f s" % interval,
                         "" if st == "pass" else "画面长时间无变化：信息密度低于声明"))
    else:
        checks.append(mk("rhythm", "最长静态段", "unsupported", "%.1f s" % best[0], None,
                         "风格未声明 informationInterval 或采样不足"))
    durs = [round((int(s["frames"][1]) - int(s["frames"][0])) / float(fps), 3) for s in shots]
    rmin = _float(getp(plan, "rhythm", "minShotDuration"))
    rmax = _float(getp(plan, "rhythm", "maxShotDuration"))
    if rmin is not None and rmax is not None:
        bad = [d for d in durs if d < rmin - 0.05 or d > rmax + 0.05]
        st = "pass" if not bad else "deviation"
        checks.append(mk("rhythm", "镜头时长区间", st,
                         "实测 %.2f–%.2f s（%d 镜）" % (min(durs), max(durs), len(durs)),
                         "minShotDuration %.2f / maxShotDuration %.2f s" % (rmin, rmax),
                         "" if st == "pass" else "有镜头超出声明的时长区间"))
    else:
        checks.append(mk("rhythm", "镜头时长区间", "unsupported",
                         "实测 %.2f–%.2f s" % (min(durs), max(durs)), None,
                         "风格未声明 min/maxShotDuration"))
    vd = (probe or {}).get("video") or {}
    dur = vd.get("duration")
    if dur is not None:
        d = abs(float(dur) - float(plan["total_seconds"]))
        st = "pass" if d <= 1.5 / float(fps) else "deviation"
        checks.append(mk("rhythm", "总时长与计划", st, "视频 %.3f s" % float(dur),
                         "计划 %.3f s / %d 帧" % (float(plan["total_seconds"]), total),
                         "" if st == "pass" else "成片时长与时间轴计划不一致"))
    manual = ["切镜频率的观感是否与风格参考一致", "镜间呼吸与信息递进是否自然"]
    return {"checks": checks, "manual": manual}


def dim_subtitle(side, mids, boxes_rows, page_rgb, bs, logical_w, logical_h):
    checks = []
    limit = logical_h * (1.0 - SAFE[side]["bottom"])
    tol = TOL_MARGIN * logical_w
    bottoms = []
    absent = 0
    for sid, fr, img in mids:
        rec = boxes_rows.get(fr) or {}
        sub = None
        for b in rec.get("boxes") or []:
            if b.get("role") == "subtitle":
                sub = b
                break
        if not sub:
            absent += 1
            continue
        rt = [int(v) for v in sub["rect"]]
        bottom = rt[3]
        bottoms.append(bottom)
        st = "pass" if bottom <= limit + tol else "error"
        checks.append(mk("subtitle", "%s 字幕底边" % sid, st, "底边 y=%.0f px" % bottom,
                         "安全区底边 y<=%.0f px" % limit,
                         "" if st == "pass" else "字幕进入底部不安全区：手机端会被 UI 遮挡"))
        share = share_inside(img, rect_scaled(rt, bs), page_rgb)
        if share is not None and share <= 0.002:
            checks.append(mk("subtitle", "%s 字幕实画" % sid, "deviation",
                             "字幕区非底色像素占比 %.2f%%" % (share * 100.0), None,
                             "该帧字幕区几乎空白：字幕可能与底色同色或未绘制"))
    if not bottoms:
        checks.append(mk("subtitle", "字幕", "unsupported", "抽样帧内无字幕框", None,
                         "本片可能无字幕或抽到的帧都在无字幕区间"))
    else:
        span = max(bottoms) - min(bottoms)
        st = "pass" if span <= 2 else "deviation"
        checks.append(mk("subtitle", "字幕基线稳定", st, "底边极差 %.0f px" % span,
                         "同版内应为常量", "" if st == "pass" else "字幕底边跳动：排版未固定"))
        checks.append(mk("subtitle", "字幕字号来源", "evidence_only", "组件常量 37/32",
                         "未读取 style.typography",
                         "风格 typography 不驱动字幕字号：字幕可读性需人工确认，不能算风格达标"))
    manual = ["字幕与画面的遮挡关系", "字幕行宽与断句节奏是否易读"]
    return {"checks": checks, "manual": manual}


def dim_audio(probe, video, side, narr):
    checks = []
    au = (probe or {}).get("audio")
    if not au:
        checks.append(mk("audio", "音轨", "skipped", "无音频流",
                         "narration = %s" % narr,
                         "自录/无旁白口径：音频项按产线规则 SKIP，不当作通过也不当作失败"))
        return {"checks": checks, "manual": ["无音轨时的节奏替代（画面自身是否撑住口播空白）"]}
    sr = au.get("sample_rate")
    br = au.get("bit_rate")
    checks.append(mk("audio", "采样率",
                     "pass" if sr == 48000 else ("deviation" if sr else "unsupported"),
                     "%s Hz" % sr, "48000 Hz", "" if sr == 48000 else "采样率不是 48 kHz"))
    if br:
        st = "pass" if br >= 250000 else "deviation"
        checks.append(mk("audio", "码率", st, "%d bps（%.0f kbps）" % (br, br / 1000.0),
                         ">= 250000 bps", "" if st == "pass" else "码率低于产线硬闸 250 kbps"))
    else:
        checks.append(mk("audio", "码率", "unsupported", None, ">= 250000 bps",
                         "ffprobe 未报码率（可能为 VBR）"))
    vol = volume(video)
    if vol.get("mean_volume") is not None:
        m = vol["mean_volume"]
        st = "pass" if -30.0 <= m <= -6.0 else "deviation"
        checks.append(mk("audio", "平均音量", st,
                         "%.1f dB%s" % (m, "（前 60 s 抽检）" if vol.get("sampled") else ""),
                         "-30..-6 dB", "" if st == "pass" else "平均音量偏离常态区间，人声可能过小或削波"))
    if vol.get("max_volume") is not None:
        mx = vol["max_volume"]
        checks.append(mk("audio", "峰值音量",
                         "pass" if mx <= -1.0 else "deviation", "%.1f dB" % mx, "<= -1 dB",
                         "" if mx <= -1.0 else "峰值逼近 0 dB：有削波风险"))
    if vol.get("mean_volume") is None and vol.get("error"):
        checks.append(mk("audio", "音量实测", "unsupported", None, None,
                         "volumedetect 失败：%s" % str(vol["error"])[:160]))
    manual = ["旁白音量与音乐/音效平衡（本片无 BGM 时只看人声清晰度）",
              "音画对位与句读停顿"]
    return {"checks": checks, "manual": manual}


def analyze_side(plan, media_dir, side, narr, outdir):
    fps = int(plan["fps"])
    total = int(plan["total_frames"])
    outdir = Path(outdir)
    frames_dir = outdir / "frames"
    video = Path(media_dir) / VIDEOS[side]
    jsonl = Path(media_dir) / JSONLS[side]
    res = {"side": side, "video": str(video), "video_exists": video.is_file(),
           "boxes": str(jsonl), "boxes_exists": jsonl.is_file()}
    if not res["video_exists"]:
        res["error"] = "缺成片：%s" % video
        return res
    if not res["boxes_exists"]:
        res["error"] = "缺逐帧 boxes：%s" % jsonl
        return res
    pr, perr = probe(video)
    res["probe"] = pr
    if perr:
        res["probe_error"] = perr
    vd = (pr or {}).get("video") or {}
    lw = vd.get("width") or (1920 if side == "landscape" else 1080)
    lh = vd.get("height") or (1080 if side == "landscape" else 1920)
    res["logical"] = {"w": lw, "h": lh, "ratio": round(lw / float(lh), 4)}
    k = lw / float(ANALYSIS_W)
    bs = float(ANALYSIS_W) / lw
    boxes_rows, bad = load_boxes(jsonl)
    res["boxes_rows"] = len(boxes_rows)
    res["boxes_bad_lines"] = bad
    tokens = tokens_of(plan)
    shots = plan.get("shots") or []
    mids, frames_out = [], []
    grab_errors = []
    for s in shots:
        sid = str(s.get("id"))
        a, b = int(s["frames"][0]), int(s["frames"][1])
        f = (a + b) // 2 if b - a > 2 else a
        img, err = grab(video, f / float(fps), ANALYSIS_W, frames_dir / ("%s-%s.png" % (side, sid)))
        if img is None:
            grab_errors.append("%s: %s" % (sid, err))
            continue
        mids.append((sid, f, img))
        frames_out.append({"shot": sid, "frame": f, "time_s": round(f / float(fps), 3),
                          "file": "frames/%s-%s.png" % (side, sid)})
    res["frames"] = frames_out
    if grab_errors:
        res["grab_errors"] = grab_errors
    # 版面/字幕的底色参考取实测主色：声明色只用于色板比对，错了不该带偏构图判定
    p = palette([im for _, _, im in mids], top=1) if mids else []
    page_rgb = p[0]["rgb"] if p else [0, 0, 0]
    res["page_rgb"] = page_rgb
    res["page_rgb_declared"] = rgb_of(tok(tokens, ["page", "paper", "bg"]) or "") if tok(
        tokens, ["page", "paper", "bg"]) else None
    dims = {}
    dims["palette"] = dim_palette(mids, tokens)
    dims["layout"] = dim_layout(plan, side, mids, boxes_rows, tokens, lw, lh, k, bs, page_rgb)
    dims["typography"] = dim_typography(plan, mids, boxes_rows, tokens, bs, k, lw)
    dims["components"] = dim_components(plan, mids, boxes_rows, tokens, bs, page_rgb)
    dims["animation"] = dim_animation(plan, side, video, fps, page_rgb, outdir / "_win", shots)
    dims["camera"] = dim_camera(plan, side, video, fps, page_rgb, bs, boxes_rows, outdir, shots)
    dims["rhythm"] = dim_rhythm(plan, side, video, fps, total, page_rgb, pr, outdir / "_grid", shots)
    dims["subtitle"] = dim_subtitle(side, mids, boxes_rows, page_rgb, bs, lw, lh)
    dims["audio"] = dim_audio(pr, video, side, narr)
    res["dims"] = dims
    checks, manual = [], []
    for key, _name in DIMS:
        d = dims.get(key) or {}
        for c in d.get("checks") or []:
            checks.append(c)
        for m in d.get("manual") or []:
            manual.append({"dim": key, "item": m})
    res["checks"] = checks
    res["manual"] = manual
    res["summary"] = summarize(checks)
    return res


def summarize(checks):
    s = {"pass": 0, "deviation": 0, "error": 0, "manual": 0,
         "evidence_only": 0, "unsupported": 0, "skipped": 0}
    for c in checks:
        s[c["status"]] = s.get(c["status"], 0) + 1
    s["errors"] = s["error"]
    s["warns"] = s["deviation"]
    return s


def dep_rows(plan):
    rows = []
    cands = [Path(ROOT), HERE, Path.cwd()]
    for d in plan.get("cache_deps") or []:
        raw = str(d.get("file") or "")
        decl = d.get("sha256")
        p = None
        cp = Path(raw)
        if cp.is_absolute() and cp.is_file():
            p = cp
        else:
            for root in cands:
                q = (root / raw).resolve()
                if q.is_file():
                    p = q
                    break
        row = {"file": raw, "declared": decl, "path": str(p) if p else None,
               "exists": bool(p), "sha256": None, "drift": None}
        if p:
            row["sha256"] = sha256_file(p)
            if decl and row["sha256"] != decl:
                row["drift"] = True
            else:
                row["drift"] = False if decl else None
        rows.append(row)
    return rows


def verify_plan(plan):
    """复用 工具/风格执行.py:verify_render_inputs 的渲染前校验。

    理由：plan 里的 mode / production_allowed / cache_deps 都是可被人手改的字段，
    QA 若只信这几个字段，改一个 mode 就能让候选冒充正式。这里直接调用渲染端同一套
    校验（重算依赖摘要、查 _preview/_registration 收据、复核组件注册与版本），
    并把它的结论当作 final 的硬门槛。返回 (问题列表, 复用失败原因)。
    """
    for d in (str(HERE), str(ROOT / "组件库")):
        if d not in sys.path:
            sys.path.insert(0, d)
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("style_exec_for_qa", str(HERE / "风格执行.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        probs = mod.verify_render_inputs(plan) or []
        return [str(p) for p in probs], None
    except Exception as e:  # noqa: BLE001 - 复用失败要如实上报，不能让 final 静默放过
        return [], "%s: %s" % (type(e).__name__, e)


def gate(plan, stage, drift=None, drift_err=None):
    st = plan.get("style") or {}
    mode = st.get("mode")
    allowed = bool(st.get("production_allowed"))
    pre = "" if stage == "final" else "提示（试片不拦截）："
    reasons = []
    if not st.get("params"):
        reasons.append("无 style.json 参数：只能在试片口径评估，不能作为新风格验收")
    if mode == "rehearsal":
        reasons.append("风格处于候选人/试片模式（rehearsal）：不得进入成片验收")
    elif mode == "legacy":
        reasons.append("旧五件包兼容模式（legacy）：参数不生效，只列缺口不判风格达标")
    if not allowed:
        reasons.append("production_allowed = false：未经审核收据，不得用于正式制作")
    if drift_err:
        reasons.append(pre + "无法复用 风格执行.py 的渲染前校验（%s），成片验收不能放弃依赖/收据校验" % drift_err
                       if stage == "final" else
                       pre + "无法复用 风格执行.py 的渲染前校验（%s）" % drift_err)
    for d in drift or []:
        reasons.append(pre + "依赖/收据校验未通过（复用 风格执行.py）：" + d)
    ok = stage == "pilot" or (allowed and mode == "production")
    if stage == "final" and (drift or drift_err):
        ok = False
    return {"stage": stage, "mode": mode, "production_allowed": allowed, "ok": ok,
            "reasons": reasons, "drift": list(drift or []), "drift_err": drift_err,
            "verified": not drift_err}


def style_refs(plan):
    d = (plan.get("style") or {}).get("dir")
    if not d:
        return [], "风格无 style dir（legacy/内置套），无参考帧清单"
    mp = Path(d) / "examples" / "manifest.json"
    if not mp.is_file():
        return [], "缺 examples/manifest.json：%s" % mp
    try:
        m = read_json(mp)
    except (OSError, ValueError) as e:
        return [], "manifest.json 不可读：%s" % e
    items = []
    for it in m.get("items") or []:
        if not isinstance(it, dict):
            continue
        f = str(it.get("file") or "")
        p = mp.parent / f
        items.append({"side": it.get("side"), "role": it.get("role"), "file": f,
                      "path": str(p), "exists": p.is_file(),
                      "size": p.stat().st_size if p.is_file() else None})
    return items, None


def ref_frame(role, plan):
    shots = plan.get("shots") or []
    if not shots:
        return None, "无镜头"
    idx = {"opening": 0, "end": len(shots) - 1, "key": len(shots) // 2}.get(role)
    if role == "motion":
        for s in shots:
            w = (s.get("camera") or {}).get("window") or {}
            if w.get("endFrame") is not None:
                return int(w["endFrame"]) - 1, "推近窗口峰值帧（%s）" % s.get("id")
        idx = len(shots) // 2
    if idx is None:
        return None, "未知角色 %s" % role
    a, b = int(shots[idx]["frames"][0]), int(shots[idx]["frames"][1])
    f = (a + b) // 2 if b - a > 2 else a
    return f, "镜头 %s 中点帧" % shots[idx].get("id")


FONT_CANDIDATES = ("/System/Library/Fonts/PingFang.ttc",
                   "/System/Library/Fonts/Hiragino Sans GB.ttc",
                   "/System/Library/Fonts/Supplemental/Songti.ttc",
                   "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc")
_FONT_CACHE = {}


def label_font(size=16):
    """优先用系统 CJK 字体，避免中文标签渲染成方块。"""
    if size in _FONT_CACHE:
        return _FONT_CACHE[size]
    for fp in FONT_CANDIDATES:
        if Path(fp).is_file():
            try:
                _FONT_CACHE[size] = ImageFont.truetype(fp, size)
                return _FONT_CACHE[size]
            except OSError:
                continue
    _FONT_CACHE[size] = ImageFont.load_default()
    return _FONT_CACHE[size]


def stack_pair(ref_img, act_img, w, top_label, bottom_label):
    def fit(im):
        h = max(1, int(round(im.height * w / float(im.width or 1))))
        return im.resize((w, h), Image.LANCZOS)
    a = fit(ref_img)
    b = fit(act_img)
    gap = 14
    canvas = Image.new("RGB", (w, a.height + b.height + gap), (255, 255, 255))
    canvas.paste(a, (0, 0))
    canvas.paste(b, (0, a.height + gap))
    dr = ImageDraw.Draw(canvas)
    font = label_font(16)
    bar = int(getattr(font, "size", 16) * 1.6) or 22
    dr.rectangle([0, 0, w, bar], fill=(0, 0, 0))
    dr.text((6, int((bar - getattr(font, "size", 16)) / 2)), top_label, fill=(255, 255, 255), font=font)
    dr.rectangle([0, a.height + gap, w, a.height + gap + bar], fill=(0, 0, 0))
    dr.text((6, a.height + gap + int((bar - getattr(font, "size", 16)) / 2)), bottom_label,
            fill=(255, 255, 255), font=font)
    return canvas


def compare_refs(plan, side, video, fps, outdir, page_rgb):
    items, err = style_refs(plan)
    out = []
    refdir = Path(outdir) / "refs"
    for it in items:
        if it.get("side") != side:
            continue
        row = {"side": side, "role": it.get("role"), "file": it.get("file"),
               "ref_path": it.get("path"), "ref_exists": it.get("exists"),
               "compare": None, "deviations": [], "advice": []}
        if not it.get("exists"):
            row["deviations"].append("参考帧文件缺失，无法对照")
            row["advice"].append("补齐 examples/%s 后重跑对照" % it.get("file"))
            out.append(row)
            continue
        f, why = ref_frame(it.get("role"), plan)
        if f is None:
            row["deviations"].append(why)
            out.append(row)
            continue
        act, gerr = grab(video, f / float(fps), ANALYSIS_W, Path(outdir) / ("ref_act_%s_%s.png" % (side, it.get("role"))))
        if act is None:
            row["deviations"].append("实帧抽取失败：%s" % gerr)
            out.append(row)
            continue
        ref, rerr, rnote = ref_image(it["path"], side, it.get("role"), outdir, ANALYSIS_W)
        if ref is None:
            row["deviations"].append("参考帧不可读：%s" % rerr)
            out.append(row)
            continue
        if rnote:
            row["ref_note"] = rnote
        ref_small = small(ref, ANALYSIS_W)
        act_small = small(act, ANALYSIS_W)
        refdir.mkdir(parents=True, exist_ok=True)
        label = "%s-%s" % (side, it.get("role"))
        canvas = stack_pair(ref_small, act_small, ANALYSIS_W,
                            "参考帧 %s（%s/%s）%s" % (it.get("file"), side, it.get("role"),
                                                        "（" + rnote + "）" if rnote else ""),
                            "实帧 第 %d 帧（%s）" % (f, why))
        cpath = refdir / (label + ".png")
        canvas.save(cpath)
        row["compare"] = "refs/%s.png" % label
        rbb, rshare = content_bbox(ref_small, page_rgb)
        if rbb is None or rshare > 0.995:
            row["metrics"] = {"ref_placeholder": True,
                              "ref_frame": [ref.width, ref.height],
                              "ref_content_share": round(rshare or 1.0, 4)}
            row["deviations"].append("参考帧是纯色占位（内容像素 %.2f%%）：无法做像素级对照" %
                                     (100.0 - (rshare or 1.0) * 100.0))
            row["advice"].append("补真实参考帧（examples/%s）后重跑；本图只能证明画幅比" % it.get("file"))
            out.append(row)
            continue
        rs = palette([ref_small], top=4)
        as_ = palette([act_small], top=4)
        d0 = round(dist(rs[0]["rgb"], as_[0]["rgb"]), 1)
        row["metrics"] = {"ref_top": rs[0]["hex"], "act_top": as_[0]["hex"],
                         "top_color_distance": d0,
                         "ref_frame": [ref.width, ref.height],
                         "act_frame": [act.width, act.height]}
        if d0 > 60:
            row["deviations"].append("主色距离 %.0f：底色/主色与参考差异明显" % d0)
            row["advice"].append("对照参考图核对 page/surface 色值，或参考帧为本机不同色域")
        rb, rshare = content_bbox(ref_small, page_rgb)
        ab, ashare = content_bbox(act_small, page_rgb)
        if rb and ab:
            dm = round(abs(rshare - ashare), 3)
            row["metrics"]["content_share_ref"] = rshare
            row["metrics"]["content_share_act"] = ashare
            if dm > 0.10:
                row["deviations"].append("内容占比差 %.1f 个百分点：画面密度与参考不一致" % (dm * 100.0))
                row["advice"].append("按参考帧调内容块比例/留白，避免只改色不改构图")
        rot = round(ref.width / float(ref.height or 1), 4)
        aot = round(act.width / float(act.height or 1), 4)
        row["metrics"]["ref_aspect"] = rot
        row["metrics"]["act_aspect"] = aot
        if abs(rot - aot) > 0.02:
            row["deviations"].append("画幅比不一致（参考 %.3f / 实测 %.3f）：参考帧可能是另一画幅" % (rot, aot))
            row["advice"].append("确认 manifest 的 side 标注与参考帧实际画幅一致")
        if not row["deviations"]:
            row["deviations"].append("主色与内容占比在容差内（仅像素级相似，观感仍需人工确认）")
        out.append(row)
    return out, err


KEY_ALIAS = {"minShotDuration": "minShotDuration", "maxShotDuration": "maxShotDuration"}
PARAMS = [("layout", "cardRadius", "px"), ("layout", "cardPadding", "px"),
          ("layout", "cardGap", "px"), ("typography", "titleSize", "px"),
          ("typography", "bodySize", "px"), ("animation", "enterDuration", "s"),
          ("animation", "exitDuration", "s"), ("animation", "staggerDelay", "s"),
          ("animation", "easing", ""), ("camera", "zoomScale", "倍"),
          ("camera", "zoomDuration", "s"), ("rhythm", "minShotDuration", "s"),
          ("rhythm", "maxShotDuration", "s"), ("rhythm", "informationInterval", "s")]


def declared_text(plan, dim, key, unit):
    v = getp(plan, dim, key)
    if v is None:
        return "未声明"
    if isinstance(v, str):
        return v
    s = ("%.3f" % v).rstrip("0").rstrip(".") if isinstance(v, float) else str(v)
    return s + (" " + unit if unit else "")


def param_rows(plan, sides):
    rows = []
    for dim, key, unit in PARAMS:
        meas = []
        cand = {"横": [], "竖": []}
        for side in ("landscape", "portrait"):
            res = sides.get(side) or {}
            for c in res.get("checks") or []:
                if c["dim"] != dim:
                    continue
                if c["status"] not in ("pass", "deviation", "error", "evidence_only"):
                    continue
                if (KEY_ALIAS.get(key) or key).lower() not in (c.get("declared") or "").lower():
                    continue
                side_cn = "横" if side == "landscape" else "竖"
                cand[side_cn].append(c)
        for scn, cands in cand.items():
            if not cands:
                continue
            pick = next((c for c in cands if c["status"] in ("deviation", "error")), cands[0])
            tag = "（执行证据）" if pick["status"] == "evidence_only" else ""
            if pick["status"] in ("deviation", "error"):
                tag = "（%s）" % pick["status"]
            suffix = "（%d 镜中最差）" % len(cands) if len(cands) > 1 and tag else ""
            meas.append("%s %s%s%s" % (scn, pick["measured"] or "—", suffix, tag))
        rows.append((dim, key, declared_text(plan, dim, key, unit),
                     "；".join(meas) if meas else "无像素实测（见分维与人工项）"))
    return rows


def bind_rows(plan):
    b = ((plan.get("style") or {}).get("params") or {}).get("bindings")
    if not isinstance(b, dict) or not b:
        return []
    return [(k, v) for k, v in b.items() if isinstance(v, str)]


def side_checks_of(dim, sides):
    rows = []
    for side in ("landscape", "portrait"):
        res = sides.get(side) or {}
        if res.get("error"):
            continue
        for c in res.get("checks") or []:
            if c["dim"] == dim:
                rows.append((("横" if side == "landscape" else "竖"), c))
    return rows


def render_side_dim(dim, name, sides):
    out = ["### " + name, ""]
    rows = []
    for sd, c in side_checks_of(dim, sides):
        rows.append((sd, c["check"], c["status"], c["measured"] or "—",
                     c["declared"] or "—", c["note"] or ""))
    if rows:
        out += table(["版", "项", "判定", "实测", "声明/执行证据", "说明"], rows)
    else:
        out.append("（无该项检查：两版均未产出结果）")
    out.append("")
    manual = []
    for side in ("landscape", "portrait"):
        for m in (sides.get(side) or {}).get("manual") or []:
            if m["dim"] == dim and m["item"] not in [x["item"] for x in manual]:
                manual.append(m)
    if manual:
        out.append("需人工感知（未确认前不得宣告达标）：")
        for m in manual:
            out.append("- [ ] " + m["item"])
        out.append("")
    return out


def collect_errors(sides, qc, refs, deps=None):
    errors = []
    passes = warns = manual_n = evidence_n = 0
    for side in ("landscape", "portrait"):
        res = sides.get(side) or {}
        tag = "横" if side == "landscape" else "竖"
        if res.get("error"):
            errors.append(tag + "：" + str(res["error"]))
            continue
        s = res.get("summary") or {}
        warns += s.get("warns") or 0
        passes += s.get("pass") or 0
        evidence_n += s.get("evidence_only") or 0
        manual_n += len(res.get("manual") or [])
        for c in res.get("checks") or []:
            if c["status"] == "error":
                errors.append("%s %s：%s" % (tag, c["check"], c["measured"] or c["note"]))
        q = qc.get(side) or {}
        if q.get("failed"):
            errors.append("%s 视觉验收复用失败：%s" % (tag, str(q.get("error"))[:160]))
        else:
            for it in q.get("errors") or []:
                errors.append("%s 视觉验收 %s @第%s帧：%s" % (tag, it.get("check"), it.get("frame"), it.get("detail")))
    for r in refs.get("_errors") or []:
        errors.append(r)

    return {"errors": errors, "pass": passes, "warns": warns,
            "evidence_only": evidence_n, "manual": manual_n}


def render_report(plan, stage, sides, deps, gate, refs, qc, outdir):
    sty = plan.get("style") or {}
    title = REPORT_MD[stage].replace(".md", "")
    err = collect_errors(sides, qc, refs, deps)
    drift = [d for d in deps if d.get("drift")]
    err["warns"] += len(drift)
    md = []
    md.append("# " + title)
    md.append("")
    md.append("- 生成时间：" + now())
    md.append("- 验收口径：**%s**（%s）" % (stage, "第 7 步双版试片" if stage == "pilot" else "成片交付前"))
    md.append("- 风格：%s（mode = %s / version = %s）" % (sty.get("slug"), sty.get("mode"), sty.get("version"))
              )
    md.append("- 计划文件：%s（sha256 %s）" % (plan.get("__path"), str(plan.get("__sha"))[:16]))
    md.append("- 门禁：%s" % ("通过" if gate["ok"] else "**拒绝**"))
    md.append("")
    md.append("## 0. 结论摘要")
    md.append("")
    md.append("- 实测通过 %d 项；偏差 %d 项；错误 %d 项；仅执行证据 %d 项；需人工感知 %d 项。" % (
        err["pass"], err["warns"], len(err["errors"]), err["evidence_only"], err["manual"]))
    md.append("- 机械判定：%s" % ("未通过（错误项见分维与第 6 节）" if err["errors"] else "无 error 级问题"))
    if refs.get("_pending"):
        md.append("- 参考帧：**无参考待建立**（%s）。本报告只覆盖技术落地，不能当作风格验收通过。" %
                  (refs.get("_pending_note") or "风格还没有参考帧清单"))
    md.append("- **技术通过不等于主观确认**：第 7 节清单未逐项人看之前，本报告不能当作风格达标结论。")
    md.append("")
    md.append("## 1. 输入与依赖")
    md.append("")
    drows = []
    for d in deps:
        if d["drift"]:
            verdict = "**摘要漂移**"
        elif d["exists"] and d["declared"]:
            verdict = "一致"
        elif d["exists"]:
            verdict = "存在（计划未记摘要）"
        else:
            verdict = "缺失"
        drows.append((d["file"], "是" if d["exists"] else "否",
                      (str(d["declared"])[:12] if d["declared"] else "—"),
                      (str(d["sha256"])[:12] if d["sha256"] else "—"), verdict))
    if drows:
        md += table(["依赖文件", "存在", "计划摘要", "实测摘要", "判定"], drows)
    else:
        md.append("（plan 未记录 cache_deps）")
    md.append("")
    for side in ("landscape", "portrait"):
        res = sides.get(side) or {}
        vd = ((res.get("probe") or {}).get("video") or {})
        au = (res.get("probe") or {}).get("audio")
        md.append("- 成片（%s）：%s → %s×%s，%s fps，%.3f s；音轨：%s" % (
            "横" if side == "landscape" else "竖", res.get("video"),
            vd.get("width"), vd.get("height"), vd.get("fps"), vd.get("duration") or 0.0,
            ("%s / %s Hz / %s bps" % (au.get("codec"), au.get("sample_rate"), au.get("bit_rate")) if au else "无")))
    md.append("")
    md.append("## 2. 门禁与风格包缺口")
    md.append("")
    if stage == "final":
        md.append("- 依赖/收据校验：复用 工具/风格执行.py:verify_render_inputs（final 硬门槛；有任一问题即拒绝，退出码 3）")
    else:
        md.append("- 依赖/收据校验：复用 工具/风格执行.py:verify_render_inputs（试片只提示，不拦截）")
    if gate["reasons"]:
        for r in gate["reasons"]:
            md.append("- " + r)
    else:
        md.append("- 无门禁阻断项")
    for g in ((sty.get("evidence") or {}).get("gaps") or []):
        md.append("- 缺口：" + str(g))
    md.append("")
    md.append("## 3. 参数对照（声明 → 实测）")
    md.append("")
    md += table(["维度", "参数", "声明值", "实测"], param_rows(plan, sides))
    md.append("")
    brows = bind_rows(plan)
    if brows:
        md += table(["功能标签", "绑定组件"], brows)
        md.append("")
    md.append("## 4. 分维验收")
    md.append("")
    for key, name in DIMS:
        md += render_side_dim(key, name, sides)
    md.append("## 5. 参考对照")
    md.append("")
    any_ref = False
    for side in ("landscape", "portrait"):
        for r in refs.get(side) or []:
            any_ref = True
    if any_ref:
        for side in ("landscape", "portrait"):
            for r in refs.get(side) or []:
                if not r.get("compare"):
                    continue
                md.append("### %s / %s" % (("横" if side == "landscape" else "竖"), r.get("role")))
                md.append("")
                md.append("![%s](%s)" % (r.get("compare"), r.get("compare"))
                          )
                md.append("")
                if r.get("ref_note"):
                    md.append("- 取材：%s" % r.get("ref_note"))
                md.append("- 偏差：%s" % "；".join(r.get("deviations") or []))
                md.append("- 修正建议：%s" % "；".join(r.get("advice") or []))
                md.append("")

    else:
        md.append("（无可对照参考帧：%s）" % (refs.get("_note") or "风格无 examples/manifest.json"))
        if refs.get("_pending"):
            md.append("")
            md.append("**无参考待建立**：%s。首轮试片可以没有参考帧，但该状态下不得把试片结论记为风格验收通过；"
                      "进 final 前必须补 examples/manifest.json 与真实参考帧（横竖 × opening/key/end/motion）。" %
                      (refs.get("_pending_note") or "风格包未提供参考清单"))
    md.append("")
    md.append("## 6. 复用视觉验收（坐标/安全区/黑场/冻结）")
    md.append("")
    for side in ("landscape", "portrait"):
        q = qc.get(side) or {}
        tag = "横" if side == "landscape" else "竖"
        if q.get("failed"):
            md.append("- %s：调用失败 —— %s" % (tag, str(q.get("error"))[:300]))
            continue
        ss = q.get("summary") or {}
        md.append("- %s：errors=%s warnings=%s pass=%s（报告 %s，退出码 %s）" % (
            tag, ss.get("errors"), ss.get("warnings"), ss.get("pass"),
            q.get("report_rel"), q.get("returncode")))
        for it in q.get("errors") or []:
            md.append("  - error：%s @ 第 %s 帧 —— %s" % (it.get("check"), it.get("frame"), it.get("detail")))
    md.append("")
    md.append("## 7. 需人工感知清单（全部打勾前不得宣告达标）")
    md.append("")
    manual = []
    for side in ("landscape", "portrait"):
        for m in (sides.get(side) or {}).get("manual") or []:
            if m["item"] not in [x["item"] for x in manual]:
                manual.append(m)
    for m in manual:
        md.append("- [ ] [%s] %s" % (m["dim"], m["item"]))
    if refs.get("_pending"):
        md.append("- [ ] [参考] 建立 examples/manifest.json 参考帧清单（横竖 × opening/key/end/motion），并对照参考逐项确认观感")
    if not manual:
        md.append("- （无）")
    md.append("")
    md.append("## 8. 限制与口径说明")
    md.append("")
    md.append("- 实测全部来自解码后的像素/流数据；声明值只出现在声明列，配置不当成实测。")
    md.append("- 字幕字号取自组件常量（37/32），不受 style.typography 驱动；字幕项按执行证据加人工处理。")
    md.append("- 错峰间隔与 easing 曲线无法从像素分辨，只保留执行证据。")
    md.append("- 长片音量只抽前 60 s（报告内已注明）；短片为全片。")
    md.append("- 参考对照是主色、内容占比、画幅比的像素级近似，不等于观感一致。")
    if drift:
        if stage == "final":
            md.append("- 依赖/收据校验未通过（%d 项）：final 已拒绝（退出码 3），本报告不作为成片验收结论。" % len(drift))
        else:
            md.append("- 依赖/收据校验未通过（%d 项）：试片口径只提示，不推翻本次像素实测；进 final 前必须重新生成 plan 并消除（final 会直接拒绝）。" % len(drift))
    md.append("")
    return "\n".join(md) + "\n", err


def run_qc(video, timeline, boxes, out_json, outdir):
    rel = os.path.relpath(str(out_json), str(outdir))
    cmd = [sys.executable, "-B", str(QC), str(video), "--timeline", str(timeline),
           "--boxes", str(boxes), "--report", str(out_json)]
    try:
        rc, out, err = run(cmd, timeout=170)
    except subprocess.TimeoutExpired:
        return {"failed": True, "error": "视觉验收超时（170 s）", "report_rel": rel, "returncode": None}
    res = {"returncode": rc, "report_rel": rel, "failed": False}
    if not Path(out_json).is_file():
        res["failed"] = True
        res["error"] = (err or out).strip()[-400:] or "无报告产出"
        return res
    try:
        rep = read_json(out_json)
    except (OSError, ValueError) as e:
        res["failed"] = True
        res["error"] = "报告不可读：" + str(e)
        return res
    res["summary"] = rep.get("summary") or {}
    res["errors"] = [m for m in (rep.get("machine") or []) if m.get("severity") == "error"]
    if rc not in (0, 1):
        res["failed"] = True
        res["error"] = (err or out).strip()[-400:] or ("退出码 %s" % rc)
    return res


def parse_args(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="风格验收.py",
                                 description="风格参数落地验收：解码两版成片，实测色板/构图/字号/组件/动画/推近/节拍/字幕/声音")
    ap.add_argument("--plan", required=True, help="工具/风格执行.py 产出的 plan.json")
    ap.add_argument("--media-dir", required=True, help="含 双版 mp4 与 jsonl 的目录")
    ap.add_argument("--out", required=True, help="报告与证据输出目录")
    ap.add_argument("--stage", default="pilot", choices=["pilot", "final"],
                    help="pilot 试片验收 / final 成片验收（final 拒绝候选与未登记风格）")
    return ap.parse_args(argv)


def narr_of(plan):
    t = plan.get("timeline")
    if not t:
        return "unknown", None
    tp = Path(t)
    if not tp.is_file():
        return "unknown", None
    try:
        tl = read_json(tp)
    except (OSError, ValueError):
        return "unknown", tp
    meta = tl.get("meta") or {}
    return str(meta.get("narration") or "unknown"), tp


def main(argv):
    args = parse_args(argv)
    plan_p = Path(args.plan)
    if not plan_p.is_file():
        die("plan 不存在：%s" % plan_p)
    try:
        plan = read_json(plan_p)
    except (OSError, ValueError) as e:
        die("plan 不可读：%s" % e)
    if not str(plan.get("schema") or "").startswith("style-plan"):
        die("不认识的 plan schema：%s" % plan.get("schema"))
    plan["__path"] = str(plan_p.resolve())
    plan["__sha"] = sha256_file(plan_p)
    media = Path(args.media_dir)
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    narr, timeline = narr_of(plan)
    drift, drift_err = verify_plan(plan)
    g = gate(plan, args.stage, drift, drift_err)
    sty = plan.get("style") or {}
    if not g["ok"]:
        payload = {"schema": "style-qa/1", "generated": now(), "stage": args.stage,
                   "ok": False, "code": "gate_rejected",
                   "plan": {"path": plan["__path"], "sha256": plan["__sha"],
                            "slug": sty.get("slug"), "mode": sty.get("mode"),
                            "version": sty.get("version"),
                            "production_allowed": sty.get("production_allowed")},
                   "gate": g,
                   "verify": {"reused": "工具/风格执行.py:verify_render_inputs",
                              "problems": drift, "reuse_error": drift_err}}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 3
    deps = dep_rows(plan)
    sides, qc = {}, {}
    for side in ("landscape", "portrait"):
        sides[side] = analyze_side(plan, media, side, narr, outdir)
    refs = {}
    ref_note = None
    for side in ("landscape", "portrait"):
        rows, note = compare_refs(plan, side, Path(sides[side].get("video") or ""), int(plan["fps"]),
                                  outdir, sides[side].get("page_rgb") or [0, 0, 0])
        refs[side] = rows
        ref_note = ref_note or note
    refs["_note"] = ref_note
    refs["_errors"] = []
    for side in ("landscape", "portrait"):
        for r in refs[side]:
            if not r.get("ref_exists"):
                refs["_errors"].append("%s 参考帧缺失（%s/%s）：%s" % (
                    "横" if side == "landscape" else "竖", r.get("side"), r.get("role"), r.get("file")))
    declared_refs, _rn = style_refs(plan)
    refs["_declared"] = len(declared_refs)
    refs["_pending"] = len(declared_refs) == 0
    if refs["_pending"]:
        refs["_pending_note"] = "无参考待建立：本风格还没有 examples/manifest.json 参考帧清单（%s）" % (
            ref_note or "style.dir 缺失")
        if args.stage == "final":
            refs["_errors"].append(refs["_pending_note"] + "；成片验收必须有可供对照的参考帧")
    for side in ("landscape", "portrait"):
        res = sides[side]
        if res.get("error"):
            qc[side] = {"failed": True, "error": res["error"], "report_rel": None, "returncode": None}
            continue
        v = Path(res["video"])
        b = Path(res["boxes"])
        if timeline is None:
            qc[side] = {"failed": True, "error": "缺时间轴：plan.timeline 不可读，视觉验收无法复用",
                       "report_rel": None, "returncode": None}
            continue
        (outdir / "qc").mkdir(parents=True, exist_ok=True)
        qc[side] = run_qc(v, timeline, b, outdir / "qc" / (side + ".json"), outdir)
    md, err = render_report(plan, args.stage, sides, deps, g, refs, qc, outdir)
    rp_md = outdir / REPORT_MD[args.stage]
    rp_js = outdir / REPORT_JS[args.stage]
    with open(rp_md, "w", encoding="utf-8") as f:
        f.write(md)
    sres = {}
    for side in ("landscape", "portrait"):
        res = sides[side]
        sres[side] = {"video": res.get("video"), "boxes": res.get("boxes"),
                      "logical": res.get("logical"), "probe": res.get("probe"),
                      "summary": res.get("summary"), "checks": res.get("checks") or [],
                      "manual": res.get("manual") or [], "frames": res.get("frames") or [],
                      "page_rgb": res.get("page_rgb"),
                      "dim_data": {k: {kk: vv for kk, vv in ((res.get("dims") or {}).get(k) or {}).items()
                                     if kk in ("sampled", "shares")} for k in ("palette",)},
                      "error": res.get("error")}
    payload = {"schema": "style-qa/1", "generated": now(), "stage": args.stage,
               "ok": not err["errors"],
               "plan": {"path": plan["__path"], "sha256": plan["__sha"],
                        "slug": sty.get("slug"), "mode": sty.get("mode"),
                        "version": sty.get("version"),
                        "production_allowed": sty.get("production_allowed"),
                        "params_present": bool(sty.get("params"))},
               "gate": g, "narration": narr,
               "timeline": str(timeline) if timeline else None,
               "deps": deps,
               "sides": sres,
               "refs": {side: refs.get(side) for side in ("landscape", "portrait")},
               "refs_note": ref_note,
               "refs_declared": refs.get("_declared"),
               "refs_pending": refs.get("_pending"),
               "verify": {"reused": "工具/风格执行.py:verify_render_inputs",
                          "problems": drift, "reuse_error": drift_err},
               "qc": qc,
               "verdict": {"pass": not err["errors"], "errors": err["errors"],
                           "warns": err["warns"], "evidence_only": err["evidence_only"],
                           "manual_count": err["manual"]}}
    dump(rp_js, payload)
    for sub in ("_win", "_grid"):
        p = outdir / sub
        if p.is_dir():
            for f in p.iterdir():
                try:
                    f.unlink()
                except OSError:
                    pass
            try:
                p.rmdir()
            except OSError:
                pass
    for pat in ("cam_*.png", "gr_*.png", "ref_act_*.png", "ref_src_*.png"):
        for f in outdir.glob(pat):
            try:
                f.unlink()
            except OSError:
                pass
    brief = {"ok": not err["errors"], "stage": args.stage,
             "report_md": str(rp_md), "report_json": str(rp_js),
             "errors": err["errors"], "warns": err["warns"],
             "manual_count": err["manual"], "evidence_only": err["evidence_only"]}
    print(json.dumps(brief, ensure_ascii=False, indent=2))
    return 0 if not err["errors"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - 工具自身失败统一退出码 2
        import traceback
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(exc).__name__, exc),
                          "trace": traceback.format_exc()[-1500:]}, ensure_ascii=False, indent=2))
        sys.exit(2)
