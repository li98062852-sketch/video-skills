#!/usr/bin/env bash
# verify.sh - 交付前自动验收 v3.0（固定 7 项 + 按参数 4 项 + 严格模式）
# usage: bash verify.sh <mp4> [expected_seconds] [tail_start_seconds|空串] [WxH] [tts|self]
#   第 5 参数触发严格模式（v3.0 新增）：
#     tts  —— 严格：必须有音轨（AAC 48kHz 实测 >=250kbps，导出目标 aac_at 256k）
#     self —— 严格：必须无音轨，跳过全部音频检查（音流时长/码率/RMS）
#   兼容原 4 参用法：不传第 5 参时行为与旧版一致（无音轨=SKIP）。
#
# 固定 7 项（必跑）：
#   1 video start_time=0   2 帧数=时长×fps(±1)   3 音流≈总时长(≤0.05s，无音轨=SKIP)
#   4 解码错误 0 —— 按 ffmpeg -v error 全量错误行计
#   5 音频 ≥250kbps / 48kHz（无音轨=SKIP；tts 模式无音轨=FAIL）
#   6 bt709 三标签   7 faststart（moov 在文件头）
# 按参数 4 项：
#   8 传 $2 总时长 → 总时长±0.1s
#   9 传 $2+$3 尾卡起点秒 → 正片/尾卡 RMS 差 ≤1dB（逐声道比对，非只首声道）
#   10 传 $4 WxH → 分辨率与声明一致
#   11 fps 必须 30（v3.0 拦截非 30fps；25/24fps 源须转 30fps 再交付）
# 拦截项（v3.0）：严格缺参、非法数字、无视频流、缺数据、负偏移、非 30fps、音画时长偏差、解码失败
# 结果逐项 PASS / FAIL / SKIP：适用项 FAIL 即退出码非 0；SKIP 写明适用性。
# 人工确认项（本脚本不判）：音轨无 BGM、画面可读性、播放安全区
#   （Y 轴向下；1080P 字幕底边竖 y≤1482、横 y≤959，4K 等比换算）。
set -uo pipefail
# 不写死 PATH：ffmpeg/ffprobe/python3 均取自调用方 PATH（缺 ffmpeg 时下方探测会明确报错）
# 解析 ffprobe JSON 只需任意 python3（无 edge_tts 依赖），优先 PATH，回退系统解释器
PY="$(command -v python3 || true)"
[ -n "$PY" ] || PY=/usr/bin/python3

F="${1:-}"
EXP="${2:-}"
MODE="${5:-}"

die(){ printf '  [FAIL] %s\n' "$1"; printf '== result: FAIL exit=2\n'; exit 2; }
[ "$#" -le 5 ] || die "参数过多（最多 5 个）: $*"
[ "$#" -ne 5 ] || [ -n "${5:-}" ] || die "第 5 参数传了空串（空串不是合法模式，要么不传，要么 tts/self)"
is_num(){ awk -v v="$1" 'BEGIN{if (v ~ /^-?[0-9]+(\.[0-9]+)?$/) exit 0; exit 1}'; }

# ---- 参数与严格模式预检（先于一切探测） ----
[ -n "$F" ] || die "缺参数：用法 verify.sh <mp4> [秒数] [尾卡秒|空串] [WxH] [tts|self]"
[ -f "$F" ] || die "no such file: $F"
case "$MODE" in ""|tts|self) ;; *) die "第 5 参数只能是 tts 或 self，得到: $MODE";; esac
if [ -n "$EXP" ]; then
  is_num "$EXP" || die "总时长不是合法数字: $EXP"
  awk -v e="$EXP" 'BEGIN{exit !(e>0)}' || die "总时长必须为正数: $EXP"
fi
TAIL="${3:-}"
if [ -n "$TAIL" ]; then
  [ -n "$EXP" ] || die "传了尾卡起点（第 3 参数）但未传总时长（第 2 参数），无法确定正片范围"
  is_num "$TAIL" || die "尾卡起点不是合法数字: $TAIL"
  awk -v t="$TAIL" -v e="$EXP" 'BEGIN{exit !(t>0 && t<e)}' || die "尾卡起点须在 (0, 总时长) 内: $TAIL / $EXP"
fi
RES="${4:-}"
if [ -n "$RES" ]; then
  printf '%s' "$RES" | grep -Eq '^[0-9]+x[0-9]+$' || die "第 4 参数须为 WxH 格式（如 1920x1080）: $RES"
