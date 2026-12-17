#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""场景示例.py — 增量渲染最小可用双版场景回调（两镜有教学意义短动画）。

回调接口（增量渲染.py 逐帧调用）：
  render(side, local, g, w, h, fps, sentences, shot) -> (PIL.Image, boxes)
    side      "landscape" | "portrait"（横竖独立布局在此分叉）
    local     本镜本地帧序（0 起）
    g         全片连续帧号
    w, h      该画幅像素尺寸
    fps       帧率
    sentences 本镜覆盖句（timeline.json sentences 原始 dict 列表，按序）
    shot      本镜 shots 原始 dict（shot["layout"][side] 即该画幅布局）
  返回 boxes = [{"role": "text|subtitle|decoration", "id": "...", "rect": [x1,y1,x2,y2]}]，
  rect 为该画幅像素坐标；无字帧也要返回空列表。

两镜教学动画（正文/装饰随帧推进，字幕同句位置固定）：
  镜1「增量渲染三步走」：进度条 + 当前步骤（校验→渲染→拼接）随帧推进；
  镜2「只重渲受影响镜头」：扫描条 + 命中提示（扫描→命中→补渲）随帧推进。
  正文/字幕字号均 >=30px；标题短句控制横版 <=37 字、竖版 <=32 字。

字体：经 components/comp_lib/fonts.py 解析（VP_FONT_FILE 优先、按平台探测中文字体；其内容变化入缓存指纹）。
场景被复制到其他目录找不到组件库时，回退 VP_FONT_FILE 或常见系统中文字体（同 fonts.py 口径）。
指纹约定：IMPORTS / deps() 声明的文件内容变化、本模块源码变化即失效缓存。
运行环境：python3 + Pillow。
"""
import os, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
IMPORTS = ["assets/中文.txt"]  # 代码/素材依赖声明：内容变化即失效


def _resolve_font():
    """中文字体路径：组件库 comp_lib/fonts.py 解析（VP_FONT_FILE 优先，跨平台探测）；
    找不到组件库（场景被复制到其他目录）时回退 VP_FONT_FILE 或常见系统字体。"""
    for base in (HERE, *HERE.parents):
        lib = base / "components"
        if (lib / "comp_lib" / "fonts.py").is_file():
            if str(lib) not in sys.path:
                sys.path.insert(0, str(lib))
            from comp_lib import fonts
            return fonts.font_path(False)
    env = os.environ.get("VP_FONT_FILE", "").strip()
    if env and Path(env).is_file():
        return env
    for p in ("/System/Library/Fonts/Hiragino Sans GB.ttc",  # macOS
              "C:/Windows/Fonts/msyh.ttc",                    # Windows
              "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"):  # Linux
        if Path(p).is_file():
            return p
    raise RuntimeError("未找到可用中文字体：请设 VP_FONT_FILE=中文字体文件路径（或恢复 components/comp_lib）")


FONT = _resolve_font()
BG = (46, 50, 60)   # 亮度下限：须高于 blackdetect pix_th=0.10（否则整片判黑场）
FG = (245, 245, 245)
ACCENT = (255, 96, 64)
SOFT = (150, 158, 172)
TRACK = (58, 62, 72)
STEPS_A = ("校验单源", "逐镜渲染", "无损拼接")
STEPS_B = ("扫描镜头", "命中缓存", "只补变化")


def deps():
    """需要指纹跟踪的素材名（相对本文件）；与本模块同目录解析。"""
    return []


def _font(size):
    from PIL import ImageFont
    return ImageFont.truetype(FONT, size)


def _centered(d, xy, text, font, fill):
    d.text(xy, text, font=font, fill=fill, anchor="mm")
    x0, y0, x1, y1 = d.textbbox(xy, text, font=font, anchor="mm")
    return [int(x0), int(y0), int(x1), int(y1)]


def _active_sentence(sentences, g, fps):
    """当前帧对应句（同句内返回同一句，字幕位置才能固定）；
    句间留白 / 句前帧返回 None——留白期不显示字幕。"""
    t = g / fps
    for s in sentences:
        if s.get("start", 0) - 1e-9 <= t < s.get("end", 0) - 1e-9:
            return s
    return None


def render(side, local, g, w, h, fps, sentences, shot):
    from PIL import Image, ImageDraw
    # 背景亮度随帧推进（每帧全画面像素变化，使动画可见、避免 freezedetect 判静止；
    # 上限仍为深灰，不越黑场阈值，也不削弱文字对比度）。
    pulse = (g * 3) % 66
    bg = (BG[0] + pulse, BG[1] + pulse, BG[2] + pulse)
    img = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(img)
    portrait = side == "portrait"
    # 横竖独立布局：坐标全部落在播放安全区内（横 左右4.7/上17.6/下11.1%，竖 左5.5/右17.9/上14/下22.8%）
    if portrait:
        title_y, bar_y, count_y, sub_y = int(h * 0.28), int(h * 0.50), int(h * 0.57), int(h * 0.68)
        title_size, count_size, sub_size = 56, 38, 44
        bar_x0, bar_x1 = int(w * 0.14), int(w * 0.84)
        bar_h = 18
    else:
        title_y, bar_y, count_y, sub_y = int(h * 0.38), int(h * 0.58), int(h * 0.66), int(h * 0.79)
        title_size, count_size, sub_size = 64, 40, 42
        bar_x0, bar_x1 = int(w * 0.22), int(w * 0.78)
        bar_h = 20

    words = (HERE / "assets" / "中文.txt").read_text(encoding="utf-8").split()
    title = words[0] if words else "示例"
    is_first = shot.get("id") == "sc01"
    steps = STEPS_A if is_first else STEPS_B
    # 本镜总帧数（同源句时段推导）；进度条随帧推进，避免任何 1s 冻结
    s0 = sentences[0] if sentences else None
    total = max(1, int(round((s0.get("end", 0) - s0.get("start", 0)) * fps))) if s0 else 1
    p = min(1.0, max(0.0, local / float(max(1, total - 1))))
    idx = min(len(steps) - 1, int(p * len(steps)))

    boxes = []
    f_title = _font(title_size)
    boxes.append({"role": "text", "id": "title",
                  "rect": _centered(d, (w // 2, title_y), title, f_title, ACCENT)})
    # 轨道 + 已过进度（decoration，几何随帧变化；不压正文/字幕）
    d.rectangle([bar_x0, bar_y - bar_h // 2, bar_x1, bar_y + bar_h // 2], fill=TRACK)
    px = bar_x0 + max(4, int((bar_x1 - bar_x0) * p))
    d.rectangle([bar_x0, bar_y - bar_h // 2, px, bar_y + bar_h // 2], fill=ACCENT)
    boxes.append({"role": "decoration", "id": "progress",
                  "rect": [bar_x0, bar_y - bar_h // 2, px, bar_y + bar_h // 2]})
    f_count = _font(count_size)
    boxes.append({"role": "text", "id": "step",
                  "rect": _centered(d, (w // 2, count_y), steps[idx], f_count, SOFT)})
    # 字幕：同句固定位置、固定字号，id=句ID（视觉验收 subtitle_jump / subtitle_id 均满足）
    cur = _active_sentence(sentences, g, fps)
    if cur and (cur.get("text") or "").strip():
        f_sub = _font(sub_size)
        boxes.append({"role": "subtitle", "id": cur["id"],
                      "rect": _centered(d, (w // 2, sub_y), cur["text"], f_sub, FG)})
    return img, boxes


if __name__ == "__main__":
    # 自检：渲一帧横版样图（覆盖两镜）
    for sid, local, g, seg in (("sc01", 30, 30, [{"id": "s01", "text": "先看第一个镜头的旁白", "start": 0, "end": 4}]),
                               ("sc02", 150, 150, [{"id": "s02", "text": "再看第二个镜头的旁白", "start": 4, "end": 7.5}])):
        img, boxes = render("landscape", local, g, 1920, 1080, 30, seg, {"id": sid})
        img.save(HERE / ("自检-" + sid + ".png"))
        print("自检 OK:", sid, boxes)
