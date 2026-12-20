"""阶段里程碑 stage_rail（数据声明注册的新组件，v1.0.0）。

与旧八组件差别：卡片圆角/内边距/间距、标题字号、要点字号与错峰节奏全部从
ctx.params（style.json 的 layout/typography/animation 经风格场景换算后注入）读取，
缺省时用本组件内常量；相位仍铺满 0.05–0.95。

data = {"title": 可选, "steps": [{"label": "..."}...], "current": 可选 0 基, "note": 可选}
params 键（1080P 逻辑 px / 秒）：cardRadius / cardPadding / cardGap / titleSize /
  bodySize / staggerProgress / easing
相位：0.05–0.30 标题与轨道入场 → 0.15 起按 staggerProgress 逐个点亮（每档 0.10 窗口）
      → 0.85–0.95 当前阶段 accent 描边
"""
from ..style import ease
from .base import Component


def _clamp01(v):
    return 0.0 if v < 0 else (1.0 if v > 1 else float(v))


class StageRail(Component):
    NAME = "stage_rail"
    VERSION = "1.0.0"

    def draw(self, ctx, data, progress):
        self._require(data, ["steps"])
        steps = data["steps"]
        if not isinstance(steps, list) or not steps:
            raise ValueError("stage_rail: steps 不能为空")
        n = len(steps)
        if n > 6:
            raise ValueError("stage_rail: steps 最多 6 个（超出无法在安全区内排布）")
        p = _clamp01(progress)
        theme, geo, par = ctx.theme, ctx.geo, ctx.params
        radius = float(par.get("cardRadius", 16))
        pad = float(par.get("cardPadding", 24))
        gap = float(par.get("cardGap", 20))
        title_size = float(par.get("titleSize", 48))
        body_size = float(par.get("bodySize", 28))
        stagger = float(par.get("staggerProgress", 0.10))
        easing = par.get("easing") or "easeOutCubic"
        L, T, R, B = geo.safe
        title = str(data.get("title") or "").strip()
        head_h = (title_size * 1.35) if title else 0.0
        avail_w, avail_h = R - L, B - T
        if title:
            a = ease(easing, _clamp01((p - 0.05) / 0.25))
            ctx.text(((L + R) / 2, T + head_h / 2), title, title_size,
                     color=ctx.alpha(theme.c("text"), a), anchor="mm", bold=True)
        top = T + head_h + (12 if title else 0)
        body_h = B - top
        cur = data.get("current")
        cur = None if not isinstance(cur, int) or isinstance(cur, bool) else max(0, min(n - 1, cur))
        track_a = ease(easing, _clamp01((p - 0.08) / 0.22))
        if geo.aspect == "h":
            card_w = (avail_w - gap * (n - 1)) / n
            card_h = min(body_h, max(body_size * 2.1 + pad * 1.4, body_size * 1.4 + pad))
            cy = top + body_h * 0.5
            ctx.line([(L, cy), (R, cy)], fill=ctx.alpha(theme.c("border"), track_a), width=2)
            for i, st in enumerate(steps):
                label = str((st or {}).get("label") or "").strip()
                x0 = L + i * (card_w + gap)
                appear = ease(easing, _clamp01((p - 0.15 - i * stagger) / 0.20))
                if appear <= 0:
                    continue
                lit = _clamp01((p - 0.20 - i * stagger) / 0.10)
                active = (cur == i) or (cur is None and i == max(0, min(n - 1, int(p * n))))
                fill = ctx.alpha(theme.c("surface") if not lit else theme.c("field"), 0.92 * appear)
                outline = ctx.alpha(theme.c("accent") if active else theme.c("border"),
                                     (0.95 if active else 0.75) * appear)
                box = (x0, cy - card_h / 2, x0 + card_w, cy + card_h / 2)
                ctx.rect(box, fill=fill, outline=outline, width=2, radius=radius)
                num = "%02d" % (i + 1)
                ctx.text((x0 + pad, box[1] + pad), num, body_size * 0.72,
                         color=ctx.alpha(theme.c("muted"), appear), anchor="la", mono=True)
                ctx.text_fit((x0 + pad, box[3] - pad), label, body_size,
                             card_w - pad * 2, color=ctx.alpha(theme.c("text"), appear),
                             anchor="ld")
                ctx.dot((x0 + card_w / 2, cy), 0.0, fill=None) if False else None
        else:
            card_h = (body_h - gap * (n - 1)) / n
            cx = (L + R) / 2
            ctx.line([(L + pad, top), (L + pad, top + body_h)],
                     fill=ctx.alpha(theme.c("border"), track_a), width=2)
            for i, st in enumerate(steps):
                label = str((st or {}).get("label") or "").strip()
                y0 = top + i * (card_h + gap)
                appear = ease(easing, _clamp01((p - 0.15 - i * stagger) / 0.20))
                if appear <= 0:
                    continue
                lit = _clamp01((p - 0.20 - i * stagger) / 0.10)
                active = (cur == i) or (cur is None and i == max(0, min(n - 1, int(p * n))))
                fill = ctx.alpha(theme.c("surface") if not lit else theme.c("field"), 0.92 * appear)
                outline = ctx.alpha(theme.c("accent") if active else theme.c("border"),
                                     (0.95 if active else 0.75) * appear)
                box = (L + pad, y0, R - pad, y0 + card_h)
                ctx.rect(box, fill=fill, outline=outline, width=2, radius=radius)
                ctx.text((box[0] + pad, y0 + pad), "%02d" % (i + 1), body_size * 0.72,
                         color=ctx.alpha(theme.c("muted"), appear), anchor="la", mono=True)
                ctx.text_fit((box[0] + pad, y0 + card_h - pad), label, body_size,
                             (R - L) - pad * 3, color=ctx.alpha(theme.c("text"), appear),
                             anchor="ld")
        note = str(data.get("note") or "").strip()
        if note:
            a = ease(easing, _clamp01((p - 0.55) / 0.25))
            ctx.text_fit((((L + R) / 2), B - body_size * 0.9), note, body_size * 0.8,
                         (R - L) * 0.9, color=ctx.alpha(theme.c("muted"), a), anchor="mm")
