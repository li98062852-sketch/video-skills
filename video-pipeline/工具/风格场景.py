"""风格场景：把 style.json 参数真正落到画面（供 工具/增量渲染.py 调用）。

环境变量 VP_STYLE_PLAN 指向 工具/风格执行.py plan 产出的 plan.json；本模块只读 JSON 与受信任组件库，
不执行任何外部 style 包代码。参数驱动：layout 圆角/内边距/间距、typography 字号、
animation 入退场/错峰/缓动、camera 按镜头推近、rhythm 由 plan 校验。
"""
import json
import os
import sys
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LIB = ROOT / "组件库"
if str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))

from comp_lib.canvas import Geo
from comp_lib.theme import Theme
from comp_lib.drawing import Ctx
from comp_lib.style import ease
from comp_lib.registry_ext import ensure_registered
from comp_lib.components import get_component

_ST = {"ready": False}


def _read_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def _load():
    if _ST["ready"]:
        return _ST
    plan_path = os.environ.get("VP_STYLE_PLAN") or ""
    if not plan_path or not os.path.isfile(plan_path):
        raise RuntimeError("风格场景需要 VP_STYLE_PLAN 指向 plan.json（由 工具/风格执行.py plan 生成）")
    plan = _read_json(plan_path)
    tl = _read_json(plan["timeline"])
    by_sid = {s["id"]: s for s in plan.get("shots") or []}
    tl_by = {s["id"]: s for s in tl.get("shots") or []}
    sents = [str(s.get("text") or "").strip() for s in tl.get("sentences") or []]
    sent_ids = [str(s.get("id")) for s in tl.get("sentences") or []]
    wins = []
    for s in tl.get("sentences") or []:
        wins.append((float(s.get("start") or 0.0), float(s.get("end") or 0.0)))
    names = sorted({s["component"] for s in by_sid.values() if s.get("component")})
    try:
        reg = ensure_registered(names)
    except Exception as exc:
        raise RuntimeError("受信任组件登记失败：%s" % exc)
    style = plan.get("style") or {}
    theme = Theme(style.get("slug") or "default", style.get("tokens") or None)
    _ST.update({"ready": True, "plan": plan, "plan_path": plan_path, "tl": tl,
                "by_sid": by_sid, "tl_by": tl_by, "sents": sents, "sent_ids": sent_ids,
                "wins": wins, "theme": theme, "reg": reg})
    return _ST


def _params(rec):
    p = dict((rec or {}).get("params") or {})
    return p


def _sub_box(ctx, geo, text):
    size = 37 if geo.aspect == "h" else 32
    pad_x, pad_y = 24, 14
    line_h = size * 1.42
    L, T, R, B = geo.safe
    max_w = (R - L) * 0.78 - pad_x * 2
    lines = ctx.wrap(text, size, max_w) if text else [""]
    w = max(ctx.text_width(ln, size) for ln in lines) if lines else 0.0
    cx = (L + R) / 2
    return (cx - w / 2 - pad_x, B - len(lines) * line_h - pad_y * 2,
            cx + w / 2 + pad_x, B)


def _union(bounds, pad=6):
    if not bounds:
        return None
    xs0, ys0, xs1, ys1 = [], [], [], []
    for kind, bb in bounds:
        xs0.append(bb[0]); ys0.append(bb[1]); xs1.append(bb[2]); ys1.append(bb[3])
    return (min(xs0) - pad, min(ys0) - pad, max(xs1) + pad, max(ys1) + pad)


def _camera(rec, g, local, n):
    cam = (rec or {}).get("camera") or {}
    win = cam.get("window") or None
    if not cam.get("enabled") or not win:
        return None
    a, b = int(win.get("startFrame") or 0), int(win.get("endFrame") or 0)
    if not (a <= g <= b):
        return None
    t = 0.0 if b <= a else _clamp((g - a) / float(b - a))
    z0 = float(cam.get("zoomScale") or 1.0)
    z = 1.0 + max(0.0, z0 - 1.0) * ease(cam.get("easing") or "easeInOutCubic", t)
    return z


def _sentence_index(st, g, fps):
    t = g / float(fps)
    idx = 0
    for i, (a, b) in enumerate(st["wins"]):
        if a <= t < b:
            return i
        if t >= b:
            idx = i
    return idx


