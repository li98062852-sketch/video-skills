"""标题/章节卡：章节号 + 标题 + accent 下划线 + 可选副标题，居中静帧卡。

data = {"title": "章节标题", "chapter": "02", "subtitle": "可选副标题"}
动画：0.05–0.28 章节号与标题上移淡入 → 0.30–0.50 accent 下划线左→右生长
→ 0.42–0.58 副标题淡入，之后静止（作章节间静帧段使用）。
横竖独立：竖版字号与下划线长度按安全区宽度收缩。
"""
from ..easing import mix, seg
from .base import Component

class TitleCard(Component):
    NAME = "title_card"
    VERSION = "1.0.0"

    def draw(self, ctx, data, progress):
        self._require(data, ["title"])
        theme, geo = ctx.theme, ctx.geo
        h = geo.aspect == "h"
        L, T, R, B = geo.safe
        acc, text_c, muted = theme.c("accent"), theme.c("text"), theme.c("muted")
        cx = (L + R) / 2
        mid_y = (T + B) / 2
        num_size = 96 if h else 80
        title_size = 72 if h else 56
        sub_size = 34 if h else 30
        y = mid_y - (130 if h else 110)
        ly = mid_y + (78 if h else 66)
        np_ = seg(progress, 0.05, 0.28)
        if np_ > 0:
            chapter = str(data.get("chapter", "")).strip()
            if chapter:
                ctx.text((cx, mix(y + 24, y, np_)), chapter, num_size,
                         color=ctx.alpha(acc, np_), anchor="mb", bold=True, mono=True)
            ctx.text((cx, mix(y + 66, y + 42, np_)), data["title"], title_size,
                     color=ctx.alpha(text_c, np_), anchor="mt", bold=True)
        up = seg(progress, 0.30, 0.50)
        if up > 0:
            uw = min(360 if h else 280, (R - L) * 0.5) * up
            ctx.line([(cx - uw / 2, ly), (cx + uw / 2, ly)], acc, width=5)
        sub = data.get("subtitle")
        sp = seg(progress, 0.42, 0.58)
        if sub and sp > 0:
            ctx.text((cx, mix(ly + 34, ly + 18, sp)), sub, sub_size,
                     color=ctx.alpha(muted, sp), anchor="mt")