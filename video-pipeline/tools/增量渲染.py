#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""增量渲染.py — 双版逐镜增量渲染（v3.1 问题4 二轮加固版）。

输入 = 单源 timeline.json（沿用 tools/教学示例.json 契约，先经 时间轴.py validate 校验）
     + scene.py 场景回调（按本地帧序渲染 Pillow 图与逐帧 boxes，接口见 增量渲染.md）。

缓存设计（二轮修复要点）：
  - 命名空间：缓存按 FP_VERSION 分命名空间（<cache>/<FP_VERSION>/<画幅>/<镜ID>/），
    指纹算法或字段升级时改 FP_VERSION 即整体换命名空间，旧缓存不误用也不删除。
  - 指纹逐项：每镜每画幅一枚指纹，覆盖时间轴全量（该镜完整 shot 字段，仅剔除对侧布局）、
    句文本/时间/audio 字段、帧区间、fps/画幅/meta、scene.py 源码、可选 theme.py 源码、
    IMPORTS+deps() 声明素材的内容哈希、文案/音频文件内容哈希、VP_FONT_FILE 字体内容哈希。
  - 双层复用：命中段复用帧 PNG 与逐帧 boxes json；编码段 seg.mp4 一并缓存，
    段在而编码段缺失/损坏时只补编码不重渲；帧缺失/指纹不符时整段重渲。
  - 失败不污染：渲染/编码先落到临时 staging，成功才进缓存；异常只清失败段目录，
    绝不动其他段与缓存根。
  - 镜号安全：白名单校验（禁绝对路径/路径穿越/点号），缓存路径做符号链接越界检查。

音轨（复审加固）：narration=tts 必须提供 meta.audio 且足时，缺失或不足即失败退出，绝不渲染；
拼接用按能力选择的 AAC 编码器（aac_at 256k / 原生 aac 320k）48kHz 双声道；
tts 音轨必须足时（不足即失败），输出以 -t 画面帧总时长收尾，画面绝不被截。

临时目录（加固）：调用者传入 --tmp 时只在其下新建唯一 work-<uuid> 子目录并只清理它，
传入目录本身与其中的既有文件绝不删除；缺省自建 tmp-incr-<uuid>（整体归本工具，用后清理）。

用法：
  python3 tools/增量渲染.py timeline.json --scene scene.py --out 输出目录 [--cache 缓存目录] [--tmp 临时目录]

