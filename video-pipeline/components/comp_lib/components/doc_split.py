"""文档切分：一篇文档按进度切成若干 chunk 卡片（飞出 + 落位）。

data = {
  "title": "长文档",
  "chunks": [{"label": "块 1 · 概念", "text": "正文摘要…"}, ...],
}
动画相位：0–0.15 文档卡入场 → 0.15–0.35 切分线扫过 → 0.25–0.85 chunk 交错飞出 → 落位静止。
横版：文档在左、chunk 网格在右；竖版：文档在上、chunk 网格在下（横竖独立布局）。
"""
import math

from ..easing import grow, mix, seg
from .base import Component

class DocSplit(Component):
    NAME = "doc_split"
    VERSION = "1.0.2"

    def draw(self, ctx, data, progress):
        self._require(data, ["title", "chunks"])
        theme, geo = ctx.theme, ctx.geo
        h = geo.aspect == "h"
        L, T, R, B = geo.safe
        acc, border, muted = theme.c("accent"), theme.c("border"), theme.c("muted")
        text_c, page_c = theme.c("text"), theme.c("page")
        title_size = 64 if h else 50

        tp = seg(progress, 0.0, 0.12)
        if tp > 0:
            ctx.text((L, mix(T + 14, T, tp)), data["title"], title_size,
                     color=ctx.alpha(text_c, tp), anchor="lt", bold=True)

        body_t = T + title_size * 1.7
        body = (L, body_t, R, B)
        bw, bh = body[2] - body[0], body[3] - body[1]
        chunks = data["chunks"]
        n = len(chunks)
        if n == 0:
            raise ValueError("doc_split: chunks 不能为空")
        cols = min(n, 3) if h else min(n, 2)
        rows = math.ceil(n / cols)

        if h:
            doc_w = bw * 0.34
            doc = (body[0], body[1], body[0] + doc_w, body[3])
            grid = (body[0] + doc_w + 44, body[1], body[2], body[3])
        else:
            doc_h = bh * 0.28
            doc = (body[0], body[1], body[2], body[1] + doc_h)
            grid = (body[0], body[1] + doc_h + 28, body[2], body[3])

        dp = seg(progress, 0.02, 0.15)
        if dp > 0:
            ctx.rect(grow(doc, dp), fill=ctx.alpha(theme.c("surface"), dp),
                     outline=ctx.alpha(border, dp), width=1, radius=16)
            for i in range(4):
                ly = mix(doc[1] + 34, doc[3] - 34, (i + 0.5) / 4)
                ctx.line([(doc[0] + 30, ly), (mix(doc[2] - 30, doc[0] + 30, i % 2 * 0.35), ly)],
                         ctx.alpha(muted, 0.55 * dp), width=2)

        cp = seg(progress, 0.15, 0.35)
        if 0 < cp < 1:
            cut_y = mix(doc[1], doc[3], cp)
            ctx.line([(doc[0] - 8, cut_y), (doc[2] + 8, cut_y)], acc, width=3, dashed=True)

        gw, gh = grid[2] - grid[0], grid[3] - grid[1]
        cw = (gw - 26 * (cols - 1)) / cols
        ch = (gh - 22 * (rows - 1)) / rows
        label_size = 34 if h else 30
        body_size = 28 if h else 24
        pad = 22
        dcx, dcy = (doc[0] + doc[2]) / 2, (doc[1] + doc[3]) / 2
        for i, chunk in enumerate(chunks):
            col, row = i % cols, i // cols
            box = (grid[0] + col * (cw + 26), grid[1] + row * (ch + 22),
                   grid[0] + col * (cw + 26) + cw, grid[1] + row * (ch + 22) + ch)
            start = 0.25 + 0.36 * (i / n)
            pi = seg(progress, start, start + 0.24)
            if pi <= 0:
                continue
            scx, scy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            flying = grow(box, mix(0.35, 1.0, pi), origin=(mix(dcx, scx, pi), mix(dcy, scy, pi)))
            ctx.rect(flying, fill=ctx.alpha(theme.c("surface"), pi),
                     outline=ctx.alpha(border, pi), width=1, radius=12)
            bx0, by0 = flying[0] + pad, flying[1] + pad
            badge_w, badge_h = 52, 36
            ctx.rect((bx0, by0, bx0 + badge_w, by0 + badge_h),
                     fill=ctx.alpha(acc, pi), radius=8)
            ctx.text((bx0 + badge_w / 2, by0 + badge_h / 2 + 1), str(i + 1), 24,
                     color=ctx.alpha(page_c, pi), anchor="mm", mono=True)
            label = chunk.get("label", f"块 {i + 1}")
            ctx.text_fit((bx0 + badge_w + 16, by0), label, label_size,
                         flying[2] - bx0 - badge_w - 16 - pad,
                         color=ctx.alpha(text_c, pi), anchor="lm", bold=True)
            ctx.text_fit((bx0, by0 + badge_h + 18), chunk.get("text", ""), body_size,
                         flying[2] - bx0 - pad, color=ctx.alpha(text_c, pi), anchor="lt")