"""绘制上下文：全部坐标用 1080P 逻辑像素，由 scale 等比映射到实际画布。

每次绘制都会记录实际像素 bbox 到 ctx.bounds，供安全区自测使用。
"""
import math
from functools import lru_cache

from PIL import ImageDraw, ImageFont

from . import fonts

@lru_cache(maxsize=96)
def _font(px, mono, path):
    return ImageFont.truetype(path, max(6, int(round(px))), index=0)


def _load_font(px, mono=False):
    return _font(px, mono, fonts.font_path(mono))

class Ctx:
    def __init__(self, img, geo, theme, params=None):
        self.img = img
        self.d = ImageDraw.Draw(img, "RGBA")
        self.geo = geo
        self.theme = theme
        # 风格参数注入通道（旧组件忽略；数据声明注册的新组件按它取 layout/typography）
        self.params = dict(params or {})
        self.s = geo.scale
        self.bounds = []

    # ---- 坐标换算 ----
    def _sbox(self, box):
        return tuple(round(v * self.s) for v in box)

    def _sp(self, pt):
        return (round(pt[0] * self.s), round(pt[1] * self.s))

    def alpha(self, color, a):
        """颜色加透明度，a∈[0,1]。"""
        return (color[0], color[1], color[2], int(max(0.0, min(1.0, a)) * 255))

    # ---- 基本图元 ----
    def rect(self, box, fill=None, outline=None, width=1, radius=0):
        sb = self._sbox(box)
        self.d.rounded_rectangle(sb, radius=round(radius * self.s),
                                 fill=fill, outline=outline,
                                 width=max(1, round(width * self.s)))
        self.bounds.append(("rect", sb))

    def line(self, pts, fill, width=1, dashed=False):
        sp = [self._sp(p) for p in pts]
        w = max(1, round(width * self.s))
        if dashed:
            dash = max(4, round(9 * self.s))
            for (x0, y0), (x1, y1) in zip(sp, sp[1:]):
                dist = math.hypot(x1 - x0, y1 - y0)
                if dist == 0:
                    continue
                ux, uy = (x1 - x0) / dist, (y1 - y0) / dist
                t = 0.0
                while t < dist:
                    t2 = min(t + dash, dist)
                    self.d.line([(x0 + ux * t, y0 + uy * t), (x0 + ux * t2, y0 + uy * t2)],
                                fill=fill, width=w)
                    t = t2 + dash
        else:
            self.d.line(sp, fill=fill, width=w)
        self.bounds.append(("line", (min(p[0] for p in sp), min(p[1] for p in sp),
                                     max(p[0] for p in sp), max(p[1] for p in sp))))

    def dot(self, center, r, fill=None, outline=None, width=1):
        c = self._sp(center)
        rr = round(r * self.s)
        self.d.ellipse([c[0] - rr, c[1] - rr, c[0] + rr, c[1] + rr],
                       fill=fill, outline=outline, width=max(1, round(width * self.s)))
        self.bounds.append(("dot", (c[0] - rr, c[1] - rr, c[0] + rr, c[1] + rr)))

    def poly(self, pts, fill):
        sp = [self._sp(p) for p in pts]
        self.d.polygon(sp, fill=fill)
        self.bounds.append(("poly", (min(p[0] for p in sp), min(p[1] for p in sp),
                                     max(p[0] for p in sp), max(p[1] for p in sp))))

    def ring(self, center, r, color, width=2, a=1.0):
        self.dot(center, r, fill=None, outline=self.alpha(color, a), width=width)

    # ---- 文本 ----
    def text(self, pos, txt, size, color=None, anchor="la", bold=False, mono=False):
        f = _load_font(size * self.s, mono)
        sp = self._sp(pos)
        col = color or self.theme.c("text")
        sw = max(1, round(size * self.s * 0.035)) if bold else 0
        self.d.text(sp, txt, font=f, fill=col, anchor=anchor,
                    stroke_width=sw, stroke_fill=col)
        bb = self.d.textbbox(sp, txt, font=f, anchor=anchor, stroke_width=sw)
        self.bounds.append(("text", bb))
        return tuple(v / self.s for v in bb)

    def text_fit(self, pos, txt, size, max_w, color=None, anchor="la", **kw):
        """按逻辑宽度截断加省略号。"""
        f = _load_font(size * self.s, kw.get("mono", False))
        limit = max_w * self.s
        if self.d.textlength(txt, font=f) > limit:
            while txt and self.d.textlength(txt + "…", font=f) > limit:
                txt = txt[:-1]
            txt += "…"
        return self.text(pos, txt, size, color=color, anchor=anchor, **kw)

    def text_width(self, txt, size, mono=False):
        """文本逻辑像素宽度（1080P 坐标）。"""
        return self.d.textlength(txt, font=_load_font(size * self.s, mono)) / self.s

    def wrap(self, txt, size, max_w, mono=False):
        """按逻辑宽度逐字折行（中文友好），返回行列表；换行符强制换行。"""
        lines, cur = [], ""
        for ch in txt:
            if ch == "\n":
                lines.append(cur)
                cur = ""
                continue
            if cur and self.text_width(cur + ch, size, mono) > max_w:
                lines.append(cur)
                cur = ch
            else:
                cur += ch
        lines.append(cur)
        return lines