纯本地：不联网、不装依赖。渲染需 Pillow（装在你调用的 python3 上）与 ffmpeg（libx264）。
"""
import argparse, hashlib, importlib.util, inspect, json, os, re, shutil, subprocess, sys, uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import 时间轴 as TL  # 单源校验 validate + 同源帧推导 ctx["frames"]

PNG = ".png"
VIDEO_L, VIDEO_P = "horizontal.mp4", "vertical.mp4"
JSONL_L, JSONL_P = "horizontal.jsonl", "vertical.jsonl"
MANIFEST = "cache-manifest.json"
FP_VERSION = "fp3-review7-v1"  # 指纹算法版本：变更即整体切换缓存命名空间
SID_RE = re.compile(r"^[A-Za-z0-9_\u4e00-\u9fff-]{1,64}$")  # 镜号白名单：禁点号/斜杠/穿越
FONT_ENV = "VP_FONT_FILE"


def die(msg, code=2):
    print(f"错误: {msg}")
    sys.exit(code)


def sha(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()[:16]


def run(cmd, what):
    """子进程执行；失败自动重试 1 次，仍失败退出（不落半成品）。"""
    for i in (1, 2):
        r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
        if r.returncode == 0:
            return r
        tail = (r.stderr or "").strip()[-300:]
        print(f"警告: {what} 第 {i} 次失败：{tail}")
    die(f"{what} 失败（已重试 1 次）")


def check_sid(sid):
    """镜号安全校验：禁绝对路径/路径穿越/点号，仅白名单字符。"""
    if not isinstance(sid, str) or not SID_RE.match(sid):
        die(f"镜号不合法（禁绝对路径/路径穿越/点号，仅限字母数字下划线连字符中文，≤64字）: {sid!r}")


def load_scene(scene_path: Path):
    """加载场景模块：必须提供 render() 与 deps()。"""
    if not scene_path.is_file():
        die(f"场景文件不存在: {scene_path}")
    spec = importlib.util.spec_from_file_location("incr_scene", scene_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for name in ("render", "deps"):
        if not hasattr(mod, name):
            die(f"scene.py 缺少必需回调 {name}()（见 增量渲染.md）")
    return mod


def theme_source(scene_path: Path):
    """theme.py = scene.py 同目录可选主题模块；返回其源码文本或 None。内容变化即失效。"""
    t = scene_path.with_name("theme.py")
    return t.read_text(encoding="utf-8") if t.is_file() else None


def resolve_file(name, *bases):
    """按候选目录解析素材/音频：绝对路径直用，相对路径依次找 bases。"""
    p = Path(name)
    if p.is_absolute():
        return p if p.is_file() else None
    for b in bases:
        q = b / name
        if q.is_file():
            return q
    return None


def statement_files(ctx):
    """文案/音频指纹涉及的文件名：句子 audio 字段 + meta.audio。"""
    names = [s["audio"] for s in ctx["by_id"].values() if s.get("audio")]
    if ctx["meta"].get("audio"):
        names.append(ctx["meta"]["audio"])
    return sorted(set(names))


def font_fingerprint(scene=None):
    """字体内容入指纹：VP_FONT_FILE 环境变量 + 场景模块声明的 FONT（若有）。"""
    names = []
    if os.environ.get(FONT_ENV):
        names.append(os.environ[FONT_ENV])
    declared = getattr(scene, "FONT", None)
    if isinstance(declared, str) and declared:
        names.append(declared)
    out = []
    for name in names:
        p = Path(name).expanduser()
        out.append({"path": str(p), "sha": sha(p.read_bytes()) if p.is_file() else None})
    return out or None


def audio_encoder():
    """按本机可用能力选音频编码器：优先 aac_at 256k，缺失则原生 aac 双声道 320k。"""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True)
    text = r.stdout + r.stderr
    if re.search(r"\baac_at\b", text):
        return "aac_at", "256k"
    if re.search(r"\baac\b", text):
        return "aac", "320k"
    die("无可用 AAC 编码器（aac_at 与原生 aac 均不可用）")


def probe_duration(path):
    """ffprobe 读媒体时长（秒）；失败返回 None。"""
    r = subprocess.run(["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
                        "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except (ValueError, AttributeError):
        return None


def shot_payload(sh, side):
    """该镜该画幅的完整镜头载荷：除对侧布局外的全部字段 + 本侧布局。"""
    out = {k: v for k, v in sh.items() if k != "layout"}
    out["layout"] = (sh.get("layout") or {}).get(side)
    return out


def shot_fps(ctx, scene, scene_dir, theme_src, tl_dir):
    """每镜双画幅指纹 + 通用指纹摘要 common（全镜字段/依赖/字体内容全在内）。"""
    imports = sorted(set(getattr(scene, "IMPORTS", []) or []))
    deps = sorted(set(scene.deps() or []))
    files = {}
    for n in imports + deps:  # 相对 scene.py 同目录解析；内容哈希（或 None=不存在）
        p = resolve_file(n, scene_dir)
        files[n] = sha(p.read_bytes()) if p else None
    audio_files = {}
    for n in statement_files(ctx):  # 相对 timeline.json 解析
        p = resolve_file(n, tl_dir)
        audio_files[n] = sha(p.read_bytes()) if p else None
    common = {
        "fp_version": FP_VERSION,
        "fps": ctx["fps"], "meta": ctx["meta"],
        "scene": {"source": sha(inspect.getsource(scene).encode("utf-8"))
                  if isinstance(getattr(scene, "__file__", None), str) else None,
                  "theme": sha(theme_src.encode("utf-8")) if theme_src else None,
                  "files": files},
        "statement_files": audio_files,
        "font": font_fingerprint(scene),
    }
    keys = {}  # 每镜双指纹：横竖各一枚，只改一侧不失效另一侧
    for (sid, sh, refs), fr in zip(ctx["shots"], ctx["frames"]):
        check_sid(sid)
        sents = [{k: s.get(k) for k in ("id", "text", "start", "end", "audio")}
                 for s in (ctx["by_id"][r] for r in refs)]
        keys[sid] = {side: sha(json.dumps({"common": common, "frames": fr, "sentences": sents,
                                           "shot": shot_payload(sh, side)},
                                          ensure_ascii=False, sort_keys=True, default=str)
                              .encode("utf-8"))
                     for side in ("landscape", "portrait")}
    return keys, common


def seg_dir_for(cache_root, side, sid):
    """段目录：FP_VERSION 命名空间下；解析后必须仍在缓存根内（防符号链接越界）。"""
    d = cache_root / FP_VERSION / side / sid
    try:
        ok = d.resolve().is_relative_to(cache_root.resolve())
    except OSError:
        ok = False
    if not ok:
        die(f"镜号缓存路径越界（疑似符号链接）: {d}")
    return d


def render_shot(scene, ctx, row, fr, side, wh, seg_dir):
    """渲染一镜一画幅的帧段到 seg_dir：逐帧 PNG + 每帧 boxes json。"""
    sid, sh, refs = row
    w, h = wh
    sents = [ctx["by_id"][r] for r in refs]
    seg_dir.mkdir(parents=True, exist_ok=True)
    for i in range(fr[1] - fr[0]):
        g = fr[0] + i  # 全片连续帧号；local = i
        out = seg_dir / f"{g:08d}{PNG}"
        jout = seg_dir / f"{g:08d}.json"
        if out.exists() and jout.exists():  # 段内续跑：PNG 与逐帧坐标齐全才复用（缺一即重渲该帧）
            continue
        img, boxes = scene.render(side, i, g, w, h, ctx["fps"], sents, sh)
        if img is None:
            shutil.rmtree(seg_dir, ignore_errors=True)
            die(f"{sid} {side} 第 {g} 帧：场景回调返回 None")
        img.save(out)
        jout.write_text(
            json.dumps({"frame": g, "shot": sid, "boxes": boxes or []}, ensure_ascii=False),
            encoding="utf-8")


def encode_shot(seg_dir, fr, wh, fps, out_path):
    """帧段 -> 编码段 mp4：30fps、bt709 三标签、yuv420p、偶数尺寸、无音轨。"""
    w, h = wh
    cmd = ["ffmpeg", "-y", "-f", "image2", "-framerate", str(fps), "-start_number", str(fr[0]),
           "-i", seg_dir / f"%08d{PNG}", "-frames:v", str(fr[1] - fr[0]),
           "-c:v", "libx264", "-preset", "medium", "-crf", "14", "-pix_fmt", "yuv420p",
           "-vf", f"setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709,scale={w - w % 2}:{h - h % 2}",
           "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
           "-an", out_path]
    run(cmd, f"编码 {out_path.name}（帧 {fr[0]}–{fr[1]}）")


def concat(parts, out_path, audio, tmp_dir, codec, bitrate, video_seconds):
    """无损拼接各镜段；tts 旁白：足时音频按可用编码器录制，-t 停在画面帧总时长
    （音轨已在上游校验为足时；不用 -shortest——mux 交错缓冲会多截掉视频帧）。
    统一 faststart。"""
    lst = tmp_dir / (out_path.stem + "-concat.txt")
    lines = "".join("file '" + str(p) + "'\n" for p in parts)
    lst.write_text(lines, encoding="utf-8")
    cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst]
    if audio:
        cmd += ["-i", audio]
    cmd += ["-c:v", "copy"]
    if audio:
        cmd += ["-c:a", codec, "-b:a", bitrate, "-ar", "48000", "-ac", "2",
                "-t", "%.6f" % video_seconds]
    cmd += ["-movflags", "+faststart", out_path]
    run(cmd, f"拼接 {out_path.name}")


def write_jsonl(cache_side, shots, out_path):
    """按帧序写出该画幅逐帧 boxes（jsonl；帧号全片连续，无字帧 boxes=[]）。"""
    with out_path.open("w", encoding="utf-8") as f:
        for (sid, sh, refs), fr in shots:
            for g in range(fr[0], fr[1]):
                row = json.loads((cache_side / sid / (f"{g:08d}" + ".json")).read_text(encoding="utf-8"))
                f.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_manifest(path, keys, frames, common, scene_path, theme_src, audio_desc):
    """缓存清单：指纹版本 + 每镜指纹 + 帧区间 + 场景/素材/音频/字体哈希。"""
    doc = {"tool": "增量渲染.py", "fp_version": FP_VERSION, "fps": common["fps"],
           "scene": str(scene_path),
           "theme": "scene.py 同目录 theme.py" if theme_src else "内置默认",
           "audio": audio_desc,
           "font": common["font"],
           "scene_files": common["scene"]["files"],
           "statement_files": common["statement_files"],
           "shots": {sid: {side: k[side] for side in ("landscape", "portrait")} for sid, k in keys.items()},
           "frames": {sid: fr for (sid, fr) in zip(keys, frames)}}
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


def cmd_run(args):
    tl_path = Path(args.timeline).resolve()
    scene_path = Path(args.scene).resolve()
    data = TL.load(str(tl_path))
    errs, warns, ctx = TL.validate(data)
    for w in warns:
        print(f"警告: {w}")
    if errs:
        for e in errs:
            print(f"错误: {e}")
        sys.exit(1)
    if ctx["frames"] is None:
        die("无法推导帧区间：句子缺少 start/end")
    scene = load_scene(scene_path)
    scene_dir = scene_path.parent
    theme_src = theme_source(scene_path)
    keys, common = shot_fps(ctx, scene, scene_dir, theme_src, tl_path.parent)
    meta, fps = ctx["meta"], ctx["fps"]
    tts = meta["narration"] == "tts"
    audio = None
    codec, bitrate = audio_encoder()
    if tts:  # 缺音轨必须失败：绝不能靠截画面交付
        if not meta.get("audio"):
            die("narration=tts 必须提供 meta.audio 音轨（缺音轨将截断画面，拒绝渲染）")
        audio = resolve_file(meta["audio"], tl_path.parent)
        if not audio:
            die(f"narration=tts 音轨文件不存在: {meta['audio']}")
        video_seconds = max(fr[1] for fr in ctx["frames"]) / fps
        audio_seconds = probe_duration(audio)
        if audio_seconds is None or audio_seconds + 0.05 < video_seconds:
            die(f"narration=tts 音轨时长不足（需 ≥{video_seconds:.2f}s，实际 "
                f"{audio_seconds if audio_seconds is not None else '未知'}s）；不允许截断画面，请提供足时旁白")

    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    cache_root = Path(args.cache).resolve() if args.cache else out.parent / (out.name + "-缓存")
    cache_root.mkdir(parents=True, exist_ok=True)  # 缓存根绝不整体删除，只按段管理
    if args.tmp:  # 调用者目录：只新建唯一子目录、只清理自己创建的
        tmp_base = Path(args.tmp).resolve()
        tmp_base.mkdir(parents=True, exist_ok=True)
        tmp = tmp_base / ("work-" + uuid.uuid4().hex[:8])
        tmp.mkdir()
    else:  # 缺省临时目录整体归本工具，用后清理
        tmp = HERE.parent.parent / "remake" / "_selftest" / ("tmp-incr-" + uuid.uuid4().hex[:8])
        tmp.mkdir(parents=True)

    shots = list(zip(ctx["shots"], ctx["frames"]))
    reuse = {"landscape": 0, "portrait": 0}
    fresh = {"landscape": 0, "portrait": 0}
    enc_reuse = {"landscape": 0, "portrait": 0}
    parts = {"landscape": [], "portrait": []}
    for row, fr in shots:
        sid = row[0]
        for side in ("landscape", "portrait"):
            wh = (int(meta[side]["width"]), int(meta[side]["height"]))
            seg_dir = seg_dir_for(cache_root, side, sid)
            fp_file = seg_dir / "fp.txt"
            seg_file = seg_dir / "seg.mp4"
            n = fr[1] - fr[0]
            hit = (fp_file.is_file() and fp_file.read_text(encoding="utf-8").strip() == keys[sid][side]
                   and len(list(seg_dir.glob("*" + PNG))) == n
                   and len(list(seg_dir.glob("*.json"))) == n)
            if hit and seg_file.is_file() and seg_file.stat().st_size > 0:
                reuse[side] += 1
                enc_reuse[side] += 1  # 帧 + 编码段双层复用
                parts[side].append(seg_file)
                continue
            if hit:  # 帧在而编码段缺失/损坏：只补编码，不重渲
                reuse[side] += 1
            else:
                if seg_dir.exists():
                    shutil.rmtree(seg_dir)  # 只清该镜该画幅段，绝不动缓存根与其他段
                try:
                    render_shot(scene, ctx, row, fr, side, wh, seg_dir)
                except Exception:
                    shutil.rmtree(seg_dir, ignore_errors=True)  # 失败不污染好缓存
                    raise
                fp_file.write_text(keys[sid][side], encoding="utf-8")  # 段完整才落该画幅指纹
                fresh[side] += 1
            staging = tmp / (side + "-" + sid + ".mp4")  # 先落 staging，成功才进缓存
            encode_shot(seg_dir, fr, wh, fps, staging)
            shutil.move(str(staging), str(seg_file))
            parts[side].append(seg_file)

    for side, name in (("landscape", VIDEO_L), ("portrait", VIDEO_P)):
        concat(parts[side], out / name, audio, tmp, codec, bitrate,
               shots[-1][1][1] / fps)
    for side, name in (("landscape", JSONL_L), ("portrait", JSONL_P)):
        write_jsonl(cache_root / FP_VERSION / side, shots, out / name)
    write_manifest(cache_root / MANIFEST, keys, ctx["frames"], common, scene_path, theme_src,
                   (f"tts 旁白（{codec} {bitrate}/48kHz 双声道，足时校验）" if audio else "无音轨"))
    shutil.rmtree(tmp, ignore_errors=True)  # 只清理本工具自建的临时目录/子目录
    print(json.dumps({"out": str(out), "cache": str(cache_root), "fp_version": FP_VERSION,
                      "镜头": len(shots), "复用": reuse, "新渲": fresh, "编码复用": enc_reuse,
                      "音频": (f"{codec} {bitrate}" if audio else "无音轨"),
                      "成片": [str(out / VIDEO_L), str(out / VIDEO_P)],
                      "逐帧boxes": [str(out / JSONL_L), str(out / JSONL_P)]},
                     ensure_ascii=False, indent=2))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="双版逐镜增量渲染（timeline.json + scene.py → 双版成片 + 逐帧 boxes）")
    p.add_argument("timeline")
    p.add_argument("--scene", required=True, help="场景回调 scene.py")
    p.add_argument("--out", required=True, help="输出目录")
    p.add_argument("--cache", help="缓存根目录（默认 <out> 同级 <out名>-缓存）")
    p.add_argument("--tmp", help="临时目录（传入时只新建唯一 work-<uuid> 子目录并只清理它）")
    a = p.parse_args(argv)
    return cmd_run(a)


if __name__ == "__main__":
    sys.exit(main())
