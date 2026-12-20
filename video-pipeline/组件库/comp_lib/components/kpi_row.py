"""指标三连卡：横向三列 / 竖向三行的大数字卡片，可标注一项为重点。

data = {
  "metrics": [{"label": "出片耗时", "value": "3 天", "unit": ""}, ...],  # 2–3 项
  "highlight": 1,   # 可选，0 基，重点卡描边 accent
  "note": "示例数据"  # 可选脚注
}
参数（ctx.params，来自 style.json）：layout.cardRadius / cardPadding / cardGap、
typography.titleSize / bodySize、animation.staggerDelay（错峰），缺省值保持兼容。
"""
from ..easing import grow, mix, seg
from ..style import ease
from .base import Component


class KpiRow(Component):
    NAME = "kpi_row"
    VERSION = "1.0.0"

    def draw(self, ctx, data, progress):
        self._require(data, ["metrics"])
        theme, geo = ctx.theme, ctx.geo
        p = ctx.params or {}
        radius = float(p.get("cardRadius") or 18.0)
        pad = float(p.get("cardPadding") or 24.0)
        gap = float(p.get("cardGap") or 20.0)
        tsize = float(p.get("titleSize") or 48.0)
        bsize = float(p.get("bodySize") or 30.0)
        stag = max(0.0, min(0.5, float(p.get("staggerProgress") or 0.10)))
        easing = str(p.get("easing") or "easeOutCubic")
        metrics = [m for m in (data.get("metrics") or []) if isinstance(m, dict)][:3]
        if not metrics:
            raise ValueError("kpi_row: metrics 不能为空")
        L, T, R, B = geo.safe
        h = geo.aspect == "h"
        n = len(metrics)
        note = str(data.get("note") or "")
        hl = data.get("highlight")
        bottom = B - (bsize * 2.0 if note else 0.0)
        if h:
            cw = ((R - L) - gap * (n - 1)) / n
            chh = min((bottom - T) * 0.62, 420.0)
            top = T + (bottom - T - chh) / 2.0
            boxes = [(L + i * (cw + gap), top, L + i * (cw + gap) + cw, top + chh) for i in range(n)]
        else:
            chh = ((bottom - T) - gap * (n - 1)) / n
            boxes = [(L, T + i * (chh + gap), R, T + i * (chh + gap) + chh) for i in range(n)]
        win = 0.28
        for i, m in enumerate(metrics):
            pi = ease(easing, seg(progress, 0.05 + stag * i, 0.05 + stag * i + win))
            if pi <= 0:
                continue
            box = grow(boxes[i], mix(0.82, 1.0, pi))
            on = isinstance(hl, int) and hl == i
            ctx.rect(box, fill=ctx.alpha(theme.c("surface"), pi),
                     outline=ctx.alpha(theme.c("accent") if on else theme.c("border"), pi),
                     width=2 if on else 1, radius=radius)
            label = str(m.get("label") or "")
            val = str(m.get("value") or "")
            unit = str(m.get("unit") or "")
            lab_size = max(12.0, bsize)
            ctx.text((box[0] + pad, box[1] + pad), label, lab_size,
                     color=ctx.alpha(theme.c("muted"), pi), anchor="la")
            vtxt = val + unit
            vsize = max(20.0, tsize * 1.25)
            wmax = box[2] - box[0] - pad * 2
            ctx.text_fit((box[0] + pad, box[1] + pad + lab_size * 1.9), vtxt, vsize, wmax,
                         color=ctx.alpha(theme.c("accent") if on else theme.c("text"), pi), anchor="la")
            ctx.line([(box[0] + pad, box[3] - pad - bsize * 0.55),
                      (box[2] - pad, box[3] - pad - bsize * 0.55)],
                     ctx.alpha(theme.c("border"), 0.8 * pi), width=1)
        if note:
            np_ = ease(easing, seg(progress, 0.35, 0.55))
            if np_ > 0:
                ctx.text(((L + R) / 2.0, bottom + bsize * 0.9), note, max(12.0, bsize * 0.8),
                         color=ctx.alpha(theme.c("muted"), 0.9 * np_), anchor="mm")
