"""字幕：逐句整段显示，句内完全静止（无任何动效），同句不同帧像素完全一致。

data = {"sentences": ["第一句", ...]}
句选择：
  · "index"（0 基句号）：实测句选择——由外部时间轴按实测句起止时间算好句号直接传入，
    任意 progress 帧显示同一句；
  · 未传 index 时按 progress 均分推算（0.25 → 第 2 句句首）。
字号按字幕规范上限：横 37 / 竖 32。布局：居中胶囊贴安全区下缘
（1080P 横字幕底边 y≤959 / 竖 y≤1482，4K 等比）。
"""
from .base import Component

class Subtitle(Component):
    NAME = "subtitle"
    VERSION = "1.1.0"

    def draw(self, ctx, data, progress):
        self._require(data, ["sentences"])
        sents = data["sentences"]
        if not sents:
            raise ValueError("subtitle: sentences 不能为空")
        theme, geo = ctx.theme, ctx.geo
        L, T, R, B = geo.safe
        n = len(sents)
        if "index" in data:
            idx = max(0, min(n - 1, int(data["index"])))
        else:
            idx = min(n - 1, int(min(float(progress), 0.999) * n))
        text = str(sents[idx]).strip()
        if not text:
            return
        size = 37 if geo.aspect == "h" else 32
        pad_x, pad_y = 24, 14
        line_h = size * 1.42
        max_w = (R - L) * 0.78 - pad_x * 2
        lines = ctx.wrap(text, size, max_w)
        w = max(ctx.text_width(ln, size) for ln in lines)
        cx = (L + R) / 2
        box = (cx - w / 2 - pad_x, B - len(lines) * line_h - pad_y * 2,
               cx + w / 2 + pad_x, B)
        ctx.rect(box, fill=ctx.alpha(theme.c("field"), 0.85), radius=12)
        y = box[1] + pad_y + line_h / 2
        for ln in lines:
            ctx.text((cx, y), ln, size, color=theme.c("text"), anchor="mm")
            y += line_h