def render(side, local, g, w, h, fps, sentences, shot):
    st = _load()
    sid = (shot or {}).get("id")
    rec = st["by_sid"].get(sid)
    if rec is None:
        raise RuntimeError("plan 中没有镜头 %r" % sid)
    aspect = "h" if str(side) in ("h", "landscape", "L") else "v"
    scale = float(w) / (1920.0 if aspect == "h" else 1080.0)
    res = "4k" if scale > 1.5 else "1080p"
    geo = Geo(aspect, res)
    if int(geo.width) != int(w) or int(geo.height) != int(h):
        raise RuntimeError("画幅不符：plan/场景 %dx%d vs 画幅 %dx%d" % (geo.width, geo.height, w, h))

    theme = st["theme"]
    p = _params(rec)
    n = max(1, int(rec["frames"][1]) - int(rec["frames"][0]))
    idx = _sentence_index(st, g, fps)
    sents = st["sents"] or [""]
    text = sents[idx] if idx < len(sents) else ""
    easing = str(p.get("easing") or "easeOutCubic")
    dur_in = max(1, int(round(float(p.get("enterDuration") or 0.3) * fps)))
    dur_out = max(1, int(round(float(p.get("exitDuration") or 0.2) * fps)))
    stag = max(0, int(round(float(p.get("staggerDelay") or 0.0) * fps)))

    img = Image.new("RGBA", (int(w), int(h)), theme.c("page"))
    ctx = Ctx(img, geo, theme, p)
    L, T, R, B = geo.safe
    sub_box = _sub_box(ctx, geo, text)
    sub_top = sub_box[1] - 30.0
    gap = max(6.0, float(p.get("cardGap") or 24.0))
    pad = max(10.0, float(p.get("cardPadding") or 32.0))
    radius = max(0.0, float(p.get("cardRadius") or 24.0))
    x0, x1 = L + gap, R - gap
    y0 = T + gap
    y1 = min(sub_top - gap, B)
    if y1 - y0 < 240:
        gap = 6.0
        x0, x1, y0, y1 = L + gap, R - gap, T + gap, min(sub_top - gap, B)
    zcap = 1.0
    if ((rec.get("camera") or {}).get("enabled")):
        zcap = max(1.0, float((rec.get("camera") or {}).get("zoomScale") or 1.0))
    if zcap > 1.0:
        cym = (T + B) / 2.0
        y1 = min(y1, cym + (sub_top - 38.0 - cym) / zcap)

    out_t = ease(easing, _clamp((n - 1 - local) / float(dur_out)))
    a_title = ease(easing, _clamp(local / float(dur_in))) * out_t
    a_body = ease(easing, _clamp((local - stag) / float(dur_in))) * out_t
    a_comp = ease(easing, _clamp((local - 2 * stag) / float(dur_in))) * out_t

    ctx.rect((x0, y0, x1, y1), fill=theme.c("surface"), outline=theme.c("border"),
             width=1, radius=radius)
    boxes = [{"role": "decoration", "id": str(sid) + "-card",
              "rect": [int(v) for v in (x0 * geo.scale, y0 * geo.scale, x1 * geo.scale, y1 * geo.scale)]}]

    title = str((st["tl_by"].get(sid) or {}).get("function") or rec.get("function") or "")
    tsize = max(12.0, float(p.get("titleSize") or 64.0))
    bsize = max(10.0, float(p.get("bodySize") or 40.0))
    ty = y0 + pad
    tb = ctx.text((x0 + pad, ty), title, tsize, color=ctx.alpha(theme.c("text"), a_title), anchor="la")
    boxes.append({"role": "text", "id": str(sid) + "-title",
                  "rect": [int(v) for v in (tb[0] * geo.scale, tb[1] * geo.scale, tb[2] * geo.scale, tb[3] * geo.scale)]})
    ty2 = max(tb[3], ty) + 12.0
    body = str((st["tl_by"].get(sid) or {}).get("description") or "") or str(rec.get("function") or "")
    wid = x1 - x0 - pad * 2
    lines = ctx.wrap(body, bsize, wid) if body else []
    room = max(0, int((y1 - pad * 2 - ty2) / (bsize * 1.35)))
    lines = lines[:max(1, min(room, 3))] if lines else []
    by = ty2 + bsize * 0.62
    b0 = None
    for ln in lines:
        bb = ctx.text((x0 + pad, by), ln, bsize, color=ctx.alpha(theme.c("muted"), a_body), anchor="la")
        b0 = bb if b0 is None else (min(b0[0], bb[0]), min(b0[1], bb[1]), max(b0[2], bb[2]), max(b0[3], bb[3]))
        by += bsize * 1.35
    if b0:
        boxes.append({"role": "text", "id": str(sid) + "-body",
                      "rect": [int(v) for v in (b0[0] * geo.scale, b0[1] * geo.scale, b0[2] * geo.scale, b0[3] * geo.scale)]})

    comp_y = max(ty2, by) + pad * 0.6
    region = (x0 + pad, comp_y, x1 - pad, y1 - pad)
    if region[3] - region[1] >= 80 and a_comp > 0.02:
        layer = Image.new("RGBA", (int(w), int(h)), (0, 0, 0, 0))
        cctx = Ctx(layer, geo, theme, p)
        comp = get_component(str(rec["component"]))
        comp.draw(cctx, rec.get("data") or {}, _clamp(local / float(n)))
        bb = _union(cctx.bounds, pad=8)
        if bb:
            crop = layer.crop((max(0, int(bb[0])), max(0, int(bb[1])),
                               min(int(w), int(bb[2])), min(int(h), int(bb[3]))))
            rw = int((region[2] - region[0]) * geo.scale)
            rh = int((region[3] - region[1]) * geo.scale)
            if crop.width > 0 and crop.height > 0 and rw > 8 and rh > 8:
                fit = min(rw / float(crop.width), rh / float(crop.height), 1.8)
                fit *= 0.94 + 0.06 * a_comp
                nw, nh = max(1, int(crop.width * fit)), max(1, int(crop.height * fit))
                rs = crop.resize((nw, nh), Image.LANCZOS)
                r, gch, b, al = rs.split()
                rs.putalpha(al.point(lambda v: int(v * a_comp)))
                px = int((region[0] + (region[2] - region[0]) / 2.0) * geo.scale) - nw // 2
                py = int((region[1] + (region[3] - region[1]) / 2.0) * geo.scale) - nh // 2
                img.alpha_composite(rs, (px, py))
                boxes.append({"role": "decoration", "id": str(sid) + "-comp",
                              "rect": [px, py, px + nw, py + nh]})
    elif a_comp > 0.02:
        boxes.append({"role": "decoration", "id": str(sid) + "-comp",
                      "rect": [int(region[0] * geo.scale), int(region[1] * geo.scale),
                               int(region[2] * geo.scale), int(region[3] * geo.scale)]})

    frac = _clamp(local / float(max(1, n - 1)))
    if frac > 0:
        ly = y1 - pad * 0.45
        ctx.line([(x0 + pad, ly), (x0 + pad + (x1 - x0 - pad * 2) * frac, ly)],
                 ctx.alpha(theme.c("accent"), a_title), width=2.0)

    cam = _camera(rec, g, local, n)
    if cam and cam > 1.001:
        # 推近：以内容卡为中心裁切「卡+留白」区，再放回同一区域；文字因此始终留在安全区内
        m = max(60.0, pad * 2.5)
        rx0 = max(0, int((x0 - m) * geo.scale))
        ry0 = max(0, int((y0 - m) * geo.scale))
        rx1 = min(int(w), int((x1 + m) * geo.scale))
        ry1 = min(int(h), int((y1 + m) * geo.scale))
        rw, rh = rx1 - rx0, ry1 - ry0
        if rw > 16 and rh > 16:
            cw, ch2 = rw / cam, rh / cam
            ccx = min(max(0.0, (rx0 + rx1) / 2.0 - cw / 2.0), w - cw)
            ccy = min(max(0.0, (ry0 + ry1) / 2.0 - ch2 / 2.0), h - ch2)
            crop = (int(ccx), int(ccy), int(ccx + cw), int(ccy + ch2))
            if crop[2] > crop[0] and crop[3] > crop[1]:
                base = img.crop(crop).resize((rw, rh), Image.LANCZOS)
                kx, ky = rw / float(crop[2] - crop[0]), rh / float(crop[3] - crop[1])
                img.paste(base, (crop[0], crop[1]))
                for b in boxes:
                    x_a, y_a, x_b, y_b = b["rect"]
                    b["rect"] = [int(crop[0] + (x_a - crop[0]) * kx), int(crop[1] + (y_a - crop[1]) * ky),
                                 int(crop[0] + (x_b - crop[0]) * kx), int(crop[1] + (y_b - crop[1]) * ky)]
    sl = Image.new("RGBA", (int(w), int(h)), (0, 0, 0, 0))
    sctx = Ctx(sl, geo, theme, p)
    get_component("subtitle").draw(sctx, {"sentences": sents, "index": idx}, 1.0)
    img.alpha_composite(sl)
    boxes.append({"role": "subtitle",
                  "id": st["sent_ids"][idx] if idx < len(st["sent_ids"]) else "s%d" % idx,
                  "rect": [int(v) for v in (sub_box[0] * geo.scale, sub_box[1] * geo.scale,
                                            sub_box[2] * geo.scale, sub_box[3] * geo.scale)]})

    return img.convert("RGB"), boxes


def deps():
    st = _load()
    out = [st["plan_path"], st["plan"]["timeline"]]
    for d in st["plan"].get("cache_deps") or []:
        if d.get("exists") and d.get("file"):
            out.append(d["file"])
    for rec in st["by_sid"].values():
        mod = (st["reg"].get(rec.get("component")) or {}).get("path")
        if mod:
            out.append(mod)
    return sorted({str(p) for p in out if p})