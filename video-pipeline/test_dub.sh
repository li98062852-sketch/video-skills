#!/usr/bin/env bash
# test_dub.sh - 配音与预检工具离线回归测试（本地合成小样，不联网、不动 product）
# usage: bash test_dub.sh
# 覆盖：新片配音（离线已有音频 / 缓存命中 / 改句 / 缺音频失败 / 已有音频内容更新刷新缓存）、
#       环境预检（tts/self/坏字体/字体自动探测/self 跳过编码器）、
#       旧片重配（限速超限明确失败 / 成功路径 AAC 实测达标 / 缺 GPT_SOVITS_CONFIG 提示 /
#       缺缓存无 --online 拒绝 / aac_encoder_args 回退单测）。
# 每次运行使用唯一工作目录 dub-test-tmp/run-<时间戳>；全部通过后自动删除，失败时保留供排查。
set -u
command -v ffmpeg >/dev/null || { echo "需要 ffmpeg/ffprobe/python3 在 PATH"; exit 2; }
DIR="$(cd "$(dirname "$0")" && pwd)"
T="$DIR/tools"
W="$DIR/dub-test-tmp/run-$(date +%s)-$$"
mkdir -p "$W"
cd "$W"
PY=python3
pass=0; failc=0
ok(){ printf '  [OK]   %s\n' "$1"; pass=$((pass+1)); }
bad(){ printf '  [BAD]  %s\n' "$1"; failc=$((failc+1)); }

echo "== 工作目录: $W"
echo "== 合成离线素材 =="
ffmpeg -y -v error -f lavfi -i 'aevalsrc=0.3*sin(2*PI*440*t):s=48000:d=1.0,aformat=sample_fmts=fltp:channel_layouts=stereo' a1.wav
ffmpeg -y -v error -f lavfi -i 'aevalsrc=0.3*sin(2*PI*550*t):s=48000:d=1.0,aformat=sample_fmts=fltp:channel_layouts=stereo' a2.wav
ffmpeg -y -v error -f lavfi -i 'aevalsrc=0.3*sin(2*PI*660*t):s=48000:d=1.0,aformat=sample_fmts=fltp:channel_layouts=stereo' a3.wav
ffmpeg -y -v error -f lavfi -i 'aevalsrc=0.3*sin(2*PI*770*t):s=48000:d=1.0,aformat=sample_fmts=fltp:channel_layouts=stereo' a4.wav
ffmpeg -y -v error -f lavfi -i 'aevalsrc=0.3*sin(2*PI*440*t):s=48000:d=3.0' -c:a libmp3lame -b:a 128k long.mp3
ffmpeg -y -v error -f lavfi -i 'aevalsrc=0.3*sin(2*PI*550*t):s=48000:d=1.0' -c:a libmp3lame -b:a 128k fit1.mp3
ffmpeg -y -v error -f lavfi -i 'aevalsrc=0.3*sin(2*PI*660*t):s=48000:d=1.0' -c:a libmp3lame -b:a 128k fit2.mp3
ffmpeg -y -v error -f lavfi -i 'aevalsrc=0.3*sin(2*PI*440*t):s=48000:d=3.0' long.wav
ffmpeg -y -v error -f lavfi -i 'aevalsrc=0.3*sin(2*PI*550*t):s=48000:d=1.0' fit1.wav
ffmpeg -y -v error -f lavfi -i 'aevalsrc=0.3*sin(2*PI*660*t):s=48000:d=1.0' fit2.wav
ffmpeg -y -v error -f lavfi -i 'color=c=0x336699:s=320x180:r=30:d=4' -vf 'format=yuv420p,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709' -c:v libx264 -preset ultrafast -crf 28 -movflags +faststart src.mp4

# SRT（旧片重配用；两 cue，cue1 窗口 0-1.44s，cue2 窗口 1.5-3.0s）
cat > dub.srt <<'SRT'
1
00:00:00,000 --> 00:00:01,200
这是第一句旁白。

2
00:00:01,500 --> 00:00:03,000
这是第二句旁白。
SRT

echo "== T1 新片配音：离线已有音频，实测逐句时间 =="
cat > p1.json <<'J1'
{"voice":"zh-CN-YunjianNeural","rate":"+0%","gap":0.25,"format":"mp3",
 "sentences":[{"id":"s1","text":"第一句测试。","audio":"a1.wav"},
              {"id":"s2","text":"第二句测试。","audio":"a2.wav"},
              {"id":"s3","text":"第三句测试。","audio":"a3.wav"}]}
J1
if $PY "$T/新片配音.py" p1.json w1 >t1.log 2>&1; then
  ok "T1 运行退出0"
else
  bad "T1 运行失败"; cat t1.log
