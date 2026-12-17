"""向量空间检索：散点淡入 → 查询标记 → 搜索环扩散 → 命中路径与高亮。

data = {
  "query": "如何切分文档",
  "points": [{"label": "doc-1", "x": 0.15, "y": 0.3, "group": "a"}, ...],  # x/y 为绘图区比例 0..1
  "hit": "doc-4",  # 必须是 points 里已有的 label
}
动画相位：0.05–0.35 散点交错入场 → 0.3–0.42 查询条出现 → 0.5–0.86 搜索环两轮扩散
→ 0.7–0.88 命中连线（单一 accent 数据流）→ 0.86–0.95 命中点高亮。
横竖共用散点布局，仅绘图区随安全区变化（横竖独立布局）。
"""
from ..easing import mix, seg
from .base import Component

class VectorSearch(Component):
    NAME = "vector_search"
    VERSION = "1.0.3"

    def draw(self, ctx, data, progress):
        self._require(data, ["query", "points"])
        theme, geo = ctx.theme, ctx.geo
        h = geo.aspect == "h"
        L, T, R, B = geo.safe
        acc, border, muted = theme.c("accent"), theme.c("border"), theme.c("muted")
        text_c, field_c = theme.c("text"), theme.c("field")
        points = data["points"]
        if not points:
            raise ValueError("vector_search: points 不能为空")
        hit_label = data.get("hit")
        if hit_label is None:
            # 缺省按比例坐标取距查询点 (0.5, 0.52) 最近者：比例空间与画幅无关 → 双版同一语义
            hit_label = min(points, key=lambda p: (p["x"] - 0.5) ** 2 + (p["y"] - 0.52) ** 2)["label"]
        hit = next((p for p in points if p["label"] == hit_label), None)
        if hit is None:
            raise ValueError(f"vector_search: hit={hit_label!r} 不在 points 中")

        tp = seg(progress, 0.0, 0.1)
        if tp > 0:
            ctx.text((L, mix(T + 12, T, tp)), data.get("title", "向量空间检索"),
                     46 if h else 38, color=ctx.alpha(text_c, tp), anchor="lt", bold=True)

        hdr = 130 if h else 110  # 标题 + 查询条区高
        plot = (L, T + hdr, R, B)
        mpad = 60 if h else 40
        def P(fx, fy):
            return (mix(plot[0] + mpad, plot[2] - mpad, fx),
                    mix(plot[1] + mpad, plot[3] - mpad, fy))

        # 散点交错入场
        for i, p in enumerate(points):
            pi = seg(progress, 0.05 + 0.22 * (i / len(points)), 0.05 + 0.22 * (i / len(points)) + 0.2)
            if pi <= 0:
                continue
            cx, cy = P(p["x"], p["y"])
            ctx.dot((cx, cy), 13 * pi, fill=ctx.alpha(field_c, pi),
                    outline=ctx.alpha(border, pi), width=1)
            ctx.text((cx, cy + 26 * pi), p["label"], 26 if h else 22,
                     color=ctx.alpha(muted, pi), anchor="ma")

        # 查询条（顶端胶囊）
        qp = seg(progress, 0.3, 0.42)
        if qp > 0:
            chip_h = 54 if h else 44
            chip_y = T + hdr - chip_h - 8  # 标题之下、绘图区之上，不与标题重叠
            qw = min((R - L) * 0.62, 520 if h else 300)
            ctx.rect((L, chip_y, L + qw, chip_y + chip_h),
                     fill=ctx.alpha(field_c, qp), outline=ctx.alpha(acc, qp), width=1, radius=chip_h / 2)
            ctx.text_fit((L + 28, chip_y + chip_h / 2), data["query"], 30 if h else 24,
                         qw - 56, color=ctx.alpha(text_c, qp), anchor="lm")

        # 查询标记点（绘图区中心）
        q = (mix(plot[0], plot[2], 0.5), mix(plot[1], plot[3], 0.52))
        qin = seg(progress, 0.42, 0.52)
        if qin > 0:
            ctx.dot(q, 11 * qin, fill=ctx.alpha(acc, qin))
            ctx.text((q[0], q[1] + 24 * qin), "query", 24 if h else 20,
                     color=ctx.alpha(acc, qin), anchor="ma")

        # 两轮搜索环扩散（半径上限 = 查询点到绘图区边缘的最近距离，不越安全区）
        max_r = min(q[0] - plot[0], plot[2] - q[0], q[1] - plot[1], plot[3] - q[1])
        r1 = seg(progress, 0.5, 0.82)
        if 0 < r1 < 1:
            ctx.ring(q, max_r * 0.72 * r1, acc, width=2, a=0.75 * (1 - r1))
        r2 = seg(progress, 0.56, 0.88)
        if 0 < r2 < 1:
            ctx.ring(q, max_r * 0.95 * r2, acc, width=1, a=0.5 * (1 - r2))

        # 命中连线 + 数据包（同一时刻唯一 accent 数据流）
        hx, hy = P(hit["x"], hit["y"])
        fp = seg(progress, 0.7, 0.88)
        if fp > 0:
            ctx.line([q, (mix(q[0], hx, fp), mix(q[1], hy, fp))],
                     ctx.alpha(acc, 0.9), width=3, dashed=True)
            px, py = mix(q[0], hx, seg(progress, 0.7, 0.86)), mix(q[1], hy, seg(progress, 0.7, 0.86))
            if fp < 1:
                ctx.dot((px, py), 9, fill=acc)

        # 命中高亮
        hp = seg(progress, 0.86, 0.95)
        if hp > 0:
            ctx.dot((hx, hy), 17 * hp, fill=acc)
            ctx.ring((hx, hy), 30 * hp, acc, width=2, a=hp)
            ctx.text((hx, hy + 42), hit_label, 28 if h else 24,
                     color=acc, anchor="ma", bold=True)
        elif fp >= 1:
            ctx.dot((hx, hy), 13, fill=ctx.alpha(field_c, 1.0), outline=ctx.alpha(border, 1.0), width=1)