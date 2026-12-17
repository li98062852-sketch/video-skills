"""对比卡片：横版左右 / 竖版上下两张要点卡 + 中间 VS 徽标，可选高亮胜出侧。

data = {
  "left":  {"label": "旧方式", "points": ["慢", "成本高"]},
  "right": {"label": "新方式", "points": ["快", "零成本"]},
  "highlight": "right",   # 可选："left" / "right"，高亮侧 0.85 后点亮 accent 描边
}
动画：0.05–0.25 左卡 → 0.18–0.38 右卡 → 0.40–0.52 VS 徽标弹出 →
0.50–0.80 两卡要点交错浮现 → 0.85–0.95 胜出侧 accent 描边。
"""
from ..easing import grow, mix, seg
from .base import Component

class CompareCard(Component):
    NAME = "compare_card"
    VERSION = "1.0.0"

    def draw(self, ctx, data, progress):
        self._require(data, ["left", "right"])
        theme, geo = ctx.theme, ctx.geo
        h = geo.aspect == "h"
        L, T, R, B = geo.safe
        acc, border = theme.c("accent"), theme.c("border")
        text_c, muted = theme.c("text"), theme.c("muted")
        surface, page = theme.c("surface"), theme.c("page")
        hl = data.get("highlight")
        if hl not in (None, "left", "right"):
            raise ValueError("compare_card: highlight 只能是 left / right")
        sides = [data["left"], data["right"]]
        gap = 56 if h else 48
        if h:
            cw = ((R - L) - gap) / 2
            ch = (B - T) * 0.86
            top = T + (B - T - ch) / 2
            boxes = [(L, top, L + cw, top + ch), (L + cw + gap, top, R, top + ch)]
        else:
            ch = ((B - T) - gap) / 2
            boxes = [(L, T, R, T + ch), (L, T + ch + gap, R, B)]
        max_pts = max(len(s.get("points", [])) for s in sides) or 1

        for i, side in enumerate(sides):
            pi = seg(progress, 0.05 + 0.13 * i, 0.25 + 0.13 * i)
            if pi <= 0:
                continue
            box = grow(boxes[i], mix(0.7, 1.0, pi))
            ctx.rect(box, fill=ctx.alpha(surface, pi), outline=ctx.alpha(border, pi),
                     width=1, radius=18)
            pad = 30
            ctx.text(((box[0] + box[2]) / 2, mix(box[1] + 74, box[1] + 58, pi)),
                     side.get("label", ""), 40 if h else 36,
                     color=ctx.alpha(text_c, pi), anchor="mm", bold=True)
            ctx.line([(box[0] + pad, box[1] + 96), (box[2] - pad, box[1] + 96)],
                     ctx.alpha(muted, 0.6 * pi), width=1)
            pts = side.get("points", [])
            row_h = (box[3] - box[1] - 130) / max(max_pts, 1)
            for j, pt in enumerate(pts):
                pj = seg(progress, 0.50 + 0.10 * i + 0.16 * (j / max_pts),
                         0.50 + 0.10 * i + 0.16 * (j / max_pts) + 0.14)
                if pj <= 0:
                    continue
                py = mix(box[1] + 130 + row_h * (j + 0.5) + 14,
                         box[1] + 130 + row_h * (j + 0.5), pj)
                ctx.dot((box[0] + pad + 8, py), 6 * pj, fill=ctx.alpha(acc, pj))
                ctx.text_fit((box[0] + pad + 30, py), str(pt), 32 if h else 28,
                             box[2] - box[0] - pad * 2 - 30,
                             color=ctx.alpha(text_c, pj), anchor="lm")

        vp = seg(progress, 0.40, 0.52)
        if vp > 0:
            if h:
                vcx, vcy = (boxes[0][2] + boxes[1][0]) / 2, (T + B) / 2
            else:
                vcx, vcy = (L + R) / 2, (boxes[0][3] + boxes[1][1]) / 2
            ctx.dot((vcx, vcy), 36 * vp, fill=ctx.alpha(surface, vp),
                    outline=ctx.alpha(border, vp), width=2)
            ctx.text((vcx, vcy + 1), "VS", 28, color=ctx.alpha(acc, vp),
                     anchor="mm", bold=True, mono=True)

        hp = seg(progress, 0.85, 0.95)
        if hl and hp > 0:
            box = boxes[0 if hl == "left" else 1]
            ctx.rect((box[0] - 8, box[1] - 8, box[2] + 8, box[3] + 8),
                     outline=ctx.alpha(acc, hp), width=3, radius=20)