
import os, sys
from PIL import Image, ImageDraw, ImageFont

def _resolve_font():
    # 与预检统一口径：组件库/comp_lib/fonts.py（VP_FONT_FILE 优先，其次平台自动探测）
    lib = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '组件库', 'comp_lib'))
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

FP = _resolve_font()
def font(sz):
    return ImageFont.truetype(FP, sz, index=0)

def make_cover(src, out, title, sub, size, title_sz, sub_sz, panel_h, title_y_from_bottom, sub_y_from_bottom):
    im = Image.open(src).convert('RGB').resize(size)
    W, H = size
    ph = int(H * panel_h)
    # 底部纯色面板 + 顶部 80px 渐变过渡（吸掉原字幕区）
    panel = Image.new('RGBA', size, (0, 0, 0, 0))
    pd = ImageDraw.Draw(panel)
    y0 = H - ph
    pd.rectangle([0, y0 + 80, W, H], fill=(14, 14, 17, 242))
    for i in range(80):
        a = int(242 * i / 80)
        pd.line([(0, y0 + i), (W, y0 + i)], fill=(14, 14, 17, a))
    im = Image.alpha_composite(im.convert('RGBA'), panel).convert('RGB')
    d = ImageDraw.Draw(im, 'RGBA')
    ac = (123, 92, 255)
    # 顶部品牌胶囊
    chip = 'AI 科普 · 大模型架构'
    f0 = font(34)
    tw = d.textbbox((0, 0), chip, font=f0)[2]
    d.rounded_rectangle([60, 60, 60 + tw + 56, 132], radius=36, fill=(27, 28, 33, 235), outline=ac + (255,), width=3)
    d.text((88, 74), chip, font=f0, fill=(255, 255, 255, 255))
    # 标题（白字黑描边，居中）
    f1 = font(title_sz)
    ty = H - title_y_from_bottom
    d.text((W // 2, ty), title, font=f1, fill=(255, 255, 255, 255), anchor='mm', stroke_width=8, stroke_fill=(0, 0, 0))
    # 副题（琥珀）
    f2 = font(sub_sz)
    d.text((W // 2, H - sub_y_from_bottom), sub, font=f2, fill=(230, 173, 84, 255), anchor='mm', stroke_width=5, stroke_fill=(0, 0, 0))
    im.save(out)
    print('saved', out)

C = 'production/cover-candidates-h'
CV = 'production/cover-candidates-v'
T1 = '示例标题：一句话看懂'
T2 = '示例标题：一句话看懂这件事'
SUB = '谁在读 · 谁在写 · 谁最省'
# 横版 1920x1080：面板 45%，标题 92px，副题 50px
make_cover(C + '/frame-281.png', 'production/cover-h-a.png', T1, SUB, (1920, 1080), 92, 50, 0.45, 330, 175)
make_cover(C + '/frame-12.png',  'production/cover-h-b.png', T2, SUB, (1920, 1080), 92, 50, 0.45, 330, 175)
# 竖版 1080x1920：面板 34%，标题 64px，副题 40px
make_cover(CV + '/frame-281.png', 'production/cover-v-a.png', T1, SUB, (1080, 1920), 64, 40, 0.34, 300, 170)
make_cover(CV + '/frame-12.png',  'production/cover-v-b.png', T2, SUB, (1080, 1920), 64, 40, 0.34, 300, 170)
