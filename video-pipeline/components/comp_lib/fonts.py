"""字体解析：环境变量 VP_FONT_FILE 优先，其次按平台探测中文字体；全部缺失时报错。

解决组件绘制与预览字体仅限 macOS 的问题：
  1. 设 VP_FONT_FILE=字体文件路径 → 直接使用该字体（文件缺失/不可加载直接报错）；
  2. 未设置时按 macOS / Windows / Linux 常见中文字体路径依次探测；
  3. 等宽字体缺失时回退中文字体；中文与等宽全部不可用 → FontNotFoundError。
缓存键含字体文件内容哈希（见 cache.frame_key），换字体自动失效。
"""
import hashlib
import os
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

ENV_VAR = "VP_FONT_FILE"

class FontNotFoundError(RuntimeError):
    pass

CJK_CANDIDATES = [
    # macOS
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Songti.ttc",
    # Windows
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/simsun.ttc",
    # Linux
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
]

MONO_CANDIDATES = [
    "/System/Library/Fonts/Menlo.ttc",
    "C:/Windows/Fonts/consola.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]

def _candidates(mono):
    env = os.environ.get(ENV_VAR, "").strip()
    if env:
        if not Path(env).exists():
            raise FontNotFoundError(f"{ENV_VAR}={env} 指向的字体文件不存在")
        return [env]
    return MONO_CANDIDATES if mono else CJK_CANDIDATES

def _loadable(path):
    try:
        ImageFont.truetype(path, 16)
        return True
    except OSError:
        return False

@lru_cache(maxsize=8)
def font_path(mono=False):
    """解析字体文件路径；VP_FONT_FILE 优先，mono 缺失时回退中文字体。"""
    tried = []
    for p in _candidates(mono):
        tried.append(p)
        if _loadable(p):
            return p
    if mono:
        return font_path(False)  # 等宽缺失 → 回退中文字体
    raise FontNotFoundError(
        "未找到可用中文字体。可设环境变量 " + ENV_VAR + "=中文字体文件路径。尝试过："
        + "; ".join(tried))

@lru_cache(maxsize=8)
def content_id(mono=False):
    """字体文件内容的 sha256，供帧缓存键使用：换字体 → 缓存整体失效。"""
    h = hashlib.sha256()
    with open(font_path(mono), "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def reset():
    """清理解析缓存（环境变量变化后调用，供测试与换字体场景）。"""
    font_path.cache_clear()
    content_id.cache_clear()