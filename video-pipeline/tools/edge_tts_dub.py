#!/usr/bin/env python3
# edge_tts_dub.py - 旧片重配：用 edge-tts 音色按 SRT 时间轴重配旁白。
# usage: python3 edge_tts_dub.py <srt> <work_dir> <out_mp4> <total_seconds> <src_mp4> [voice] [--online]
# 环境变量：EDGE_TTS_PYTHON 指定带 edge_tts 的解释器（默认自动探测，不写死本机路径）。
# v3.1 行为：
#   - 限速超限（有效人声/可用窗口 > 1.75x）明确失败，不再默默压到 1.75x；
#     work_dir 里已有同名缓存音频时离线复用；缺缓存时必须显式加 --online 才会联网合成。
#   - 导出编码：有 aac_at 用 aac_at/256k，否则回退原生 aac 双声道 320k；
#     导出后 ffprobe 实测 aac ≥250kbps / 48kHz，不达标即失败。
import sys, os, re, json, hashlib, subprocess

VOICE = 'zh-CN-YunjianNeural'
GAP = 0.06
MAXTEMPO = 1.75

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

def key_of(text):
    return hashlib.sha1(('edgetts|%s|%s' % (VOICE, text)).encode()).hexdigest()[:16]

def parse_srt(path):
    raw = open(path, encoding='utf-8').read().replace('\r', '')
    blocks = [b.strip() for b in re.split(r'\n\n+', raw) if b.strip()]
    cues = []
    for b in blocks:
        lines = b.split('\n')
        idx = int(lines[0].strip())
        m = re.match(r'(\d\d):(\d\d):(\d\d),(\d\d\d) --> (\d\d):(\d\d):(\d\d),(\d\d\d)', lines[1].strip())
        st = int(m.group(1))*3600 + int(m.group(2))*60 + int(m.group(3)) + int(m.group(4))/1000.0
        en = int(m.group(5))*3600 + int(m.group(6))*60 + int(m.group(7)) + int(m.group(8))/1000.0
        txt = ' '.join(lines[2:]).strip()
        cues.append({'i': idx, 'start': st, 'end': en, 'text': txt})
    return cues

def dur_of(f):
    out = subprocess.run(['ffprobe','-v','error','-show_entries','format=duration','-of','default=nw=1:nk=1', f],
                         capture_output=True, text=True).stdout.strip()
    return float(out) if out else 0.0

def trim_span(f):
    d = dur_of(f)
    r = subprocess.run(['ffmpeg','-hide_banner','-i', f, '-af','silencedetect=noise=-38dB:d=0.10','-f','null','-'],
                       capture_output=True, text=True)
    starts, ends = [], []
    for line in r.stderr.splitlines():
        m = re.search(r'silence_start: ([0-9.]+)', line)
        if m: starts.append(float(m.group(1)))
        m = re.search(r'silence_end: ([0-9.]+)', line)
        if m: ends.append(float(m.group(1)))
    s0, e0 = 0.0, d
    if starts and starts[0] < 0.06:
        s0 = ends[0] if ends else min(0.25, d/3)
    if starts and starts[-1] > d - 0.25:
        e0 = starts[-1]
    if e0 <= s0:
        return 0.0, d
    return round(s0, 3), round(e0, 3)

