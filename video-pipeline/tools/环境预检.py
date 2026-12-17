#!/usr/bin/env python3
# 环境预检.py - 交付前环境预检（tts/self 模式 + 可选能力项），结果逐项 PASS/FAIL/SKIP。
#
# usage: python3 环境预检.py [--mode tts|self] [--log FILE] [--tmp-dir DIR] [--skip 项1,项2]
#
# 检查项：
#   python    解释器版本（≥3.8 建议）
#   ffmpeg    命令可用 + 版本
#   ffprobe   命令可用
#   pillow    Python Pillow（中文字卡/封面用）
#   font      VP_FONT_FILE 指向的中文字体（未设=SKIP 并说明；设了但不可用=FAIL）
#   encoder   按本机可用编码器逐一试测：以 256k 导出 2s 48kHz 音频，实测 ≥250kbps/48kHz 才算过（aac_at 优先）；
#             self 模式（自录无音轨）SKIP
#   font      统一走 components/comp_lib/fonts.py：VP_FONT_FILE 优先，其次平台自动探测；缺字体明确 FAIL，仅 --skip font 可跳
#   edge_tts  仅 tts 模式：探测可 import edge_tts 的解释器（self=自录无TTS，SKIP 并写明原因）
#
# 退出码：适用项全过=0；任何 FAIL=1；SKIP 不计失败。
# 本脚本不读取、不输出任何凭证；试测临时文件只写 --tmp-dir（默认 remake/_selftest/envcheck-tmp-<pid>，结束即删）。
import sys, os, re, shutil, subprocess, uuid
from pathlib import Path

RESULTS = []

def add(kind, name, detail):
    print('[%s] %-9s %s' % (kind, name, detail), flush=True)
    RESULTS.append((kind, name, detail))

def probe_cmd(name):
    p = shutil.which(name)
    if not p:
        return None, None
    try:
        r = subprocess.run([name, '-version'], capture_output=True, text=True, timeout=30)
        first = (r.stdout or r.stderr).splitlines()[0] if (r.stdout or r.stderr).splitlines() else ''
        return p, first
    except Exception as e:
        return p, None

def find_edge_python():
    cands = ([os.environ['EDGE_TTS_PYTHON']] if os.environ.get('EDGE_TTS_PYTHON') else []) \
            + [sys.executable, 'python3', '/usr/bin/python3']
    seen = set()
    for c in cands:
        if not c or c in seen:
            continue
        seen.add(c)
        try:
            if subprocess.run([c, '-c', 'import edge_tts'], capture_output=True, timeout=30).returncode == 0:
                return c
        except Exception:
            pass
    return None

def aac_encoders():
    try:
        r = subprocess.run(['ffmpeg', '-hide_banner', '-encoders'], capture_output=True, text=True, timeout=30)
    except Exception:
        return []
    names = []
    for line in r.stdout.splitlines():
        m = re.match(r'^ [A\.| ]{6} ([a-z0-9_]+)\s', line)
        if m and m.group(1) in ('aac_at', 'aac'):
            names.append(m.group(1))
    # aac_at 优先（可真实达到 256k），原生 aac 兜底
    order = {'aac_at': 0, 'aac': 1}
    return sorted(set(names), key=lambda n: order.get(n, 9))

def trial_encode(enc, tmpdir):
    """以 256k 试测编码 2s 48kHz，返回 (实测bps, 实测Hz) 或 None。"""
    tf = os.path.join(tmpdir, 'trial_%s.m4a' % enc)
    try:
        r = subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i',
                            'aevalsrc=0.3*sin(2*PI*440*t):s=48000:d=2',
                            '-c:a', enc, '-b:a', '256k', tf],
                           capture_output=True, text=True, timeout=60)
        if r.returncode != 0 or not os.path.exists(tf):
            return None
        p = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a:0',
                            '-show_entries', 'stream=bit_rate,sample_rate', '-of', 'json', tf],
                           capture_output=True, text=True, timeout=30)
        import json
        d = json.loads(p.stdout or '{}')
        st = (d.get('streams') or [None])[0]
        if not st:
            return None
        return int(st.get('bit_rate') or 0), int(st.get('sample_rate') or 0)
    except Exception:
        return None
    finally:
        try:
            os.remove(tf)
        except OSError:
            pass

