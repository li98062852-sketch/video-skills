"""画幅与分辨率：只有 1080P 与原生 4K 两档，横/竖两种布局。

布局与字号一律以 1080P 逻辑像素书写（视觉规范模板 §3），4K 由 scale=2 等比放大。
安全区来自 Agents.md 双渠道实测值（画板 1/2.png）：
  竖屏 左 5.5% / 上 14% / 右 17.9% / 下 22.8%
  横屏 左 4.7% / 上 17.6% / 右 4.7% / 下 11.1%
字幕底边上限（1080P，Y 向下）：竖 y≤1482、横 y≤959，4K 等比。
"""

ASPECT_SIZES = {"h": (1920, 1080), "v": (1080, 1920)}  # 1080P 逻辑尺寸
RESOLUTION_SCALE = {"1080p": 1.0, "4k": 2.0}
SAFE_MARGIN = {
    "h": {"left": 0.047, "top": 0.176, "right": 0.047, "bottom": 0.111},
    "v": {"left": 0.055, "top": 0.140, "right": 0.179, "bottom": 0.228},
}
SUBTITLE_BOTTOM_1080 = {"h": 959, "v": 1482}

class Geo:
    def __init__(self, aspect="h", resolution="1080p"):
        if aspect not in ASPECT_SIZES:
            raise ValueError(f"aspect 只支持 {sorted(ASPECT_SIZES)}")
        if resolution not in RESOLUTION_SCALE:
            raise ValueError(f"resolution 只支持 {sorted(RESOLUTION_SCALE)}（无中间档位）")
        self.aspect = aspect
        self.resolution = resolution
        self.logical_w, self.logical_h = ASPECT_SIZES[aspect]
        self.scale = RESOLUTION_SCALE[resolution]
        self.width = int(self.logical_w * self.scale)
        self.height = int(self.logical_h * self.scale)
        m = SAFE_MARGIN[aspect]
        self.safe = (
            self.logical_w * m["left"],
            self.logical_h * m["top"],
            self.logical_w * (1 - m["right"]),
            self.logical_h * (1 - m["bottom"]),
        )
        self.safe_px = tuple(int(round(v * self.scale)) for v in self.safe)
        self.subtitle_bottom_px = int(SUBTITLE_BOTTOM_1080[aspect] * self.scale)

    def key(self):
        return f"{self.aspect}-{self.resolution}"