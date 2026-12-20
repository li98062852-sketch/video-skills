"""组件库 comp_lib：八种进度驱动动画绘制组件（doc_split / vector_search / data_flow /
subtitle / title_card / keyword_highlight / compare_card / zoom_pan）。

依赖：本地 Pillow（/usr/bin/python3）。无网络、无额外依赖。
"""
from .canvas import Geo
from .components import REGISTRY, get_component
from .theme import PRESETS, Theme, list_styles

__all__ = ["Geo", "Theme", "PRESETS", "list_styles", "REGISTRY", "get_component", "render_frame", "render_frames"]


def __getattr__(name):
    # render 懒加载：python -m comp_lib.render 时不重复导入
    if name in ("render_frame", "render_frames"):
        from . import render
        return getattr(render, name)
    raise AttributeError(name)
