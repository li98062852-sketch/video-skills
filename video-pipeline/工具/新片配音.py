#!/usr/bin/env python3
# 新片配音.py - 新片逐句配音：按 project.json 的 sentences 逐句合成（或复用已有音频），
# 实测每句时长，输出绝对逐句时间 JSON 与合成旁白音轨。
#
# usage: python3 新片配音.py <project.json|-> <work_dir> [选项]
#   --online       允许联网调用 edge-tts 合成缺失句（必须获得用户明确授权后才可加此参数）
#   --voice NAME   音色，覆盖 project.voice（默认 zh-CN-YunjianNeural）
#   --rate STR     语速，覆盖 project.rate（默认 +0%，如 +8%；参与缓存键）
#   --gap SEC      句间停顿秒，覆盖 project.gap（默认 0.25）
#   --format FMT   合成音频格式 mp3|wav，覆盖 project.format（默认 mp3；参与缓存键）
#   --out-json F   逐句时间 JSON 输出路径（默认 <work_dir>/sentences.json）
#   --out-track F  旁白音轨输出路径（默认 <work_dir>/voice_track.wav）
#
# project.json（人工输入同结构即可；"-" 从 stdin 读）：
# {
#   "voice": "zh-CN-YunjianNeural", "rate": "+0%", "gap": 0.25, "format": "mp3",
#   "sentences": [
#     {"id": "s1", "text": "第一句。"},
#     {"id": "s2", "text": "第二句。", "audio": "已有音频路径（离线模式用，相对 project.json 所在目录）"}
#   ]
# }
#
# 输出 JSON：{"voice","rate","gap","format","total","sentences":[{id,text,start,end,source:"measured"}]}
#   start/end 为实测绝对秒：句 i 的 start = 上一句 end + gap；end = start + 实测有效人声时长（去首尾静音）。
# 缓存：<work_dir>/cache/<sha1("xpdub|voice|rate|format|text")[:16]>.<ext>，键含 文本+音色+语速+格式；
#   sentence.audio 已有音频按内容处理：缓存不存在或内容（md5）变化即刷新缓存，内容不变则复用。
# 环境变量：EDGE_TTS_PYTHON 指定带 edge_tts 的解释器（默认自动探测，不写死本机路径）。
import sys, os, re, json, glob, shutil, hashlib, subprocess

VOICE_DEF = 'zh-CN-YunjianNeural'
RATE_DEF = '+0%'
GAP_DEF = 0.25
FMT_DEF = 'mp3'
TTS_TIMEOUT = 120

def die(msg):
    print('FAIL: ' + msg, file=sys.stderr)
    sys.exit(2)

def find_edge_python():
    """探测可 import edge_tts 的解释器；EDGE_TTS_PYTHON 优先，不写死本机路径。"""
    cands = []
    env = os.environ.get('EDGE_TTS_PYTHON')
    if env:
        cands.append(env)
    cands += [sys.executable, 'python3', '/usr/bin/python3']
    seen = set()
    for c in cands:
        if not c or c in seen:
            continue
        seen.add(c)
        try:
            r = subprocess.run([c, '-c', 'import edge_tts'], capture_output=True, timeout=30)
            if r.returncode == 0:
                return c
        except Exception:
            pass
    return None

def dur_of(f):
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                          '-of', 'default=nw=1:nk=1', f],
                         capture_output=True, text=True).stdout.strip()
    return float(out) if out else 0.0

def trim_span(f):
    """返回 (有效人声起点, 有效人声终点) 秒；silencedetect 去首尾静音，与旧配音脚本同口径。"""
    d = dur_of(f)
    r = subprocess.run(['ffmpeg', '-hide_banner', '-i', f, '-af',
                        'silencedetect=noise=-38dB:d=0.10', '-f', 'null', '-'],
                       capture_output=True, text=True)
    starts, ends = [], []
    for line in r.stderr.splitlines():
        m = re.search(r'silence_start: ([0-9.]+)', line)
        if m:
            starts.append(float(m.group(1)))
        m = re.search(r'silence_end: ([0-9.]+)', line)
        if m:
            ends.append(float(m.group(1)))
    s0, e0 = 0.0, d
    if starts and starts[0] < 0.06:
        s0 = ends[0] if ends else min(0.25, d / 3)
    if starts and starts[-1] > d - 0.25:
        e0 = starts[-1]
    if e0 <= s0:
        return 0.0, d
    return round(s0, 3), round(e0, 3)

def synth_text(py, text, voice, rate, fmt, out):
    """调用 edge-tts 合成一句（联网）。调用方必须已获用户授权（--online）。"""
    r = subprocess.run([py, '-m', 'edge_tts', '--voice', voice, '--rate', rate,
                        '--text', text, '--write-media', out],
                       capture_output=True, text=True, timeout=TTS_TIMEOUT)
    if r.returncode != 0 or not os.path.exists(out) or os.path.getsize(out) < 1000:
        raise RuntimeError('edge-tts 合成失败: ' + (r.stderr or r.stdout)[-300:])
    return dur_of(out)

