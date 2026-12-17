"""帧缓存：键 = 库版本 + 组件版本 + 数据 + 主题 + 画幅像素 + 进度。

任一要素变化 → 新键（失效）；全部相同 → 直接复用已渲染 PNG（增量复用）。
"""
import hashlib
import json
from pathlib import Path

from . import fonts

LIB_VERSION = "1.1.0"

def frame_key(component, data, theme, geo, progress):
    payload = {
        "lib": LIB_VERSION,
        "font": [fonts.content_id(False), fonts.content_id(True)],
        "component": component.NAME,
        "version": component.VERSION,
        "data": data,
        "theme": theme.hashable(),
        "frame": [geo.width, geo.height],
        "progress": round(float(progress), 6),
    }
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()

class FrameCache:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, comp_name, key):
        return self.root / f"{comp_name}-{key[:16]}.png"

    def get(self, comp_name, key):
        p = self._path(comp_name, key)
        return p if p.exists() else None

    def put(self, comp_name, key, img):
        p = self._path(comp_name, key)
        img.save(p)
        return p
