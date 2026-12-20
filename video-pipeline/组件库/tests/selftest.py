#!/usr/bin/env python3
"""组件库自测：①安全区 ②动画变化 ③缓存增量复用 ④字体解析 ⑤字幕静态一致。
运行：python3 -B tests/selftest.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import ImageChops, ImageStat

from comp_lib import Geo, render_frame, render_frames
from comp_lib.components import REGISTRY
from comp_lib.components.data_flow import DataFlow
from comp_lib.components.doc_split import DocSplit
from comp_lib import fonts

TOL = 8  # 像素容差（粗体描边约 0.035*字号*scale + 取整）

def demo_data(name):
    d = ROOT / "examples" / "data" / f"{name}.json"
    import json
    return json.loads(d.read_text("utf-8"))

def check_safe_zone():
    fails = []
    for name in REGISTRY:
        data = demo_data(name)
        for aspect in ("h", "v"):
            for resolution in ("1080p", "4k"):
                path, ctx = render_frame(name, data, theme="grid-black-ai",
                                         aspect=aspect, resolution=resolution,
                                         progress=0.85, return_ctx=True, use_cache=False)
                geo = ctx.geo
                x0, y0, x1, y1 = geo.safe_px
                for kind, bb in ctx.bounds:
                    if bb[0] < x0 - TOL or bb[1] < y0 - TOL or bb[2] > x1 + TOL or bb[3] > y1 + TOL:
                        fails.append(f"{name}/{aspect}/{resolution} {kind} 超界 {bb} vs 安全区 {(x0, y0, x1, y1)}")
                        break
    return fails

def check_animation():
    fails = []
    for name in REGISTRY:
        data = demo_data(name)
        p1 = render_frame(name, data, theme="grid-black-ai", aspect="h", progress=0.25)
        p2 = render_frame(name, data, theme="grid-black-ai", aspect="h", progress=0.75)
        diff = ImageChops.difference(_open(p1), _open(p2)).convert("L")
        hist = diff.histogram()
        total = sum(hist)
        changed = sum(hist[13:]) / total  # 灰度差 > 12 视为变化像素
        # 线条型组件（细轨道/小圆点）变化像素占比天然低于色块型，0.2% 已是肉眼明显变化
        if changed < 0.002:
            fails.append(f"{name} t=0.25 与 t=0.75 画面几乎相同（变化像素占比 {changed:.4f}）")
    return fails

def _open(p):
    from PIL import Image
    return Image.open(p).convert("RGB")

def check_cache():
    import shutil
    cdir = ROOT / "tmp" / "cache-selftest"
    shutil.rmtree(cdir, ignore_errors=True)
    data = demo_data("doc_split")
    r1 = render_frames("doc_split", data, theme="grid-black-ai", aspect="h",
                       progress_list=(0.5,), cache_dir=cdir)
    r2 = render_frames("doc_split", data, theme="grid-black-ai", aspect="h",
                       progress_list=(0.5,), cache_dir=cdir)
    fails = []
    if r1["misses"] != 1:
        fails.append(f"首次渲染应为 miss，实际 {r1}")
    if r2["hits"] != 1 or r2["paths"][0] != r1["paths"][0]:
        fails.append(f"二次渲染应命中缓存且路径相同，实际 {r2}")
    # 主题变化 → 失效
    r3 = render_frames("doc_split", data, theme="yeli-ink-dark", aspect="h",
                       progress_list=(0.5,), cache_dir=cdir)
    if r3["misses"] != 1:
        fails.append("主题变化应产生新键（miss）")
    # 内容变化 → 失效
    data2 = dict(data, title="改过的标题")
    r4 = render_frames("doc_split", data2, theme="grid-black-ai", aspect="h",
                       progress_list=(0.5,), cache_dir=cdir)
    if r4["misses"] != 1:
        fails.append("内容变化应产生新键（miss）")
    # 画幅变化 → 失效
    r5 = render_frames("doc_split", data, theme="grid-black-ai", aspect="h",
                       resolution="4k", progress_list=(0.5,), cache_dir=cdir)
    if r5["misses"] != 1:
        fails.append("画幅变化应产生新键（miss）")
    # 组件版本变化 → 失效
    old = DocSplit.VERSION
    try:
        DocSplit.VERSION = "9.9.9"
        r6 = render_frames("doc_split", data, theme="grid-black-ai", aspect="h",
                           progress_list=(0.5,), cache_dir=cdir)
        if r6["misses"] != 1:
            fails.append("组件版本变化应产生新键（miss）")
    finally:
        DocSplit.VERSION = old
    shutil.rmtree(cdir, ignore_errors=True)
    return fails

def check_subtitle_static():
    """字幕：同句任意 progress 帧像素完全一致；index 实测句选择生效；字号不超规范上限。"""
    from PIL import Image, ImageChops
    demo = demo_data("subtitle")
    fails = []
    # 同句两帧（无 index，按均分：t=0.30 与 t=0.45 都落在第 2 句）
    a = render_frame("subtitle", demo, aspect="v", progress=0.30, use_cache=False)
    b = render_frame("subtitle", demo, aspect="v", progress=0.45, use_cache=False)
    ia, ib = Image.open(a).convert("RGB"), Image.open(b).convert("RGB")
    if ImageChops.difference(ia, ib).getbbox() is not None:
        fails.append("同句不同帧像素不一致（应完全一致）")
    # index 实测句选择：任意 progress 显示同一句
    d3 = dict(demo)
    d3["index"] = 2
    c = render_frame("subtitle", d3, aspect="v", progress=0.2, use_cache=False)
    e = render_frame("subtitle", d3, aspect="v", progress=0.8, use_cache=False)
    ic, ie = Image.open(c).convert("RGB"), Image.open(e).convert("RGB")
    if ImageChops.difference(ic, ie).getbbox() is not None:
        fails.append("index 指定句在不同 progress 下不一致")
    if ImageChops.difference(ic, ia).getbbox() is None:
        fails.append("index=2 与均分句号画面相同，句选择未生效")
    # 字号规范：横 ≤37 竖 ≤32（文本 bbox 高约 1.2 倍字号，容差 1.35 倍）
    for aspect, limit in (("h", 50), ("v", 45)):
        _, ctx = render_frame("subtitle", demo, aspect=aspect, progress=0.3,
                              use_cache=False, return_ctx=True)
        tb = [bb for kind, bb in ctx.bounds if kind == "text"]
        if not tb:
            fails.append(aspect + ": 未绘制字幕文本")
            continue
        hmax = max(bb[3] - bb[1] for bb in tb)
        if hmax > limit:
            fails.append(aspect + ": 字幕字高超上限 " + str(limit))
    return fails


def main():
    total_fail = 0
    for label, fn in (("安全区", check_safe_zone), ("动画变化", check_animation),
                      ("缓存复用", check_cache), ("字体解析", check_font),
                      ("字幕静态一致", check_subtitle_static)):
        fails = fn()
        status = "PASS" if not fails else "FAIL"
        print(f"[{status}] {label}（{len(fails)} 处问题）")
        for f in fails:
            print(f"  - {f}")
        total_fail += len(fails)
    sys.exit(1 if total_fail else 0)


def check_font():
    import os
    fails = []
    old_cjk, old_mono = fonts.CJK_CANDIDATES, fonts.MONO_CANDIDATES
    old_env = os.environ.pop("VP_FONT_FILE", None)
    try:
        # ① VP_FONT_FILE 指向缺失文件 → 报错
        os.environ["VP_FONT_FILE"] = "/nonexistent/no-such-font.ttf"
        fonts.reset()
        try:
            fonts.font_path(False)
            fails.append("VP_FONT_FILE 指向缺失文件应报 FontNotFoundError")
        except fonts.FontNotFoundError:
            pass
        # ② 无环境变量且无候选 → 报错
        os.environ.pop("VP_FONT_FILE", None)
        fonts.CJK_CANDIDATES, fonts.MONO_CANDIDATES = [], []
        fonts.reset()
        try:
            fonts.font_path(False)
            fails.append("无候选字体应报 FontNotFoundError")
        except fonts.FontNotFoundError:
            pass
        # ③ VP_FONT_FILE 指向真实字体 → 直接采用
        fonts.CJK_CANDIDATES, fonts.MONO_CANDIDATES = old_cjk, old_mono
        base = fonts.font_path(False)
        os.environ["VP_FONT_FILE"] = base
        fonts.reset()
        if fonts.font_path(False) != base:
            fails.append("VP_FONT_FILE 应优先生效")
        # ④ 字体内容参与缓存键：换字体 → 同参数渲染应失效重绘
        import shutil
        cdir = ROOT / "tmp" / "cache-fonttest"
        shutil.rmtree(cdir, ignore_errors=True)
        data = demo_data("doc_split")
        os.environ.pop("VP_FONT_FILE", None)
        fonts.reset()
        r1 = render_frames("doc_split", data, theme="grid-black-ai", aspect="h",
                           progress_list=(0.5,), cache_dir=cdir)
        os.environ["VP_FONT_FILE"] = "/System/Library/Fonts/Menlo.ttc"
        fonts.reset()
        r2 = render_frames("doc_split", data, theme="grid-black-ai", aspect="h",
                           progress_list=(0.5,), cache_dir=cdir)
        if r2["misses"] != 1:
            fails.append(f"换字体应产生新缓存键（miss），实际 {r2}")
        shutil.rmtree(cdir, ignore_errors=True)
    finally:
        fonts.CJK_CANDIDATES, fonts.MONO_CANDIDATES = old_cjk, old_mono
        if old_env is not None:
            os.environ["VP_FONT_FILE"] = old_env
        else:
            os.environ.pop("VP_FONT_FILE", None)
        fonts.reset()
    return fails

if __name__ == "__main__":
    main()
