"""数据流：节点图上单一 accent 数据包按进度沿路径流动。

data = {
  "nodes": [{"id": "in", "label": "输入", "x": 0.1, "y": 0.5}, ...],  # x/y 为安全区比例 0..1
  "edges": [["in", "chunk"], ["chunk", "store"], ...],
  "path": ["in", "chunk", "store"],  # 可选，缺省按边链路自动推导
}
动画相位：0.05–0.4 节点交错入场 → 0.3–0.5 连线生长 → 0.55–0.9 数据包流动 → 0.85–0.95 终点高亮。
视觉规范 §5：同一时刻只允许一条 accent 数据流，本组件全程只有一个数据包。
"""
from ..easing import mix, seg
from .base import Component

class DataFlow(Component):
    NAME = "data_flow"
    VERSION = "1.0.2"

    @staticmethod
    def _default_path(nodes, edges):
        ids = [n["id"] for n in nodes]
        if not edges:
            return ids
        chain = [edges[0][0]]
        pool = list(edges)
        while pool:
            nxt = next((e for e in pool if e[0] == chain[-1]), None)
            if nxt is None:
                break
            chain.append(nxt[1])
            pool.remove(nxt)
        for i in ids:
            if i not in chain:
                chain.append(i)
        return chain

    def draw(self, ctx, data, progress):
        self._require(data, ["nodes", "edges"])
        theme, geo = ctx.theme, ctx.geo
        h = geo.aspect == "h"
        L, T, R, B = geo.safe
        acc, border, muted = theme.c("accent"), theme.c("border"), theme.c("muted")
        text_c, surface_c = theme.c("text"), theme.c("surface")
        nodes = data["nodes"]
        if not nodes:
            raise ValueError("data_flow: nodes 不能为空")
        by_id = {n["id"]: n for n in nodes}
        path = data.get("path") or self._default_path(nodes, data["edges"])
        for i in path:
            if i not in by_id:
                raise ValueError(f"data_flow: path 里的 {i!r} 不在 nodes 中")

        tp = seg(progress, 0.0, 0.1)
        if tp > 0:
            ctx.text((L, mix(T + 12, T, tp)), data.get("title", "数据流"),
                     46 if h else 38, color=ctx.alpha(text_c, tp), anchor="lt", bold=True)

        hdr = 96 if h else 76
        area = (L, T + hdr, R, B)
        def C(nid):
            n = by_id[nid]
            # 竖版按 (y, x) 重映射：流程沿上→下推进，横向不再挤压
            fx, fy = (n["x"], n["y"]) if h else (n["y"], n["x"])
            return (mix(area[0] + 110, area[2] - 110, fx),
                    mix(area[1] + 60, area[3] - 60, fy))
        nw, nh = (216, 74) if h else (200, 72)

        edges = data["edges"]
        ep = seg(progress, 0.3, 0.5)
        for i, (a, b) in enumerate(edges):
            if a not in by_id or b not in by_id:
                raise ValueError(f"data_flow: 边 {a}->{b} 引用了不存在的节点")
            if ep <= 0:
                break
            t = min(1.0, ep * len(edges) - i) if ep < 1 else 1.0
            if t <= 0:
                continue
            (ax, ay), (bx, by) = C(a), C(b)
            ctx.line([(ax, ay), (mix(ax, bx, t), mix(ay, by, t))],
                     ctx.alpha(muted, 0.85), width=2)

        for i, n in enumerate(nodes):
            ni = seg(progress, 0.05 + 0.25 * (i / len(nodes)), 0.05 + 0.25 * (i / len(nodes)) + 0.18)
            if ni <= 0:
                continue
            cx, cy = C(n["id"])
            box = (cx - nw * ni / 2, cy - nh * ni / 2, cx + nw * ni / 2, cy + nh * ni / 2)
            ctx.rect(box, fill=ctx.alpha(surface_c, ni), outline=ctx.alpha(border, ni),
                     width=1, radius=14)
            ctx.text((cx, cy + 1), n["label"], 30 if h else 28,
                     color=ctx.alpha(text_c, ni), anchor="mm")

        # 方向箭头（连线生长完成后出现，明确推进方向）
        for i, (a, b) in enumerate(edges):
            t = min(1.0, ep * len(edges) - i) if ep < 1 else 1.0
            if t < 1:
                continue
            (ax, ay), (bx, by) = C(a), C(b)
            d = ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5 or 1.0
            ux, uy = (bx - ax) / d, (by - ay) / d
            tipx, tipy = bx - ux * (nw / 2 + 8), by - uy * (nh / 2 + 8)
            px, py = -uy, ux
            s = 11
            ctx.poly([(tipx, tipy),
                      (tipx - ux * s + px * s * 0.6, tipy - uy * s + py * s * 0.6),
                      (tipx - ux * s - px * s * 0.6, tipy - uy * s - py * s * 0.6)],
                     fill=ctx.alpha(muted, 0.95))

        # 数据包沿路径流动（唯一 accent 数据流）
        pts = [C(i) for i in path]
        fp = seg(progress, 0.55, 0.9)
        if fp > 0:
            segs, total = [], 0.0
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                d = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
                segs.append(d)
                total += d
            if total > 0:
                want = total * fp
                acc_d, pos = 0.0, pts[0]
                for d, (p0, p1) in zip(segs, zip(pts, pts[1:])):
                    if acc_d + d >= want and d > 0:
                        t = (want - acc_d) / d
                        pos = (mix(p0[0], p1[0], t), mix(p0[1], p1[1], t))
                        break
                    acc_d += d
                else:
                    pos = pts[-1]
                if fp < 1:
                    ctx.dot(pos, 12, fill=acc)
                    ctx.ring(pos, 22, acc, width=1, a=0.45)

        # 终点高亮
        dp = seg(progress, 0.85, 0.95)
        if dp > 0:
            ex, ey = pts[-1]
            ctx.rect((ex - nw / 2 - 10, ey - nh / 2 - 10, ex + nw / 2 + 10, ey + nh / 2 + 10),
                     outline=ctx.alpha(acc, dp), width=2, radius=16)