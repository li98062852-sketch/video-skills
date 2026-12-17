#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_covers.py — 把成片帧裁成封面：底部半透明面板 + 标题 + 副题。

通用方法，不含任何固定题材用例；输入输出与文案全部由命令行给出。
用法：
  python3 tools/make_covers.py --src <帧图> --out <封面.png> --title "<标题>" [选项]
  python3 tools/make_covers.py --src a.png --out cover-a.png --title "标题" --sub "副题" --size 1920x1080

字体与预检统一口径：components/comp_lib/fonts.py（VP_FONT_FILE 优先，其次平台自动探测）。
"""
import argparse, os, sys
from PIL import Image, ImageDraw, ImageFont


def _resolve_font():
    # 与预检统一口径：components/comp_lib/fonts.py（VP_FONT_FILE 优先，其次平台自动探测）
    lib = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'components', 'comp_lib'))
    if os.path.isdir(lib):
        sys.path.insert(0, lib)
        try:
            import fonts
            return fonts.font_path()
        except Exception as e:
            sys.exit('字体解析失败（组件库 comp_lib/fonts.py）：%r —— 可设 VP_FONT_FILE 指定 .ttf/.ttc/.otf' % e)
    fp = os.environ.get('VP_FONT_FILE', '')
    if not fp or not os.path.isfile(fp):
        sys.exit('需要中文字体：设 VP_FONT_FILE 指向 .ttf/.ttc/.otf，或保证组件库 comp_lib/fonts.py 可自动探测（当前: %r）' % fp)
    return fp


def make_cover(src, out, title, sub, size, title_sz, sub_sz, panel_h, title_y_from_bottom,
               sub_y_from_bottom, chip=None, panel_rgb=(14, 14, 17), accent=(123, 92, 255)):
    FP = _resolve_font()
    def font(sz):
        return ImageFont.truetype(FP, sz, index=0)
    im = Image.open(src).convert('RGB').resize(size)
    W, H = size
    ph = int(H * panel_h)
    # 底部纯色面板 + 顶部 80px 渐变过渡（吸掉原字幕区）
    panel = Image.new('RGBA', size, (0, 0, 0, 0))
    pd = ImageDraw.Draw(panel)
    y0 = H - ph
    grad = min(80, max(0, ph - 1))
    pd.rectangle([0, y0 + grad, W, H], fill=panel_rgb + (242,))
    for i in range(grad):
        a = int(242 * i / grad) if grad else 0
        pd.line([(0, y0 + i), (W, y0 + i)], fill=panel_rgb + (a,))
    im = Image.alpha_composite(im.convert('RGBA'), panel).convert('RGB')
    d = ImageDraw.Draw(im, 'RGBA')
    ac = accent
    if chip:
        # 顶部品牌胶囊（可选，文案由命令行给出）
        f0 = font(max(20, int(H * 0.032)))
        tw = d.textbbox((0, 0), chip, font=f0)[2]
        d.rounded_rectangle([60, 60, 60 + tw + 56, 132], radius=36,
                            fill=(27, 28, 33, 235), outline=ac + (255,), width=3)
        d.text((88, 74), chip, font=f0, fill=(255, 255, 255, 255))
    f1 = font(title_sz)
    d.text((W // 2, H - title_y_from_bottom), title, font=f1,
           fill=(255, 255, 255, 255), anchor='mm', stroke_width=8, stroke_fill=(0, 0, 0))
    if sub:
        f2 = font(sub_sz)
        d.text((W // 2, H - sub_y_from_bottom), sub, font=f2,
               fill=(230, 173, 84, 255), anchor='mm', stroke_width=5, stroke_fill=(0, 0, 0))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    im.save(out)
    print('saved', out)


def parse_size(text):
    for sep in ('x', 'X'):
        if sep in text:
            w, h = text.split(sep, 1)
            return int(w), int(h)
    raise argparse.ArgumentTypeError('--size 需为 WxH，例如 1920x1080')


def main():
    ap = argparse.ArgumentParser(description='成片帧 -> 封面图（底部面板 + 标题 + 副题）')
    ap.add_argument('--src', required=True, help='输入帧图（png/jpg）')
    ap.add_argument('--out', required=True, help='输出封面 png')
    ap.add_argument('--title', required=True, help='主标题')
    ap.add_argument('--sub', default=None, help='副题（可省略）')
    ap.add_argument('--chip', default=None, help='顶部品牌胶囊文案（可省略，如 "频道名 · 栏目"）')
    ap.add_argument('--size', type=parse_size, default=parse_size('1920x1080'), help='画布 WxH，默认 1920x1080')
    ap.add_argument('--title-size', type=int, default=None, help='标题字号，默认按画布高 8.5%%')
    ap.add_argument('--sub-size', type=int, default=None, help='副题字号，默认按画布高 4.6%%')
    ap.add_argument('--panel', type=float, default=0.45, help='底部面板占画布高比例，默认 0.45（竖版建议 0.34）')
    ap.add_argument('--title-y', type=int, default=None, help='标题基线距底边像素（默认按高 30%%）')
    ap.add_argument('--sub-y', type=int, default=None, help='副题基线距底边像素（默认按高 16%%）')
    args = ap.parse_args()
    W, H = args.size
    portrait = H > W
    title_sz = args.title_size or int(H * 0.085)
    sub_sz = args.sub_size or int(H * 0.046)
    title_y = args.title_y if args.title_y is not None else int(H * (0.30 if portrait else 0.305))
    sub_y = args.sub_y if args.sub_y is not None else int(H * 0.16)
    make_cover(args.src, args.out, args.title, args.sub, (W, H), title_sz, sub_sz,
               args.panel, title_y, sub_y, chip=args.chip)


if __name__ == '__main__':
    main()