fi
J=$($PY - <<'PYC1'
import json
d=json.load(open("w1/sentences.json"))
s=d["sentences"]
assert len(s)==3, s
assert all(x["source"]=="measured" for x in s), s
assert abs(s[0]["start"]-0)<0.02 and abs(s[0]["end"]-1.0)<0.05, s[0]
assert abs(s[1]["start"]-(s[0]["end"]+0.25))<0.02, s[1]
assert abs(s[2]["start"]-(s[1]["end"]+0.25))<0.02, s[2]
assert abs(d["total"]-s[2]["end"])<0.001
print("JSONOK")
PYC1
)
[ "$J" = "JSONOK" ] && ok "T1 JSON 实测时间与顺序正确" || { bad "T1 JSON 校验: $J"; }
cp w1/sentences.json run1.json
SR=$($PY - <<'PYC2'
import subprocess,json
p=subprocess.run(["ffprobe","-v","error","-select_streams","a:0","-show_entries","stream=sample_rate,channels","-of","json","w1/voice_track.wav"],capture_output=True,text=True)
st=json.loads(p.stdout)["streams"][0]
assert st["sample_rate"]=="48000" and st["channels"]==2, st
print("TRKOK")
PYC2
)
[ "$SR" = "TRKOK" ] && ok "T1 音轨 48kHz 立体声" || bad "T1 音轨: $SR"

echo "== T2 缓存命中：去掉 audio 字段复跑，全部走缓存 =="
cat > p2.json <<'J2'
{"voice":"zh-CN-YunjianNeural","rate":"+0%","gap":0.25,"format":"mp3",
 "sentences":[{"id":"s1","text":"第一句测试。"},
              {"id":"s2","text":"第二句测试。"},
              {"id":"s3","text":"第三句测试。"}]}
J2
if $PY "$T/新片配音.py" p2.json w1 >t2.log 2>&1; then
  H=$($PY - <<'PYC3'
import json
m=json.load(open("w1/cache-manifest.json"))["items"]
assert all(v["source"]=="cache" for v in m.values()), m
assert len(m)==3
print("CACHEOK")
PYC3
)
  [ "$H" = "CACHEOK" ] && ok "T2 三句全部缓存命中" || bad "T2 缓存来源: $H"
  SAME=$($PY - <<'PYC4'
import json
a=json.load(open("run1.json"))["sentences"]
b=json.load(open("w1/sentences.json"))["sentences"]
assert a==b, (a,b)
print("SAMEOK")
PYC4
)
  [ "$SAME" = "SAMEOK" ] && ok "T2 缓存复跑逐句时间一致" || bad "T2 时间不一致: $SAME"
else
  bad "T2 运行失败"; cat t2.log
fi

echo "== T3 改句：换键 → 离线缺音频失败 → 补 audio 后成功 =="
cat > p3.json <<'J3'
{"voice":"zh-CN-YunjianNeural","rate":"+0%","gap":0.25,"format":"mp3",
 "sentences":[{"id":"s1","text":"第一句测试。"},
              {"id":"s2","text":"改过的第二句。"},
              {"id":"s3","text":"第三句测试。"}]}
J3
$PY "$T/新片配音.py" p3.json w1 >t3.log 2>&1
[ $? -ne 0 ] && grep -q "missing: id=s2" t3.log && ok "T3a 改句离线缺失明确列出 s2" || bad "T3a 应失败并列出 s2"
cat > p3b.json <<'J3B'
{"voice":"zh-CN-YunjianNeural","rate":"+0%","gap":0.25,"format":"mp3",
 "sentences":[{"id":"s1","text":"第一句测试。"},
              {"id":"s2","text":"改过的第二句。","audio":"a4.wav"},
              {"id":"s3","text":"第三句测试。"}]}
J3B
if $PY "$T/新片配音.py" p3b.json w1 >t3b.log 2>&1; then
  M=$($PY - <<'PYC5'
import json
m=json.load(open("w1/cache-manifest.json"))["items"]
assert m["s1"]["source"]=="cache" and m["s3"]["source"]=="cache" and m["s2"]["source"]=="audio", m
print("MIXOK")
PYC5
)
  [ "$M" = "MIXOK" ] && ok "T3b s1/s3 缓存命中、s2 用新音频" || bad "T3b 来源: $M"
else
  bad "T3b 运行失败"; cat t3b.log
fi

echo "== T4 缺能力/缺音频：离线无音频明确失败 =="
cat > p4.json <<'J4'
{"sentences":[{"id":"s1","text":"没有任何音频的句子。"}]}
J4
$PY "$T/新片配音.py" p4.json w4 >/dev/null 2>t4.log
[ $? -ne 0 ] && grep -q -- "--online" t4.log && ok "T4 缺音频失败并提示 --online 授权" || bad "T4 应失败并提示 --online"

