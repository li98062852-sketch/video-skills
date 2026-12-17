"""渲染入口：进度驱动的关键帧渲染 + 帧缓存增量复用。"""
from pathlib import Path

from PIL import Image

from .cache import FrameCache, frame_key
from .canvas import Geo
from .components import REGISTRY, get_component
from .drawing import Ctx
from .theme import Theme

LIB_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CACHE_DIR = LIB_DIR / "tmp" / "cache"

def _render(comp, data, theme, geo, progress, cache, use_cache):
    key = frame_key(comp, data, theme, geo, progress)
    if use_cache:
        hit = cache.get(comp.NAME, key)
        if hit is not None:
            return hit, True, None
    img = Image.new("RGBA", (geo.width, geo.height), theme.c("page"))
    ctx = Ctx(img, geo, theme)
    comp.draw(ctx, data, float(min(1.0, max(0.0, progress))))
    return cache.put(comp.NAME, key, img), False, ctx

def render_frame(component, data, theme=None, aspect="h", resolution="1080p",
                 progress=0.8, cache_dir=None, use_cache=True, return_ctx=False):
    """渲染单帧，返回 PNG 路径（return_ctx=True 时附带 ctx 供自测取 bounds）。"""
    comp = get_component(component) if isinstance(component, str) else component
    theme = Theme() if theme is None else (Theme(name=theme) if isinstance(theme, str) else theme)
    geo = Geo(aspect, resolution)
    cache = FrameCache(cache_dir or DEFAULT_CACHE_DIR)
    path, _, ctx = _render(comp, data, theme, geo, progress, cache, use_cache)
    return (path, ctx) if return_ctx else path

def render_frames(component, data, theme=None, aspect="h", resolution="1080p",
                  progress_list=(0.2, 0.5, 0.8), cache_dir=None, use_cache=True):
    """渲染多帧。返回 {"paths": [...], "hits": n, "misses": n}。"""
    comp = get_component(component) if isinstance(component, str) else component
    theme = Theme() if theme is None else (Theme(name=theme) if isinstance(theme, str) else theme)
    geo = Geo(aspect, resolution)
    cache = FrameCache(cache_dir or DEFAULT_CACHE_DIR)
    paths, hits, misses = [], 0, 0
    for p in progress_list:
        path, from_cache, _ = _render(comp, data, theme, geo, p, cache, use_cache)
        paths.append(path)
        hits += 1 if from_cache else 0
        misses += 0 if from_cache else 1
    return {"paths": paths, "hits": hits, "misses": misses}

def _cli():
    import argparse
    import json
    ap = argparse.ArgumentParser(description="渲染组件关键帧（本地 Pillow，无网络）")
    ap.add_argument("--component", required=True, choices=sorted(REGISTRY))
    ap.add_argument("--data", required=True, help="JSON 数据文件路径（外部数据接入）")
    ap.add_argument("--theme", default="a-black-boldcut")
    ap.add_argument("--aspect", default="h", choices=["h", "v"])
    ap.add_argument("--resolution", default="1080p", choices=["1080p", "4k"])
    ap.add_argument("--frames", default="0.2,0.5,0.8", help="逗号分隔的进度点")
    ap.add_argument("--cache-dir", default=None)
    a = ap.parse_args()
    data = json.loads(Path(a.data).read_text("utf-8"))
    frames = [float(x) for x in a.frames.split(",")]
    res = render_frames(a.component, data, theme=a.theme, aspect=a.aspect,
                        resolution=a.resolution, progress_list=frames, cache_dir=a.cache_dir)
    for p in res["paths"]:
        print(p)
    print(f"cache hits={res['hits']} misses={res['misses']}")

if __name__ == "__main__":
    _cli()