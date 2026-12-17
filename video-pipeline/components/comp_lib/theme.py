"""主题 tokens：外部数据接入点之一。

全部预设色板逐字取自 ../../styles/ 定义文件，禁止库外自创色。
自定义主题直接传 tokens dict（键：page/surface/field/text/muted/accent/border）。
"""
from dataclasses import dataclass

PRESETS = {
    "a-black-boldcut": {
        "page": "#000000", "surface": "#111111", "field": "#1a1a1a",
        "text": "#ffffff", "muted": "#888888", "accent": "#FF3B30", "border": "#333333",
    },
    "b-cream-cards": {
        "page": "#FDF6EC", "surface": "#FFFFFF", "field": "#FFF3E0",
        "text": "#3E3A39", "muted": "#A89F94", "accent": "#FF8A65", "border": "#F0E4D5",
    },
    "grid-black-ai": {
        "page": "#0d0d12", "surface": "#16161d", "field": "#1e1e26",
        "text": "#e8e8ec", "muted": "#7a7a85", "accent": "#4ADE80", "border": "#2e2e38",
    },
    "ink-dark": {
        "page": "#1b1c21", "surface": "#18171c", "field": "#22222a",
        "text": "#ffffff", "muted": "#9a9aa5", "accent": "#743CD3", "border": "#3a3a45",
    },
    "ink-paper": {
        "page": "#F1EAD9", "surface": "#FFFFFF", "field": "#E4DED2",
        "text": "#1F1F1F", "muted": "#8A8070", "accent": "#C0942C", "border": "#E3D9C2",
    },
    "evidence-card-flow": {
        "page": "#1B1C21", "surface": "#FFFFFF", "field": "#FFFCFF",
        "text": "#141414", "muted": "#96969E", "accent": "#7844E2", "border": "#333333",
    },
}

def _hex(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

@dataclass
class Theme:
    name: str = "a-black-boldcut"
    tokens: dict = None

    def __post_init__(self):
        if self.tokens is None:
            if self.name not in PRESETS:
                raise ValueError(f"未知主题预设 {self.name}，可用：{sorted(PRESETS)}；或直接传 tokens dict")
            self.tokens = dict(PRESETS[self.name])

    def c(self, key):
        """取色为 (r, g, b, 255)。"""
        return _hex(self.tokens[key]) + (255,)

    def hashable(self):
        return {"name": self.name, "tokens": self.tokens}

def from_preset(name):
    return Theme(name=name)