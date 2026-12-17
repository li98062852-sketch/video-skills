#!/usr/bin/env bash
# test_verify.sh - verify.sh v3.0 独立回归测试（本地合成小样，不联网、不动 product）
# usage: bash test_verify.sh
# 每次运行使用唯一工作目录 verify-test-tmp/run-<时间戳>；全部通过后自动删除，失败时保留供排查。
set -u
command -v ffmpeg >/dev/null || { echo "需要 ffmpeg/ffprobe 在 PATH"; exit 2; }
DIR="$(cd "$(dirname "$0")" && pwd)"
V="$DIR/verify.sh"
BASE="$DIR/verify-test-tmp"
W="$BASE/run-$(date +%s)-$$"
mkdir -p "$W"
cd "$W"
echo "== 工作目录: $W"
echo "== 生成合成小样 =="
ffmpeg -y -v error -f lavfi -i 'color=c=0x336699:s=320x180:r=30:d=4' -vf 'format=yuv420p,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709' -c:v libx264 -preset ultrafast -crf 28 -movflags +faststart self_ok.mp4
ffmpeg -y -v error -f lavfi -i 'color=c=0x336699:s=320x180:r=30:d=4' -f lavfi -i 'aevalsrc=0.3*sin(2*PI*440*t):s=48000:d=4,aformat=sample_fmts=fltp:channel_layouts=stereo' -vf 'format=yuv420p,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709' -c:v libx264 -preset ultrafast -crf 28 -c:a aac_at -b:a 256k -movflags +faststart normal_tts.mp4
ffmpeg -y -v error -f lavfi -i 'color=c=0x336699:s=320x180:r=30:d=4' -f lavfi -i "aevalsrc='0.3*sin(2*PI*440*t)|if(lt(t,3),0.3*sin(2*PI*440*t),0.095*sin(2*PI*440*t))':s=48000:d=4,aformat=sample_fmts=fltp" -vf 'format=yuv420p,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709' -c:v libx264 -preset ultrafast -crf 28 -c:a aac_at -b:a 256k -movflags +faststart chan_diff.mp4
ffmpeg -y -v error -f lavfi -i 'color=c=0x336699:s=320x180:r=30:d=4' -f lavfi -i 'aevalsrc=0.3*sin(2*PI*440*t):s=48000:d=3.7,aformat=sample_fmts=fltp:channel_layouts=stereo' -vf 'format=yuv420p,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709' -c:v libx264 -preset ultrafast -crf 28 -c:a aac_at -b:a 256k -movflags +faststart av_drift.mp4
ffmpeg -y -v error -f lavfi -i 'color=c=0x336699:s=320x180:r=24:d=4' -f lavfi -i 'aevalsrc=0.3*sin(2*PI*440*t):s=48000:d=4,aformat=sample_fmts=fltp:channel_layouts=stereo' -vf 'format=yuv420p,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709' -c:v libx264 -preset ultrafast -crf 28 -c:a aac_at -b:a 256k -movflags +faststart fps24.mp4
ffmpeg -y -v error -f lavfi -i 'aevalsrc=0.3*sin(2*PI*440*t):s=48000:d=4,aformat=sample_fmts=fltp:channel_layouts=stereo' -c:a aac_at -b:a 256k -movflags +faststart novideo.mp4
ffmpeg -y -v error -f lavfi -i 'color=c=0x336699:s=320x180:r=30:d=4' -f lavfi -i 'aevalsrc=0.3*sin(2*PI*440*t):s=48000:d=4,aformat=sample_fmts=fltp:channel_layouts=stereo' -vf 'format=yuv420p,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709' -c:v libx264 -preset ultrafast -crf 28 -c:a libmp3lame -b:a 256k -movflags +faststart mp3audio.mp4
ffmpeg -y -v error -f lavfi -i 'color=c=0x336699:s=320x180:r=30:d=4' -f lavfi -i 'anullsrc=r=48000:cl=stereo:d=4' -vf 'format=yuv420p,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709' -c:v libx264 -preset ultrafast -crf 28 -c:a aac_at -b:a 256k -movflags +faststart all_silent.mp4
ffmpeg -y -v error -f lavfi -i 'color=c=0x336699:s=320x180:r=30:d=4' -vf 'format=yuv420p,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709' -output_ts_offset -0.5 -avoid_negative_ts disabled -muxpreload 0 -muxdelay 0 -c:v libx264 -preset ultrafast -crf 28 negstart.ts
cp normal_tts.mp4 corrupt.mp4
SZ=$(stat -f%z normal_tts.mp4)
dd if=/dev/urandom of=corrupt.mp4 bs=1 seek=$((SZ/3)) count=30000 conv=notrunc 2>/dev/null