def synth(text, out_mp3):
    py = find_edge_python()
    if not py:
        raise RuntimeError('未找到可 import edge_tts 的解释器（可用 EDGE_TTS_PYTHON 指定）')
    r = subprocess.run([py,'-m','edge_tts','--voice', VOICE, '--text', text, '--write-media', out_mp3],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0 or not os.path.exists(out_mp3) or os.path.getsize(out_mp3) < 1000:
        raise RuntimeError('edge-tts failed: ' + (r.stderr or r.stdout)[-300:])
    return dur_of(out_mp3)

def aac_encoder_args(available=None):
    """导出音频编码器：探测到 aac_at 用 ('aac_at','256k')，否则原生 aac 双声道 ('aac','320k')。

    available=None 时现场跑 ffmpeg -encoders 探测；传非 None 字符串可跳过探测（便于测试）。"""
    if available is None:
        r = subprocess.run(['ffmpeg', '-hide_banner', '-encoders'], capture_output=True, text=True)
        available = r.stdout if r.returncode == 0 else ''
    if available and re.search(r'^ [A\.| ]{6} aac_at\s', available, re.M):
        return ('aac_at', '256k')
    return ('aac', '320k')

def check_audio(out_mp4):
    """导出后实测：aac 且 ≥250kbps / 48kHz，不达标即失败（不降低口径）。"""
    p = subprocess.run(['ffprobe','-v','error','-select_streams','a:0',
                        '-show_entries','stream=codec_name,sample_rate,bit_rate','-of','json', out_mp4],
                       capture_output=True, text=True)
    import json as _json
    d = _json.loads(p.stdout or '{}')
    a = (d.get('streams') or [None])[0]
    if not a:
        raise RuntimeError('导出后未探测到音轨: %s' % out_mp4)
    br = int(a.get('bit_rate') or 0); sr = int(a.get('sample_rate') or 0)
    if a.get('codec_name') != 'aac' or br < 250000 or sr != 48000:
        raise RuntimeError('导出音频实测不达标: codec=%s bitrate=%d sample_rate=%d（需 aac ≥250kbps / 48kHz）' %
                           (a.get('codec_name'), br, sr))
    print('AUDIO_OK aac %dbps %sHz（实测 ≥250k/48kHz）' % (br, a.get('sample_rate')), flush=True)

def main():
    global VOICE
    online = '--online' in sys.argv[1:]
    pos = [a for a in sys.argv[1:] if a != '--online']
    if len(pos) < 5:
        raise RuntimeError('usage: edge_tts_dub.py <srt> <work_dir> <out_mp4> <total_seconds> <src_mp4> [voice] [--online]')
    srt, work, out_mp4, total, src = pos[0], pos[1], pos[2], float(pos[3]), pos[4]
    if len(pos) > 5: VOICE = pos[5]
    os.makedirs(work, exist_ok=True)
    cues = parse_srt(srt)
    metas = []
    for i, c in enumerate(cues):
        k = key_of(c['text'])
        mp3 = os.path.join(work, k + '.mp3')
        if os.path.exists(mp3) and os.path.getsize(mp3) > 1000:
            d = dur_of(mp3)
        elif online:
            d = synth(c['text'], mp3)
        else:
            raise RuntimeError('cue %d 缺本地缓存音频（%s）且未加 --online —— 缓存命中才可离线复用；'
                               '需显式授权联网合成时加 --online，或预先备好缓存' % (c['i'], mp3))
        s0, e0 = trim_span(mp3)
        voiced = e0 - s0
        nxt = cues[i+1]['start'] if i + 1 < len(cues) else total
        allowed = max(0.6, nxt - c['start'] - GAP)
        need = voiced / allowed
        if need > MAXTEMPO + 1e-6:
            raise RuntimeError('cue %d 限速超限：有效人声 %.3fs > 可用窗口 %.3fs，需 %.2fx 加速 > 上限 %.2fx —— 请改稿或调整时长，本工具不会默默压到上限' %
                               (c['i'], voiced, allowed, need, MAXTEMPO))
        tempo = 1.0 if need <= 1.005 else need
        metas.append({'i': c['i'], 'start': c['start'], 'end': c['end'], 'text': c['text'],
                      'key': k, 'wav': mp3, 'sec': round(d, 3), 'trim_in': s0, 'trim_out': round(d - e0, 3),
                      'voiced': round(voiced, 3), 'allowed': round(allowed, 3),
                      'win': round(c['end'] - c['start'], 3), 'tempo': round(tempo, 3), 'need': round(need,3)})
        print('cue %3d start %6.2f win %5.2f voiced %5.2f tempo %.2f | %s' % (c['i'], c['start'], c['end']-c['start'], voiced, tempo, c['text'][:24]), flush=True)
    json.dump({'voice': VOICE, 'metas': metas}, open(os.path.join(work, 'meta.json'), 'w'), ensure_ascii=False, indent=1)

    inputs, filters, labels = [], [], []
    for j, m in enumerate(metas):
        inputs += ['-i', m['wav']]
        chain = '[%d:a]' % j
        chain += 'atrim=start=%.3f:end=%.3f,' % (m['trim_in'], m['sec'] - m['trim_out'])
        if m['tempo'] > 1.005:
            chain += 'atempo=%.4f,' % m['tempo']
        chain += 'atrim=start=0:end=%.3f,' % m['allowed']
        chain += 'aresample=48000,pan=stereo|c0=c0|c1=c0,adelay=%d|%d[a%d]' % (int(m['start']*1000), int(m['start']*1000), j)
        filters.append(chain)
        labels.append('[a%d]' % j)
    mix = ''.join(labels) + 'amix=inputs=%d:normalize=0,apad,atrim=0:%.2f[vo]' % (len(metas), total)
    voice_wav = os.path.join(work, 'voice_track_' + VOICE + '.wav')
    subprocess.run(['ffmpeg','-y', *inputs, '-filter_complex', ';'.join(filters) + ';' + mix, '-map','[vo]', voice_wav], check=True)

    enc, br = aac_encoder_args()
    subprocess.run(['ffmpeg','-y','-i', src, '-i', voice_wav, '-map','0:v','-map','1:a',
                    '-c:v','copy','-af','loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,apad',
                    '-c:a',enc,'-b:a',br,'-movflags','+faststart','-t','%.2f' % total, out_mp4], check=True)
    check_audio(out_mp4)
    print('EDGE_DUB_DONE', out_mp4, flush=True)

if __name__ == '__main__':
    try:
        main()
    except RuntimeError as e:
        print('FAIL: %s' % e, file=sys.stderr)
        sys.exit(2)