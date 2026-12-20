"""统一 S 型缓动（视觉规范模板 §7：缓动窗口内 S 曲线，动画铺满 0.05–0.95）。"""

def smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)

def seg(p, start, end):
    """p 在 [start, end) 段内的归一化进度（已做 S 缓动）；段前 0，段后 1。"""
    if end <= start:
        return 1.0 if p >= end else 0.0
    return smooth((p - start) / (end - start))

def mix(a, b, t):
    return a + (b - a) * t

def grow(box, t, origin=None):
    """box 从中心（或指定点）按 t 缩放，t=0 为一点，t=1 为原框。"""
    x0, y0, x1, y1 = box
    cx, cy = origin if origin else ((x0 + x1) / 2, (y0 + y1) / 2)
    return (mix(cx, x0, t), mix(cy, y0, t), mix(cx, x1, t), mix(cy, y1, t))