fi
STRICT=0
if [ -n "$MODE" ]; then
  STRICT=1
  [ -n "$EXP" ] || die "严格模式必须传总时长（第 2 参数）"
  [ -n "$RES" ] || die "严格模式必须传目标尺寸 WxH（第 4 参数）"
fi

FAIL=0
ok(){ printf '  [PASS] %s\n' "$1"; }
bad(){ printf '  [FAIL] %s\n' "$1"; FAIL=$((FAIL+1)); }
skip(){ printf '  [SKIP] %s\n' "$1"; }
echo "== verify $F"

# ---- 一次 ffprobe 取全部信息，python 输出单行 TSV，bash read 拆开（无 eval、无引号嵌套） ----
PROBE=$(ffprobe -v error -show_entries stream=index,codec_type,codec_name,width,height,r_frame_rate,start_time,duration,sample_rate,bit_rate,channels,color_space,color_primaries,color_transfer -show_entries format=duration -of json "$F") || die "ffprobe 无法解析该文件（缺数据/非媒体文件）"
LINE=$(printf '%s' "$PROBE" | "$PY" -c '
import json,sys
d=json.load(sys.stdin)
v=[s for s in d["streams"] if s.get("codec_type")=="video"]
a=[s for s in d["streams"] if s.get("codec_type")=="audio"]
fd=d["format"]["duration"]
def e(x):
    return "" if x is None else str(x)
if not v:
    print("|".join(["NOVIDEO"] + [""]*10 + [fd]))
else:
    s=v[0]
    row=[e(s.get("codec_name")), e(s.get("start_time")), e(s.get("duration")),
         e(s.get("r_frame_rate")), e(s.get("width")), e(s.get("height")),
         e(s.get("color_space")), e(s.get("color_primaries")), e(s.get("color_transfer")),
         str(len(a)), fd]
    if a:
        s2=a[0]
        row += [e(s2.get("codec_name")), e(s2.get("sample_rate")), e(s2.get("bit_rate")) or "",
                e(s2.get("duration")) or "", e(s2.get("channels")) or ""]
    print("|".join(row))
')
[ -n "$LINE" ] || die "ffprobe 输出解析失败（缺数据）"
IFS='|' read -r VCODEC VST VDUR FPS VW VH CS CP CT AN FORMATDUR ACODEC ASR ABR ADUR ACH <<<"$LINE"

[ "$VCODEC" != "NOVIDEO" ] || die "无视频流：不是可用视频文件"
[ -n "$VDUR" ] || die "视频流缺 duration 数据，ffprobe 无法解析"
[ -n "$VST" ] || die "视频流缺 start_time 数据，ffprobe 无法解析"

# 全流（音+视频）显式映射解码一遍：-v error 行 + 进程退出码都算证据（mp4 的 nb_frames 不可靠，帧数单独 count_frames）
DECLOG=$(ffmpeg -hide_banner -v error -nostats -i "$F" -map 0:v? -map 0:a? -f null - 2>&1); DECEXIT=$?
VFR=$(ffprobe -v error -count_frames -select_streams v:0 -show_entries stream=nb_read_frames -of default=nw=1:nk=1 "$F" | head -1)
[ -n "$VFR" ] || die "帧数探测失败（count_frames 无输出，解码器异常）"

echo "  info: video ${VDUR}s fps=$FPS ${VW}x${VH} $VCODEC | audio ${ADUR:-none}s ${ACH:-0}ch ${ACODEC:-} | format ${FORMATDUR}s"

# 1. video start_time（固定项 1）
awk -v s="$VST" 'BEGIN{d=s+0; if(d<0)d=-d; exit !(d<=0.001)}' && ok "video start_time = $VST" || bad "video start_time = $VST (|offset| 须 ≤0.001，含负偏移)"

# 2. frames == dur*fps within 1（固定项 2）
FPSNUM=$(printf '%s' "$FPS" | awk -F/ '{r=(NF==2 && $2+0!=0)?$1/$2:$1; printf "%.6f", r}')
awk -v f="$VFR" -v d="$VDUR" -v r="$FPSNUM" 'BEGIN{diff=f-d*r; if(diff<0)diff=-diff; exit !(diff<=1.0)}' \
  && ok "frames = $VFR ≈ ${VDUR}s × $FPS" || bad "frames = $VFR vs expected ${VDUR}s × $FPSNUM"

# 3. 音轨存在性与音画时长（固定项 3；self 必须无音轨，tts 严格无音轨=FAIL）
if [ "$AN" -eq 0 ]; then
  if [ "$MODE" = "self" ]; then
    ok "self 模式：确认无音轨"
  elif [ "$STRICT" -eq 1 ]; then
    bad "tts 严格模式但无音轨 —— tts 交付片必须有旁白音轨（AAC 48kHz ≥250kbps）"
  else
    skip "无音轨（自录模式交付片/静音片）——音流时长与音频码率两项跳过"
  fi
else
  if [ "$MODE" = "self" ]; then
    bad "self 模式但检测到音轨（${ACODEC} ${ACH}ch）—— self 交付片必须无音轨"
  fi
  if [ -n "$ADUR" ]; then
    AVOK=1; AVMSG=""
    awk -v a="$ADUR" -v t="$FORMATDUR" 'BEGIN{d=a-t; if(d<0)d=-d; exit !(d<=0.05)}' || { AVOK=0; AVMSG="audio ${ADUR}s vs format ${FORMATDUR}s >0.05s"; }
    if [ "$AVOK" -eq 1 ] && [ -n "$VDUR" ]; then
      awk -v a="$ADUR" -v t="$VDUR" 'BEGIN{d=a-t; if(d<0)d=-d; exit !(d<=0.05)}' || { AVOK=0; AVMSG="audio ${ADUR}s vs video ${VDUR}s >0.05s"; }
    fi
    [ "$AVOK" -eq 1 ] && ok "audio ≈ format/video (diff ok)" || bad "$AVMSG"
  else
    bad "音轨缺 duration 数据"
  fi
fi

# 4. 音频码率/采样率（固定项 5；实测判，不认编码器名）
if [ "$AN" -gt 0 ]; then
  if [ "$ACODEC" != "aac" ]; then
    bad "audio 编码为 ${ACODEC:-未知}—— 交付口径必须 aac（导出用 -c:a aac_at）"
  elif awk -v b="${ABR:-0}" -v r="${ASR:-0}" 'BEGIN{exit !(b+0>=250000 && r+0==48000)}'; then
    ok "audio ${ACODEC} ${ACH}ch 实测 ≥250kbps / 48kHz（导出目标 aac_at 256k/48kHz）"
  else
    bad "audio $ACODEC—— 需 ≥250kbps / 48kHz（导出用 -c:a aac_at；实测 ${ABR:-?}bps ${ASR:-?}Hz）"
  fi
else
  skip "无音轨——音频码率检查跳过"
fi

# 5. 解码错误（固定项 4：全流解码，-v error 全量错误行 + 退出码，不限于特定文本）
ERRN=$(printf '%s\n' "$DECLOG" | grep -c . || true); ERRN=${ERRN:-0}
if [ "$ERRN" -eq 0 ] && [ "$DECEXIT" -eq 0 ]; then
  ok "no decode errors (full a+v decode pass clean)"
elif [ "$DECEXIT" -ne 0 ] && [ "$ERRN" -eq 0 ]; then
  bad "ffmpeg 全流解码退出码 $DECEXIT（无错误行但进程失败，判解码失败）"
else
  bad "$ERRN 个解码错误行（-v error 全量，exit=$DECEXIT）: $(printf '%s\n' "$DECLOG" | head -2 | tr '\n' ' ')"
fi

# 6. 总时长（按参数项 6）
if [ -n "$EXP" ]; then
  awk -v d="${FORMATDUR:-0}" -v e="$EXP" 'BEGIN{x=d-e; if(x<0)x=-x; exit !(x<=0.1)}' \
    && ok "total duration $FORMATDUR ≈ $EXP" || bad "total duration $FORMATDUR vs expected $EXP"
else
  skip "总时长未传（可选：传第 2 参数启用总时长±0.1s 校验）"
fi

# 7. 尾卡 RMS（按参数项 7；逐声道比对，任何一声道差 >1dB 即 FAIL）
if [ -n "$TAIL" ]; then
  BODY_OUT=$(ffmpeg -hide_banner -v info -nostats -t "$TAIL" -i "$F" -map a:0 -af astats=metadata=1:reset=0 -f null - 2>&1 || true)
  TAIL_OUT=$(ffmpeg -hide_banner -v info -nostats -ss "$TAIL" -i "$F" -map a:0 -af astats=metadata=1:reset=0 -f null - 2>&1 || true)
  BRMS_ALL=$(printf '%s\n' "$BODY_OUT" | awk '/RMS level dB/{print $NF}')
  TRMS_ALL=$(printf '%s\n' "$TAIL_OUT" | awk '/RMS level dB/{print $NF}')
  BN=$(printf '%s\n' "$BRMS_ALL" | grep -c . || true)
  TN=$(printf '%s\n' "$TRMS_ALL" | grep -c . || true)
  echo "  info: body RMS $(printf '%s\n' "$BRMS_ALL" | head -1) dB | tail RMS $(printf '%s\n' "$TRMS_ALL" | head -1) dB（首声道；共 ${BN:-0}/${TN:-0} 声道）"
  if [ -z "$BRMS_ALL" ] || [ -z "$TRMS_ALL" ]; then
    bad "RMS 未能测量（astats 无 RMS level dB 输出）——不算通过，先查音频流"
  elif [ "$BN" -ne "$TN" ]; then
    bad "RMS 声道数不一致（body $BN vs tail $TN）"
  elif printf '%s\n%s\n' "$BRMS_ALL" "$TRMS_ALL" | grep -Eiq '(^|[[:space:]])[+-]?(nan|inf)($|[[:space:]])'; then
    bad "RMS 含 nan/inf 非法值——astats 输出异常，不算通过，先查音频流"
  else
    RMS_DIFF=$(paste <(printf '%s\n' "$BRMS_ALL") <(printf '%s\n' "$TRMS_ALL") | awk '{d=$1-$2; if(d<0)d=-d; if(d>1.0) printf " [ch: body %s vs tail %s]", $1, $2}')
    if [ -n "$RMS_DIFF" ]; then
      bad "body vs tail RMS 逐声道差 >1dB:$RMS_DIFF"
    else
      ok "body vs tail RMS 逐声道差 ≤1dB（${BN} 声道全测，非只首声道）"
    fi
  fi
else
  skip "尾卡起点未传（可选：传第 3 参数启用正片/尾卡 RMS ≤1dB；确无尾卡传空串占位即可）"
fi

# 8. 色彩三标签（固定项 6）
if [ "$CS" = "bt709" ] && [ "$CP" = "bt709" ] && [ "$CT" = "bt709" ]; then
  ok "colour tags bt709 (space/primaries/transfer)"
else
  bad "colour tags incomplete: space=$CS primaries=$CP transfer=$CT (需三者均 bt709)"
fi

# 9. faststart（固定项 7）
MOOV=$(head -c 65536 "$F" | grep -a -b -o moov | head -1 | cut -d: -f1)
MDAT=$(head -c 65536 "$F" | grep -a -b -o mdat | head -1 | cut -d: -f1)
if [ -n "$MOOV" ] && { [ -z "$MDAT" ] || [ "$MOOV" -lt "$MDAT" ]; }; then
  ok "faststart (moov@$MOOV < mdat@${MDAT:-none})"
else
  bad "faststart missing (moov@${MOOV:-none} vs mdat@${MDAT:-none}) — 重新导出加 -movflags +faststart"
fi

# 10. 分辨率（按参数项 8）
if [ -n "$RES" ]; then
  if [ "${VW}x${VH}" = "$RES" ]; then
    ok "resolution ${VW}x${VH} = declared $RES"
  else
    bad "resolution ${VW}x${VH} ≠ declared $RES"
  fi
else
  skip "目标尺寸未传（可选：传第 4 参数 WxH 启用分辨率校验；实测 ${VW}x${VH}）"
fi

# 11. fps 必须 30（v3.0 拦截非 30fps 交付）
if awk -v r="$FPSNUM" 'BEGIN{exit !(r+0==30.0)}'; then
  ok "fps = $FPS (30)"
else
  bad "fps = $FPS ≠ 30 —— 非 30fps 交付片拦截（25/24fps 源须转 30fps 再导出）"
fi

echo "  note: 人工确认项（脚本不判）：音轨无 BGM / 画面可读性 / 播放安全区（Y 轴向下；1080P 字幕底边竖 y≤1482、横 y≤959，4K 等比）"
echo "== result: $([ $FAIL -eq 0 ] && echo PASS || echo "$FAIL FAILED") exit=$([ $FAIL -eq 0 ] && echo 0 || echo 1)"
exit $([ $FAIL -eq 0 ] && echo 0 || echo 1)