def _md5(f):
    h = hashlib.md5()
    with open(f, 'rb') as fh:
        for chunk in iter(lambda: fh.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()

def main():
    args = sys.argv[1:]
    pos, online = [], False
    voice = rate = None
    gap = fmt = None
    out_json = out_track = None
    i = 0
    while i < len(args):
        a = args[i]
        if a == '--online':
            online = True
        elif a == '--voice':
            i += 1; voice = args[i]
        elif a == '--rate':
            i += 1; rate = args[i]
        elif a == '--gap':
            i += 1; gap = float(args[i])
        elif a == '--format':
            i += 1; fmt = args[i]
        elif a == '--out-json':
            i += 1; out_json = args[i]
        elif a == '--out-track':
            i += 1; out_track = args[i]
        else:
            pos.append(a)
        i += 1
    if len(pos) != 2:
        die('用法: python3 新片配音.py <project.json|-> <work_dir> [--online] [--voice N] [--rate R] [--gap S] [--format F] [--out-json F] [--out-track F]')
    proj_path, work = pos[0], pos[1]
    os.makedirs(work, exist_ok=True)

    if proj_path == '-':
        proj = json.load(sys.stdin)
        proj_dir = os.getcwd()
    else:
        if not os.path.isfile(proj_path):
            die('project 文件不存在: %s' % proj_path)
        proj = json.load(open(proj_path, encoding='utf-8'))
        proj_dir = os.path.dirname(os.path.abspath(proj_path))

    voice = voice or proj.get('voice') or VOICE_DEF
    rate = rate or proj.get('rate') or RATE_DEF
    fmt = (fmt or proj.get('format') or FMT_DEF).lower()
    if fmt not in ('mp3', 'wav'):
        die('format 只支持 mp3|wav: %s' % fmt)
    gap = gap if gap is not None else float(proj.get('gap', GAP_DEF))
    if gap < 0:
        die('gap 不能为负: %s' % gap)
    sents = proj.get('sentences')
    if not sents or not isinstance(sents, list):
        die('project 缺 sentences 数组（每项 {id, text[, audio]}）')
    ids = [str(s.get('id', '')) for s in sents]
    if len(set(ids)) != len(ids):
        die('sentences 的 id 有重复: %s' % ids)

    cache_dir = os.path.join(work, 'cache')
    os.makedirs(cache_dir, exist_ok=True)
    resolved = []   # (sent, path, source)
    manifest = {}
    missing = []
    for s in sents:
        sid = str(s.get('id', ''))
        text = str(s.get('text', '')).strip()
        if not text:
            die('sentence %s 缺 text' % sid)
        key = hashlib.sha1(('xpdub|%s|%s|%s|%s' % (voice, rate, fmt, text)).encode()).hexdigest()[:16]
        path = source = None
        a = s.get('audio')
        if a:
            p = a if os.path.isabs(str(a)) else os.path.join(proj_dir, str(a))
            if not os.path.isfile(p):
                die('sentence %s 的 audio 不存在: %s' % (sid, p))
            ext = os.path.splitext(p)[1] or ('.' + fmt)
            dst = os.path.join(cache_dir, key + ext)
            if not os.path.exists(dst) or _md5(p) != _md5(dst):
                shutil.copy2(p, dst)   # 已有音频按内容处理：内容变了即刷新缓存
            path, source = p, 'audio'
        else:
            g = sorted(glob.glob(os.path.join(cache_dir, key + '.*')))
            if g:
                path, source = g[0], 'cache'
            elif online:
                py = find_edge_python()
                if not py:
                    die('未找到可 import edge_tts 的解释器（可用 EDGE_TTS_PYTHON 指定）')
                out = os.path.join(cache_dir, key + '.' + fmt)
                synth_text(py, text, voice, rate, fmt, out)
                path, source = out, 'tts'
            else:
                missing.append((sid, text, key))
                continue
        resolved.append((s, path, source))
        manifest[sid] = {'key': key, 'source': source}
        print('[%s] %s -> %s' % (source, sid, os.path.basename(path)), flush=True)

    if missing:
        print('缺失 %d 句音频：' % len(missing), flush=True)
        for sid, text, key in missing:
            print('  missing: id=%s text=%s key=%s' % (sid, text[:30], key), flush=True)
        die('离线模式缺音频 —— 加 --online 授权联网 TTS，或为这些句提供 audio / 预置缓存')

    sent_out = []
    clips = []
    cursor = 0.0
    for s, p, src in resolved:
        d = dur_of(p)
        s0, e0 = trim_span(p)
        voiced = (e0 - s0) if e0 > s0 else d
        start = round(cursor, 3)
        end = round(cursor + voiced, 3)
        cursor = end + gap
        sent_out.append({'id': str(s.get('id', '')), 'text': str(s.get('text', '')),
                         'start': start, 'end': end, 'source': 'measured'})
        clips.append((p, s0, e0, start))
        print('measured %s %.3f-%.3f (voiced %.3f)' % (s.get('id'), start, end, voiced), flush=True)
    total = sent_out[-1]['end']

    inputs, filters, labels = [], [], []
    for j, (p, s0, e0, start) in enumerate(clips):
        inputs += ['-i', p]
        ms = int(start * 1000)
        chain = '[%d:a]atrim=start=%.3f:end=%.3f,aresample=48000,pan=stereo|c0=c0|c1=c0,adelay=%d|%d[a%d]' % (j, s0, e0, ms, ms, j)
        filters.append(chain)
        labels.append('[a%d]' % j)
    mix = ''.join(labels) + 'amix=inputs=%d:normalize=0,apad,atrim=0:%.3f[vo]' % (len(clips), total)
    out_track = out_track or os.path.join(work, 'voice_track.wav')
    out_json = out_json or os.path.join(work, 'sentences.json')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', *inputs, '-filter_complex',
                    ';'.join(filters) + ';' + mix, '-map', '[vo]', out_track], check=True)
    result = {'voice': voice, 'rate': rate, 'gap': gap, 'format': fmt, 'total': total,
              'sentences': sent_out}
    with open(out_json, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    with open(os.path.join(work, 'cache-manifest.json'), 'w', encoding='utf-8') as f:
        json.dump({'voice': voice, 'rate': rate, 'format': fmt, 'items': manifest}, f,
                  ensure_ascii=False, indent=1)
    print('XPDUB_DONE %s | %s' % (out_json, out_track), flush=True)

if __name__ == '__main__':
    main()