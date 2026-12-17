"""局部推拉：场景图上框选局部（accent 取景框）并推进放大到目标倍率。

data = {
  "elements": [{"label": "按钮", "x": 0.62, "y": 0.4}, ...],  # x/y 为场景比例 0..1
  "focus": {"x": 0.62, "y": 0.4},   # 取景中心（场景比例）
  "zoom": 2.2,                      # 目标倍率 ≥1，缺省 2.0
}
动画：0.05–0.25 场景元素交错入场 → 0.20–0.32 焦点标记 → 0.25–0.40 取景框弹出
→ 0.40–0.65 由 1× 推近到目标倍率 → 保持。
取景框内按 focus 中心缩放重绘元素（出框元素不绘制）；横竖独立场景与取景框布局。
"""
from ..easing import mix, seg
from .base import Component

class ZoomPan(Component):
    NAME = "zoom_pan"
    VERSION = "1.0.0"

    def draw(self, ctx, data, progress):
        self._require(data, ["elements", "focus"])
        theme, geo = ctx.theme, ctx.geo
        h = geo.aspect == "h"
        L, T, R, B = geo.safe
        acc, border = theme.c("accent"), theme.c("border")
        text_c, muted = theme.c("text"), theme.c("muted")
        surface = theme.c("surface")
        els = data["elements"]
        if not els:
            raise ValueError("zoom_pan: elements 不能为空")
        zoom = float(data.get("zoom", 2.0))
        if zoom < 1.0:
            raise ValueError("zoom_pan: zoom 必须 ≥ 1")
        focus = data["focus"]

        hdr = 96 if h else 76
        scene = (L, T + hdr, R, B)
        def S(p):
            return (mix(scene[0] + 50, scene[2] - 50, p["x"]),
                    mix(scene[1] + 50, scene[3] - 70, p["y"]))

        fp = seg(progress, 0.05, 0.25)
        if fp > 0:
            ctx.rect(scene, outline=ctx.alpha(border, fp), width=2, radius=18)
            for i, el in enumerate(els):
                ei = seg(progress, 0.08 + 0.14 * (i / len(els)),
                         0.08 + 0.14 * (i / len(els)) + 0.14)
                if ei <= 0:
                    continue
                ex, ey = S(el)
                ctx.dot((ex, ey), 13 * ei, fill=ctx.alpha(theme.c("field"), ei),
                        outline=ctx.alpha(border, ei), width=1)
                ctx.text((ex, ey + 24 * ei), el.get("label", ""), 26 if h else 22,
                         color=ctx.alpha(muted, ei), anchor="ma")

        fc = S(focus)
        fmark = seg(progress, 0.20, 0.32)
        if fmark > 0:
            ctx.dot(fc, 8 * fmark, fill=ctx.alpha(acc, fmark))
            ctx.ring(fc, 18 * fmark, acc, width=2, a=0.8 * fmark)

        sw, sh = scene[2] - scene[0], scene[3] - scene[1]
        m = min(sw, sh) * 0.5
        if h:
            mc = (scene[2] - m / 2 - 36, scene[3] - m / 2 - 36)
        else:
            mc = ((scene[0] + scene[2]) / 2, scene[3] - m / 2 - 36)
        mp = seg(progress, 0.25, 0.40)
        if mp <= 0:
            return
        box = (mc[0] - m / 2 * mp, mc[1] - m / 2 * mp, mc[0] + m / 2 * mp, mc[1] + m / 2 * mp)
        ze = 1.0 + (zoom - 1.0) * seg(progress, 0.40, 0.65)
        ctx.rect(box, fill=ctx.alpha(surface, 0.92 * mp),
                 outline=ctx.alpha(acc, mp), width=3, radius=16)
        for el in els:
            ex, ey = S(el)
            tx, ty = mc[0] + (ex - fc[0]) * ze, mc[1] + (ey - fc[1]) * ze
            r = 13 * ze ** 0.5
            label = el.get("label", "")
            lw = ctx.text_width(label, 22) * ze ** 0.5
            ly = ty + r + 8
            inside = (box[0] + 6 + r <= tx <= box[2] - 6 - r
                      and box[1] + 6 + r <= ty <= box[3] - 6
                      and box[0] + 6 <= tx - lw / 2 and tx + lw / 2 <= box[2] - 6
                      and ly + 22 * ze ** 0.5 <= box[3] - 6)
            if not inside:
                continue
            ctx.dot((tx, ty), r, fill=ctx.alpha(theme.c("field"), mp),
                    outline=ctx.alpha(border, mp), width=1)
            ctx.text((tx, ly), label, 22 * ze ** 0.5,
                     color=ctx.alpha(text_c, mp), anchor="ma")
        if ze > 1.01:
            ctx.text((box[0] + 16, box[1] + 14), f"×{zoom:.1f}", 24,
                     color=ctx.alpha(muted, mp), anchor="la", mono=True)