echo "== T5-T7 环境预检 =="
SYS_PY="$(command -v python3 || true)"
[ -n "$SYS_PY" ] || SYS_PY=/usr/bin/python3
if $SYS_PY "$T/环境预检.py" --mode tts --tmp-dir "$W/envtmp" >t5.log 2>&1; then
  grep -q "\[PASS\] encoder" t5.log && grep -q "\[PASS\] edge_tts" t5.log \
    && ok "T5 预检 tts 全过（含编码器试测与 edge_tts）" || bad "T5 缺关键 PASS: $(cat t5.log)"
  grep -q "\[PASS\] font" t5.log \
    && ok "T5b font 组件库自动探测 PASS（VP_FONT_FILE 未设）" || bad "T5b font 未自动探测通过: $(cat t5.log)"
else
  bad "T5 预检 tts 失败"; cat t5.log
fi
if $SYS_PY "$T/环境预检.py" --mode self --tmp-dir "$W/envtmp" >t6.log 2>&1; then
  grep -q "\[SKIP\] edge_tts" t6.log && grep -q "\[SKIP\] encoder" t6.log \
    && ok "T6 预检 self 过（edge_tts/encoder 均 SKIP）" || bad "T6 self 未 SKIP edge_tts/encoder: $(cat t6.log)"
else
  bad "T6 预检 self 失败"; cat t6.log
fi
VP_FONT_FILE=/nonexistent.ttf $SYS_PY "$T/环境预检.py" --mode self --tmp-dir "$W/envtmp" >t7.log 2>&1
[ $? -ne 0 ] && grep -q "\[FAIL\] font" t7.log && ok "T7 坏字体路径 FAIL" || bad "T7 应 FAIL font"

echo "== T8 旧片重配(edge_tts)：限速超限明确失败 =="
K1=$($PY -c "import hashlib;print(hashlib.sha1('edgetts|zh-CN-YunjianNeural|这是第一句旁白。'.encode()).hexdigest()[:16])")
K2=$($PY -c "import hashlib;print(hashlib.sha1('edgetts|zh-CN-YunjianNeural|这是第二句旁白。'.encode()).hexdigest()[:16])")
mkdir -p w5 && cp long.mp3 "w5/$K1.mp3" && cp fit2.mp3 "w5/$K2.mp3"
$PY "$T/edge_tts_dub.py" dub.srt w5 out5.mp4 4 src.mp4 >/dev/null 2>t8.log
[ $? -ne 0 ] && grep -q "限速超限" t8.log && grep -q "1.75" t8.log \
  && ok "T8 超限失败并报倍数上限" || bad "T8 应限速超限失败: $(cat t8.log)"

echo "== T9 旧片重配(edge_tts)：成功路径 + AAC 实测达标 =="
mkdir -p w6 && cp fit1.mp3 "w6/$K1.mp3" && cp fit2.mp3 "w6/$K2.mp3"
if $PY "$T/edge_tts_dub.py" dub.srt w6 out6.mp4 4 src.mp4 >t9.log 2>&1; then
  grep -q "AUDIO_OK aac" t9.log && ok "T9a 导出实测 AAC >=250k/48kHz" || bad "T9a 无 AUDIO_OK: $(cat t9.log)"
  BR=$($PY - <<'PYC6'
import subprocess,json
p=subprocess.run(["ffprobe","-v","error","-select_streams","a:0","-show_entries","stream=codec_name,bit_rate,sample_rate","-of","json","out6.mp4"],capture_output=True,text=True)
st=json.loads(p.stdout)["streams"][0]
assert st["codec_name"]=="aac" and int(st["bit_rate"])>=250000 and st["sample_rate"]=="48000", st
print("BROK")
PYC6
)
  [ "$BR" = "BROK" ] && ok "T9b 独立复验码率 >=250k/48kHz" || bad "T9b: $BR"
  if bash "$DIR/verify.sh" out6.mp4 4 "" 320x180 tts >/dev/null 2>&1; then
    ok "T9c verify.sh 严格口径全过（tts 模式）"
  else
    bad "T9c verify.sh 未过"; bash "$DIR/verify.sh" out6.mp4 4 "" 320x180 tts | tail -20
  fi
else
  bad "T9 运行失败"; cat t9.log
fi

