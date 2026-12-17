#!/usr/bin/env python3
"""生成双版三组件对照预览（横版一行 + 竖版一行，t=0.85）。
运行：python3 preview/make_preview.py  →  tmp/预览/双版三组件对照.png（不入库）
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw, ImageFont

from comp_lib import render_frame
from comp_lib import fonts

COMPS = ["doc_split", "vector_search", "data_flow"]
THEME = "grid-black-ai"
KEYDIR = ROOT / "tmp" / "keyframes"

def demo(name):
    import json
    return json.loads((ROOT / "examples" / "data" / f"{name}.json").read_text("utf-8"))

def font(sz):
    return ImageFont.truetype(fonts.font_path(False), sz, index=0)

def main():
    KEYDIR.mkdir(parents=True, exist_ok=True)
    cells = {}
    for name in COMPS:
        for aspect in ("h", "v"):
            p = render_frame(name, demo(name), theme=THEME, aspect=aspect,
                             resolution="1080p", progress=0.85)
            keep = KEYDIR / f"{name}-{aspect}-1080p-t085.png"
            shutil.copyfile(p, keep)
            cells[(name, aspect)] = (Image.open(keep).convert("RGB"), keep)

    slot_w, cell_h, gap, margin = 800, 450, 24, 24
    W = margin * 2 + slot_w * 3 + gap * 2
    H = margin + 48 + 30 + cell_h + 44 + 30 + cell_h + margin
    sheet = Image.new("RGB", (W, H), (13, 13, 18))
    d = ImageDraw.Draw(sheet)
    d.text((W // 2, margin + 20), "组件库对照预览 · 上：横版 1080P · 下：竖版 1080P · 进度 t=0.85 · 主题 grid-black-ai",
           font=font(28), fill=(232, 232, 236), anchor="mm")
    labels = {"doc_split": "① 文档切分", "vector_search": "② 向量空间检索", "data_flow": "③ 数据流"}
    y1 = margin + 48 + 30 + cell_h // 2
    y2 = margin + 48 + 30 + cell_h + 44 + 30 + cell_h // 2
    for i, name in enumerate(COMPS):
        x = margin + i * (slot_w + gap)
        d.text((x + slot_w / 2, y1 - cell_h / 2 - 18), f"{labels[name]} · 横版",
               font=font(22), fill=(122, 122, 133), anchor="mm")
        d.text((x + slot_w / 2, y2 - cell_h / 2 - 18), f"{labels[name]} · 竖版",
               font=font(22), fill=(122, 122, 133), anchor="mm")
        hi = cells[(name, "h")][0].resize((slot_w, cell_h))
        vi = cells[(name, "v")][0]
        vi = vi.resize((int(vi.width / vi.height * cell_h), cell_h))
        sheet.paste(hi, (x, y1 - cell_h // 2))
        sheet.paste(vi, (x + (slot_w - vi.width) // 2, y2 - cell_h // 2))
    out = ROOT / "tmp" / "预览" / "双版三组件对照.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    print("saved", out)
    for k, (_, p) in sorted(cells.items()):
        print("keyframe:", p)

if __name__ == "__main__":
    main()