def main():
    args = sys.argv[1:]
    mode = 'tts'
    log = None
    tmpdir = None
    skip = set()
    i = 0
    while i < len(args):
        a = args[i]
        if a == '--mode':
            i += 1; mode = args[i]
        elif a == '--log':
            i += 1; log = args[i]
        elif a == '--tmp-dir':
            i += 1; tmpdir = args[i]
        elif a == '--skip':
            i += 1; skip = set(x.strip() for x in args[i].split(',') if x.strip())
        else:
            print('未知参数: %s' % a, file=sys.stderr)
            print('用法: python3 环境预检.py [--mode tts|self] [--log FILE] [--tmp-dir DIR] [--skip 项1,项2]', file=sys.stderr)
            sys.exit(2)
        i += 1
    if mode not in ('tts', 'self'):
        print('--mode 只能是 tts 或 self: %s' % mode, file=sys.stderr)
        sys.exit(2)
    # tmp-dir 只在其下新建唯一子目录（pid+uuid），绝不覆盖同名原有文件
    base = tmpdir or os.path.join(str(Path(__file__).resolve().parent.parent.parent), 'remake', '_selftest', 'envcheck-tmp')
    os.makedirs(base, exist_ok=True)
    tmpdir = os.path.join(base, 'envcheck-%d-%s' % (os.getpid(), uuid.uuid4().hex[:6]))
    os.makedirs(tmpdir)
    nfail = 0

    def run_check(name, fn):
        if name in skip:
            add('SKIP', name, '按 --skip 跳过')
            return
        try:
            fn()
        except Exception as e:
            add('FAIL', name, '检查异常: %r' % e)

    # python
    def chk_python():
        v = sys.version_info
        if (v.major, v.minor) >= (3, 8):
            add('PASS', 'python', sys.version.split()[0])
        else:
            add('FAIL', 'python', '%s 过旧（建议 ≥3.8）' % sys.version.split()[0])
    run_check('python', chk_python)

    # ffmpeg / ffprobe
    def chk_ffmpeg():
        p, v = probe_cmd('ffmpeg')
        if not p or not v:
            add('FAIL', 'ffmpeg', '不在 PATH 或无法执行')
        else:
            add('PASS', 'ffmpeg', v)
    run_check('ffmpeg', chk_ffmpeg)

    def chk_ffprobe():
        p, v = probe_cmd('ffprobe')
        if not p:
            add('FAIL', 'ffprobe', '不在 PATH')
        else:
            add('PASS', 'ffprobe', v or 'ok')
    run_check('ffprobe', chk_ffprobe)

    # pillow
    def chk_pillow():
        try:
            import PIL
            add('PASS', 'pillow', 'PIL %s' % PIL.__version__)
        except Exception:
            add('FAIL', 'pillow', '本解释器无 Pillow（中文字卡/封面用；pip3 install pillow 或换解释器）')
    run_check('pillow', chk_pillow)

    # font：统一走 components/comp_lib/fonts.py（VP_FONT_FILE 优先 + 平台自动探测），缺字体明确 FAIL
    def chk_font():
        comp_lib = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'components', 'comp_lib'))
        try:
            if comp_lib not in sys.path:
                sys.path.insert(0, comp_lib)
            import fonts
        except Exception as e:
            add('FAIL', 'font', '无法加载组件库 comp_lib/fonts.py: %r —— 无法按统一口径解析字体' % e)
            return
        try:
            fp = fonts.font_path()
            add('PASS', 'font', '%s 可加载（%s）' % (fp, 'VP_FONT_FILE=%s' % os.environ['VP_FONT_FILE']
                if os.environ.get('VP_FONT_FILE') else '自动探测'))
        except fonts.FontNotFoundError as e:
            add('FAIL', 'font', str(e))
    run_check('font', chk_font)

    # encoder 试测（self 模式：自录无音轨交付，音频编码器不检）
    def chk_encoder():
        if mode == 'self':
            add('SKIP', 'encoder', 'self 模式：自录无音轨交付，音频编码器不检')
            return
        encs = aac_encoders()
        if not encs:
            add('FAIL', 'encoder', '本机 ffmpeg 无 aac 编码器，无法满足 ≥250kbps 交付口径')
            return
        passed = False
        details = []
        for enc in encs:
            t = trial_encode(enc, tmpdir)
            if t is None:
                details.append('%s 试测失败' % enc)
                continue
            br, sr = t
            details.append('%s 实测 %dbps/%dHz' % (enc, br, sr))
            if br >= 250000 and sr == 48000:
                passed = True
                add('PASS', 'encoder', '导出口径用 -c:a %s -b:a 256k（%s）' % (enc, '; '.join(details)))
                break
        if not passed:
            add('FAIL', 'encoder', '无编码器可达实测 ≥250kbps/48kHz（%s）—— 交付口径无法满足' % '; '.join(details))
    run_check('encoder', chk_encoder)

    # edge_tts（仅 tts 模式）
    def chk_edge_tts():
        if mode == 'self':
            add('SKIP', 'edge_tts', 'self 模式：自录无 TTS，不检')
            return
        p = find_edge_python()
        if p:
            add('PASS', 'edge_tts', '解释器 %s 可 import edge_tts' % p)
        else:
            add('FAIL', 'edge_tts', '未找到可 import edge_tts 的解释器（可用 EDGE_TTS_PYTHON 指定）')
    run_check('edge_tts', chk_edge_tts)

    nfail = sum(1 for k, _, _ in RESULTS if k == 'FAIL')
    nskip = sum(1 for k, _, _ in RESULTS if k == 'SKIP')
    line = '== env-precheck(%s): %s (FAIL=%d SKIP=%d)' % (mode, 'PASS' if nfail == 0 else 'FAIL', nfail, nskip)
    print(line, flush=True)
    if log:
        with open(log, 'a', encoding='utf-8') as f:
            for k, n, d in RESULTS:
                f.write('[%s] %-9s %s\n' % (k, n, d))
            f.write(line + '\n')
    # 清理本次唯一试测子目录（放在 log 落盘之后；只删自己新建的子目录，不动 tmp-dir 下原有内容）
    shutil.rmtree(tmpdir, ignore_errors=True)
    sys.exit(0 if nfail == 0 else 1)

if __name__ == '__main__':
    main()