echo "== T10-T12 旧片重配(voice_clone) =="
cat > sovits.json <<'CFG'
{"speed":1.0,"temperature":1.0,"topP":0.9,"main":{"path":"ref.wav","prompt":"参考文本"}}
CFG
CK1=$($PY -c "import hashlib;print(hashlib.sha1('srtsync|1.0|1.0|0.9|这是第一句旁白。'.encode()).hexdigest()[:16])")
CK2=$($PY -c "import hashlib;print(hashlib.sha1('srtsync|1.0|1.0|0.9|这是第二句旁白。'.encode()).hexdigest()[:16])")
mkdir -p w7 && cp fit1.wav "w7/$CK1.wav" && cp fit2.wav "w7/$CK2.wav"
if GPT_SOVITS_CONFIG="$W/sovits.json" $PY "$T/voice_clone_srt.py" dub.srt w7 out7.mp4 4 src.mp4 >t10.log 2>&1; then
  grep -q "AUDIO_OK aac" t10.log && ok "T10 全缓存离线成功 + AAC 实测达标" || bad "T10 无 AUDIO_OK: $(cat t10.log)"
else
  bad "T10 运行失败"; cat t10.log
fi
mkdir -p w8 && cp long.wav "w8/$CK1.wav" && cp fit2.wav "w8/$CK2.wav"
GPT_SOVITS_CONFIG="$W/sovits.json" $PY "$T/voice_clone_srt.py" dub.srt w8 out8.mp4 4 src.mp4 >/dev/null 2>t11.log
[ $? -ne 0 ] && grep -q "限速超限" t11.log && ok "T11 voice_clone 超限明确失败" || bad "T11 应限速超限失败"
(unset GPT_SOVITS_CONFIG; $PY "$T/voice_clone_srt.py" dub.srt w9 out9.mp4 4 src.mp4 >/dev/null 2>t12.log)
[ $? -ne 0 ] && grep -q "GPT_SOVITS_CONFIG" t12.log && ok "T12 缺配置提示环境变量（不写死路径）" || bad "T12 应提示 GPT_SOVITS_CONFIG"

echo "== T13-T16 v3.1 补漏回归 =="
echo "== T13 旧片(edge_tts)：缺缓存且无 --online 明确拒绝 =="
mkdir -p w10
$PY "$T/edge_tts_dub.py" dub.srt w10 out10.mp4 4 src.mp4 >/dev/null 2>t13.log
[ $? -ne 0 ] && grep -q -- "--online" t13.log && ok "T13 缺缓存无 --online 拒绝" || bad "T13 应拒绝并提示 --online: $(cat t13.log)"

echo "== T14 旧片(voice_clone)：配置齐但缺缓存且无 --online 明确拒绝 =="
mkdir -p w11
GPT_SOVITS_CONFIG="$W/sovits.json" $PY "$T/voice_clone_srt.py" dub.srt w11 out11.mp4 4 src.mp4 >/dev/null 2>t14.log
[ $? -ne 0 ] && grep -q -- "--online" t14.log && ok "T14 缺缓存无 --online 拒绝" || bad "T14 应拒绝并提示 --online: $(cat t14.log)"

echo "== T15 新片配音：已有音频内容更新 -> 按内容刷新缓存 =="
S2KEY=$($PY -c "import hashlib;print(hashlib.sha1('xpdub|zh-CN-YunjianNeural|+0%|mp3|改过的第二句。'.encode()).hexdigest()[:16])")
OLDMD5=$(md5 -q "w1/cache/$S2KEY.wav")
ffmpeg -y -v error -f lavfi -i 'aevalsrc=0.3*sin(2*PI*880*t):s=48000:d=1.0,aformat=sample_fmts=fltp:channel_layouts=stereo' a4.wav
$PY "$T/新片配音.py" p3b.json w1 >/dev/null 2>t15a.log
NEWMD5=$(md5 -q "w1/cache/$S2KEY.wav")
[ -n "$OLDMD5" ] && [ "$OLDMD5" != "$NEWMD5" ] && ok "T15 已有音频内容变化缓存被刷新" || bad "T15 缓存未随内容更新 ($OLDMD5 -> $NEWMD5)"

echo "== T16 aac_encoder_args：无 aac_at 回退原生 aac 320k =="
ENC=$($PY - "$T/edge_tts_dub.py" <<'PYC7'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("dub", sys.argv[1])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
assert m.aac_encoder_args("") == ("aac", "320k"), m.aac_encoder_args("")
e = m.aac_encoder_args()
assert e in (("aac_at", "256k"), ("aac", "320k")), e
print("ENC", *e)
PYC7
)
case "$ENC" in
  "ENC aac_at 256k") ok "T16 探测 aac_at -> 256k，无 aac_at 场景回退 320k（断言已过）";;
  "ENC aac 320k")    ok "T16 本机无 aac_at，回退原生 aac 320k";;
  *) bad "T16 编码器探测异常: $ENC";;
esac

echo "== result: $pass OK, $failc BAD =="
if [ "$failc" -eq 0 ]; then cd / && rm -rf "$W"; echo "（工作目录已清理）"; exit 0;
else echo "（失败，工作目录保留: $W）"; exit 1; fi