PASS=0; FAILC=0
expect(){ # expect <名> <期望exit> <mp4> [参数...]
  local name="$1" want="$2"; shift 2
  bash "$V" "$@" >/dev/null 2>&1; local got=$?
  if [ "$got" = "$want" ]; then printf "  [OK]   %-30s exit=%s\n" "$name" "$got"; PASS=$((PASS+1));
  else printf "  [BAD]  %-30s exit=%s (want %s)\n" "$name" "$got" "$want"; FAILC=$((FAILC+1)); fi
}
expect_grep(){ # expect_grep <名> <期望exit> <输出须含的标记> <mp4> [参数...]
  local name="$1" want="$2" mark="$3"; shift 3
  local out; out=$(bash "$V" "$@" 2>&1); local got=$?
  if [ "$got" = "$want" ] && printf '%s\n' "$out" | grep -q "$mark"; then printf "  [OK]   %-30s exit=%s (含 %s)\n" "$name" "$got" "$mark"; PASS=$((PASS+1));
  else printf "  [BAD]  %-30s exit=%s (want %s, 标记 %s)\n" "$name" "$got" "$want" "$mark"; FAILC=$((FAILC+1)); fi
}

echo "== 正例 =="
expect "T1 tts样+尾卡"        0 normal_tts.mp4 4 3 320x180 tts
expect "T2 self样无音轨"      0 self_ok.mp4   4 "" 320x180 self
expect "T15 兼容旧4参self"    0 self_ok.mp4   4 "" 320x180

echo "== 质量拦截（exit=1） =="
expect "T3 尾卡声道掉10dB"    1 chan_diff.mp4 4 3 320x180 tts
expect "T4 非30fps"           1 fps24.mp4     4 "" 320x180 tts
expect "T5 音画时长差0.3s"    1 av_drift.mp4  4 "" 320x180 tts
expect "T7 解码损坏"          1 corrupt.mp4   4 "" 320x180 tts
expect "T12 self但有音轨"     1 normal_tts.mp4 4 "" 320x180 self
expect "T13 tts但无音轨"      1 self_ok.mp4   4 "" 320x180 tts
expect_grep "T16 负start_time偏移" 1 "start_time = -0.5" negstart.ts 4 "" 320x180 tts
expect_grep "T17 音频非aac"   1 "编码为 mp3" mp3audio.mp4 4 "" 320x180 tts
expect_grep "T18 全静音RMS-inf" 1 "nan/inf" all_silent.mp4 4 3 320x180 tts

echo "== 参数拦截（exit=2） =="
expect "T6 无视频流"          2 novideo.mp4   4 "" 320x180 tts
expect "T8 严格缺尺寸"        2 normal_tts.mp4 4 3 ""  tts
expect "T9 非法数字"          2 normal_tts.mp4 abc "" 320x180 tts
expect "T10 尾卡=0"           2 normal_tts.mp4 4 0 320x180 tts
expect "T10b 尾卡=总时长"     2 normal_tts.mp4 4 4 320x180 tts
expect "T11 第5参非法"        2 normal_tts.mp4 4 "" 320x180 xyz
expect "T19 第5参空串"        2 normal_tts.mp4 4 "" 320x180 ""
expect "T20 多余第6参"        2 normal_tts.mp4 4 "" 320x180 tts extra
expect "T14 尾卡缺总时长"     2 normal_tts.mp4 "" 3 320x180

echo "== result: $PASS OK, $FAILC BAD =="
if [ "$FAILC" -eq 0 ]; then cd / && rm -rf "$W"; echo "（工作目录已清理）"; exit 0; else echo "（失败，工作目录保留: $W）"; exit 1; fi