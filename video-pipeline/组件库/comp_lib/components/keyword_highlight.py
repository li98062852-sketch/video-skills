"""关键词高亮：整段文字淡入后，指定关键词按出现顺序逐个加 accent 底色胶囊。

data = {"text": "句子内容", "keywords": ["词1", "词2"]}
动画：0.05–0.30 全文淡入 → 0.35 起关键词逐个高亮（每个 0.12 窗口）→ 保持。
高亮 = accent 低透明底块 + accent 前景；未高亮时关键词与正文同色。
横竖独立折行与字号；折行后高度超区自动缩字号（下限 22）。
"""
from ..easing import seg
from .base import Component

class KeywordHighlight(Component):
    NAME = "keyword_highlight"
    VERSION = "1.0.0"

    def draw(self, ctx, data, progress):
        self._require(data, ["text", "keywords"])
        theme, geo = ctx.theme, ctx.geo
        h = geo.aspect == "h"
        L, T, R, B = geo.safe
        acc, text_c = theme.c("accent"), theme.c("text")
        kws = [str(k) for k in data["keywords"] if k]
        if not kws:
            raise ValueError("keyword_highlight: keywords 不能为空")
        text = str(data["text"])
        tp = seg(progress, 0.0, 0.10)
        if tp <= 0 or not text:
            return
        # 标记每个字符是否命中关键词，并按首次出现顺序编号
        flags = [False] * len(text)
        kw_ids = [None] * len(text)
        seen = {}
        for kw in kws:
            start = 0
            while True:
                i = text.find(kw, start)
                if i < 0:
                    break
                if kw not in seen:
                    seen[kw] = len(seen)
                for j in range(i, i + len(kw)):
                    flags[j] = True
                    if kw_ids[j] is None:
                        kw_ids[j] = seen[kw]
                start = i + len(kw)
        toks = [(text[i], flags[i], kw_ids[i]) for i in range(len(text))]

        size = 40 if h else 36
        max_w = (R - L) * 0.86
        def layout(sz):
            lines, cur, cur_w = [], [], 0.0
            for ch, f, kid in toks:
                w = ctx.text_width(ch, sz)
                if cur and cur_w + w > max_w:
                    lines.append(cur)
                    cur, cur_w = [], 0.0
                cur.append((ch, f, kid))
                cur_w += w
            if cur:
                lines.append(cur)
            return lines
        lines = layout(size)
        line_h = size * 1.5
        while len(lines) * line_h > (B - T) * 0.78 and size > 22:
            size -= 2
            lines = layout(size)
        k = len(seen)
        block_h = len(lines) * line_h
        y = (T + B) / 2 - block_h / 2
        cx = (L + R) / 2
        for line in lines:
            runs = []
            for ch, f, kid in line:
                if runs and runs[-1][1] == f:
                    runs[-1][0] += ch
                else:
                    runs.append([ch, f, kid])
            lw = sum(ctx.text_width(r[0], size) for r in runs)
            x = cx - lw / 2
            for run_text, f, kid in runs:
                rw = ctx.text_width(run_text, size)
                if f:
                    t = seg(progress, 0.35 + 0.45 * kid / k, 0.47 + 0.45 * kid / k)
                else:
                    t = 0.0
                if f and t > 0:
                    ctx.rect((x - 8, y + line_h / 2 - size * 0.72, x + rw + 8,
                              y + line_h / 2 + size * 0.80),
                             fill=ctx.alpha(acc, 0.16 * t * tp), radius=10)
                    ctx.text((x, y + line_h / 2), run_text, size,
                             color=ctx.alpha(acc, tp), anchor="lm", bold=True)
                else:
                    ctx.text((x, y + line_h / 2), run_text, size,
                             color=ctx.alpha(text_c, tp), anchor="lm")
                x += rw
            y += line_h