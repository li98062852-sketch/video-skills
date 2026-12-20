#!/usr/bin/env python3
"""视频风格拆解与入库 CLI · v0.5 · 仅用 Python 标准库。

视频探测/抽帧/关键帧/逐秒表/双试片校验通过调用系统 ffmpeg/ffprobe 完成。
v0.2 返修要点：候选目录相对路径、五轮必填、12 维严格键、证据 ID+时码查重、
至少 2 样本、双试片可解码且方向正确、审核状态与显式批准、脱敏收据、
14 项执行规范从候选具体规则生成、版本回滚、模式(strict/draft)与界面(status/wizard)。
v0.5 新增：候选协议 vsa-candidate-v0.3 支持可选 implementation（统一实现参数
video-style/1，缺字段/同版/布尔/NaN/负数/越界必拦）；register 扩展输出
style.json 与 技术实现规范.md（收据 v0.4）；preview 预演导出（未批准只出
工作目录、无批准收据）；export-examples 参考示例导出（style-references/1，
防冒充原样本/软链越界/部分写入）；pilot --candidate 内容卡小样（非彩条）。
旧候选（v0.2 / 无 implementation）保持旧协议可用，收据仍为 v0.3。
"""
import argparse
import hashlib
import math
import json
import os
import re
import subprocess
import sys
import shutil
import tempfile
from datetime import date

# 默认拒绝覆盖已有产物；仅显式 --force 时允许重建。
FORCE = False

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,48}$")
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
PLACEHOLDER_RE = re.compile(r"<[^<>]+>|\{[^}]+\}|未验证|待补|TODO|TBD")
STRICT_PLACEHOLDER_RE = re.compile(r"<[^<>]+>|\{[^}]+\}")
CLASSIFICATIONS = ("实测", "推断", "设计决策")
SCOPES = ("稳定", "条件", "偶然")
REVIEW_STATUS = ("draft", "pending", "approved", "rejected")
TOKEN_KEYS = ("page", "surface", "field", "text", "muted", "accent", "border")
ROUND_KEYS = ("R1_整片", "R2_分段", "R3_逐秒", "R4_关键帧", "R5_跨片归纳")
DIMENSION_KEYS = (
    "01_定位", "02_叙事", "03_文案", "04_镜头", "05_视觉", "06_构图",
    "07_动画", "08_剪辑", "09_字幕", "10_素材", "11_声音", "12_视听协同",
)
RULE_KEYS = ("rule", "applies_when", "forbids", "horizontal", "vertical")
SCORE_MAX = {
    "视觉辨识": 15, "色字": 10, "构图": 10, "动画": 15, "剪辑": 15,
    "视听": 15, "素材": 10, "声音": 5, "横竖": 5,
}
SCHEMA = "vsa-candidate-v0.2"
CANDIDATE_SCHEMA_V03 = "vsa-candidate-v0.3"
MANIFEST_SCHEMA = "creator-samples-v1"
MANIFEST_METRIC = {"bilibili": "play", "douyin": "like"}
IMPL_SCHEMA = "video-style/1"
EASINGS = ("linear", "easeOutCubic", "easeInOutCubic")
# 统一实现参数（style.json video-style/1）：字号与布局为 1080p 逻辑 px，
# 时长单位秒，camera.zoomScale 取 1–1.3；键集合精确匹配，缺字段必拦。
IMPL_KEYS = {
    "layout": ("cardRadius", "cardPadding", "cardGap"),
    "typography": ("titleSize", "bodySize"),
    "animation": ("enterDuration", "exitDuration", "staggerDelay", "easing"),
    "camera": ("zoomScale", "zoomDuration"),
    "rhythm": ("minShotDuration", "maxShotDuration", "informationInterval"),
}
IMPL_RANGES = {
    "layout": {"cardRadius": (0, 1080), "cardPadding": (1, 1080), "cardGap": (1, 1080)},
    "typography": {"titleSize": (1, 1080), "bodySize": (1, 1080)},
    "animation": {"enterDuration": (0.01, 120), "exitDuration": (0.01, 120),
                  "staggerDelay": (0, 120)},
    "camera": {"zoomScale": (1.0, 1.3), "zoomDuration": (0.01, 120)},
    "rhythm": {"minShotDuration": (0.1, 120), "maxShotDuration": (0.1, 300),
               "informationInterval": (0.1, 120)},
}
IMPL_ORDER = ("layout", "typography", "animation", "camera", "rhythm")
IMPL_EVIDENCE_DIM = {
    "layout": "06_构图", "typography": "05_视觉", "animation": "07_动画",
    "camera": "04_镜头", "rhythm": "08_剪辑",
}
IMPL_RULE_NAME = {
    "layout": "布局", "typography": "视觉", "animation": "动画",
    "camera": "镜头", "rhythm": "节奏", "bindings": "组件",
}
EXAMPLES_SCHEMA = "style-references/1"


def run(args, timeout=110):
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       timeout=timeout, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout, p.stderr


def is_placeholder(v):
    if not isinstance(v, str):
        return True
    s = v.strip()
    return (not s) or bool(PLACEHOLDER_RE.search(s))


def read_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def guard_new(path):
    """默认拒绝覆盖已有文件；仅 --force 时允许重建。"""
    if os.path.exists(path) and not FORCE:
        raise FileExistsError("目标已存在，拒绝覆盖（如需重建请加 --force）: " + os.path.abspath(path))


def write_json(path, obj):
    guard_new(path)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def write_text(path, text):
    guard_new(path)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def resolve_ref(base_dir, ref):
    """按候选文件目录解析相对路径；非字符串返回 None。"""
    if not isinstance(ref, str) or is_placeholder(ref):
        return None
    if os.path.isabs(ref):
        return os.path.realpath(ref)
    return os.path.realpath(os.path.join(base_dir, ref))


def probe_video(path, ffprobe="ffprobe"):
    rc, out, err = run([ffprobe, "-v", "error", "-show_entries",
        "stream=codec_type,codec_name,width,height:format=duration", "-of", "json", path])
    if rc != 0:
        return None, err.strip()
    try:
        info = json.loads(out)
        v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
        if not v:
            return None, "无视频流"
        return {"width": int(v.get("width") or 0), "height": int(v.get("height") or 0),
                "codec": v.get("codec_name"), "duration": info.get("format", {}).get("duration")}, None
    except Exception as e:
        return None, str(e)


def file_sha256(path):
    """按内容识别重复文件：不同路径但内容相同也算重复。"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def decode_first_frame(path, ffmpeg="ffmpeg"):
    """真实解码首帧（不只看容器元数据），返回 (是否成功, 错误)。"""
    rc, _, err = run([ffmpeg, "-v", "error", "-i", path, "-frames:v", "1", "-f", "null", "-"])
    return rc == 0, err.strip()


def cmd_probe(a):
    info, err = probe_video(a.video, a.ffprobe)
    if info is None:
        print("PROBE_FAIL: " + err, file=sys.stderr); return 2
    print(json.dumps({"video_ref": a.video, **info}, ensure_ascii=False, indent=2))
    return 0


def cmd_frames(a):
    # 参数校验：fps / 范围非法直接拒绝
    if not isinstance(a.fps, int) or a.fps <= 0:
        print("FRAMES_FAIL: fps 须为正整数（当前 %s）" % a.fps, file=sys.stderr); return 2
    if a.start < 0:
        print("FRAMES_FAIL: start 不可为负（当前 %s）" % a.start, file=sys.stderr); return 2
    if a.end is not None and a.end <= a.start:
        print("FRAMES_FAIL: 非法范围 end 须大于 start（start=%s end=%s）" % (a.start, a.end), file=sys.stderr); return 2
    os.makedirs(a.dir, exist_ok=True)
    stale = [f for f in os.listdir(a.dir)
             if re.fullmatch(r"f\d{5}\.jpg", f) or f == "manifest.json"]
    if stale and not FORCE:
        print("FRAMES_FAIL: 抽帧目录已有旧产物，拒绝混用（如需重建请加 --force）: " + a.dir,
              file=sys.stderr)
        return 2
    if stale and FORCE:
        # 不删除用户旧数据：整体移动到递增备份子目录后重抽
        base = os.path.join(a.dir, ".backup")
        bak = base
        n = 2
        while os.path.exists(bak):
            bak = base + "-" + str(n); n += 1
        os.makedirs(bak, exist_ok=False)
        for f in stale:
            shutil.move(os.path.join(a.dir, f), os.path.join(bak, f))
        print("FRAMES_NOTE: 旧产物已备份到 %s（未删除）" % bak, file=sys.stderr)
    info, err = probe_video(a.video, a.ffprobe)
    if info is None:
        print("FRAMES_FAIL: " + err, file=sys.stderr); return 2
    total = float(info.get("duration") or 0)
    end = a.end if a.end is not None else (a.start + total if total else None)
    vf = "fps=" + str(a.fps) + (",scale=320:-2" if a.scale else "")
    rc, _, err = run([a.ffmpeg, "-y", "-v", "error", "-i", a.video, "-ss", str(a.start),
                      "-t", str(max(0.0, end - a.start)), "-vf", vf, "-q:v", "3",
                      os.path.join(a.dir, "f%05d.jpg")])
    if rc != 0:
        print("FRAMES_FAIL: " + err.strip(), file=sys.stderr); return 2
    files = sorted(f for f in os.listdir(a.dir) if re.fullmatch(r"f\d{5}\.jpg", f))
    if not files:
        print("FRAMES_FAIL: 指定范围未抽到任何帧（空帧），拒绝生成空 manifest: start=%s end=%s fps=%s" %
              (a.start, end, a.fps), file=sys.stderr)
        return 2
    frames = [{"id": "F%05d" % (i + 1), "time": round(a.start + i / a.fps, 3), "file": fn,
               "size": os.path.getsize(os.path.join(a.dir, fn))} for i, fn in enumerate(files)]
    rc, _, serr = run([a.ffmpeg, "-v", "info", "-i", a.video, "-an",
                       "-vf", "select=gt(scene\\,0.3),showinfo", "-f", "null", "-"])
    scenes = sorted(set(round(float(x), 3) for x in re.findall(r"pts_time:(\d+(?:\.\d+)?)", serr))) if rc == 0 else []
    manifest = {"schema": "vsa-frames-v0.2", "video_ref": a.video, "fps_extracted": a.fps,
                "start": a.start, "duration_total": total, "frame_count": len(frames),
                "frames": frames, "scene_changes": scenes,
                "scene_note": "ffmpeg gt(scene,0.3) 实测场景变化，仅作切镜参考，非精确硬切点。"}
    write_json(os.path.join(a.dir, "manifest.json"), manifest)
    print("FRAMES_OK count=%d scenes=%d" % (len(frames), len(scenes)))
    return 0


def cmd_keyframes(a):
    m = read_json(a.manifest)
    frames = m.get("frames", [])
    step = max(1, a.every)
    picked = frames[::step]
    lines = ["# 关键帧表（R4 · 骨架，颜色/构图/组件结论待人工填并附证据 ID）", "",
             "manifest：" + a.manifest, "",
             "| 帧ID | 时码 | 文件 | 色板取色 | 字体 | 构图 | 组件卡 | 证据ID |",
             "|---|---|---|---|---|---|---|---|"]
    for f in picked:
        lines.append("| %s | %.3f | %s | 待人工填 | 待人工填 | 待人工填 | 待人工填 | %s-K%03d |" %
                     (f["id"], f["time"], f["file"], a.prefix, int(f["id"][1:])))
    write_text(a.out, "\n".join(lines) + "\n")
    print("KEYFRAMES_OK rows=%d" % len(picked))
    return 0


def cmd_secondtable(a):
    m = read_json(a.manifest)
    scenes = m.get("scene_changes", [])
    buckets = {}
    for fr in m.get("frames", []):
        buckets.setdefault(int(fr["time"] // 1), []).append(fr)
    lines = ["# 逐秒表（R3 · 骨架，信息事件待人工填写）", "",
             "样本引用：" + str(m.get("video_ref", "")), "",
             "时码窗口取该秒内实际首末采样帧，不虚构整秒边界；切镜点来自 ffmpeg 场景变化实测；信息事件为语义判断，须人工填写并附证据 ID。", "",
             "| 秒序 | 时码窗口 | 主采样帧ID | 切镜点 | 信息事件 | 维度标签 | 证据ID |",
             "|---|---|---|---|---|---|---|"]
    for sec in sorted(buckets):
        frs = buckets[sec]
        main = frs[len(frs) // 2]
        t0 = min(float(fr["time"]) for fr in frs)
        t1 = max(float(fr["time"]) for fr in frs)
        win = "%.3f–%.3f" % (t0, t1)
        cuts = [s for s in scenes if t0 <= s <= t1]
        cut = "是（场景变化@%s）" % ",".join("%.3f" % s for s in cuts) if cuts else "否"
        lines.append("| s%03d | %s | %s | %s | 待人工填 | 待人工填 | %s-E%03d |" %
                     (sec, win, main["id"] + "@t" + str(main["time"]), cut, a.prefix, sec + 1))
    write_text(a.out, "\n".join(lines) + "\n")
    print("SECONDTABLE_OK rows=%d" % len(buckets))
    return 0


def _url_like(ref):
    return bool(re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", ref)) or ref.startswith("//")


def _manifest_samples(manifest_path):
    """读取下载端样本清单并筛选可入候选的本地样本。

    只认 status=ok、正常相对路径、位于清单 samples_dir 内、真实存在、可探测
    且首帧可解码的视频；按内容 sha256 去重。samples_dir 可绝对/../软链，但
    realpath 后必须仍在清单所在目录内。下载成功条数与跨片分母分开：分母 =
    去重、排坏后的入选数。返回 (root, report, errors)。
    """
    errs = []
    try:
        m = read_json(manifest_path)
    except Exception:
        return None, None, ["清单无法读取或不是合法 JSON"]
    if not isinstance(m, dict):
        return None, None, ["清单根须为对象"]
    if m.get("schema") != MANIFEST_SCHEMA:
        errs.append("schema 应为 %s（当前 %r）" % (MANIFEST_SCHEMA, m.get("schema")))
    platform = m.get("platform")
    if platform not in MANIFEST_METRIC:
        errs.append("platform 应为 bilibili 或 douyin（当前 %r）" % platform)
    metric = m.get("metric")
    if metric not in ("play", "like"):
        errs.append("metric 应为 play 或 like（当前 %r）" % metric)
    elif platform in MANIFEST_METRIC and MANIFEST_METRIC[platform] != metric:
        errs.append("口径与平台不匹配：%s 应为 %s" % (platform, MANIFEST_METRIC[platform]))
    if is_placeholder(m.get("creator")):
        errs.append("creator 缺失或占位")
    sd = m.get("samples_dir")
    if not isinstance(sd, str) or not sd.strip():
        errs.append("samples_dir 缺失")

    videos = m.get("videos")
    if not isinstance(videos, list) or not videos:
        errs.append("videos 须为非空数组")
        videos = []
    ranks = []
    for i, v in enumerate(videos):
        if not isinstance(v, dict):
            errs.append("videos[%d] 须为对象" % i)
            continue
        r = v.get("rank")
        if isinstance(r, bool) or not isinstance(r, int) or r < 1:
            errs.append("videos[%d].rank 须为正整数" % i)
        else:
            ranks.append(r)
        if v.get("status") not in ("ok", "failed"):
            errs.append("videos[%d].status 须为 ok 或 failed" % i)
        if v.get("status") == "ok" and (not isinstance(v.get("file"), str) or not v["file"]):
            errs.append("videos[%d] 为 ok 但缺 file" % i)
        if not isinstance(v.get("url"), str) or not v["url"]:
            errs.append("videos[%d] 缺 url" % i)
    if len(set(ranks)) != len(ranks):
        errs.append("rank 不得重复")
    if errs:
        return None, None, errs

    manifest_dir = os.path.realpath(os.path.dirname(os.path.abspath(manifest_path)))
    root = os.path.realpath(os.path.join(manifest_dir, sd))
    try:
        inside = os.path.commonpath([manifest_dir, root]) == manifest_dir
    except ValueError:
        inside = False
    if not inside:
        return None, None, ["samples_dir 越出样本清单所在目录"]
    if not os.path.isdir(root):
        return None, None, ["samples_dir 不存在或不是目录"]

    selected, excluded, hashes = [], [], {}
    downloaded = sum(1 for v in videos if v["status"] == "ok")
    for v in sorted(videos, key=lambda x: x["rank"]):
        rank = v["rank"]
        if v["status"] == "failed":
            excluded.append({"rank": rank, "reason": "下载失败（见清单 error）"})
            continue
        ref = v["file"]
        if "\x00" in ref:
            excluded.append({"rank": rank, "reason": "文件名含 NUL"}); continue
        if _url_like(ref):
            excluded.append({"rank": rank, "reason": "链接不作为本地样本"}); continue
        if os.path.isabs(ref):
            excluded.append({"rank": rank, "reason": "不接受绝对路径"}); continue
        norm = os.path.normpath(ref)
        if norm != ref or norm == ".." or norm.startswith(".." + os.sep):
            excluded.append({"rank": rank, "reason": "不是正常相对路径"}); continue
        joined = os.path.join(root, ref)
        if os.path.islink(joined):
            excluded.append({"rank": rank, "reason": "软链不接受"}); continue
        if not os.path.isfile(joined):
            excluded.append({"rank": rank, "reason": "文件不存在或不是普通文件"}); continue
        real = os.path.realpath(joined)
        try:
            inside = os.path.commonpath([root, real]) == root
        except ValueError:
            inside = False
        if not inside:
            excluded.append({"rank": rank, "reason": "越出样本目录"}); continue
        info, perr = probe_video(real)
        if info is None:
            excluded.append({"rank": rank, "reason": "不可探测/不可解码视频"}); continue
        ok, derr = decode_first_frame(real)
        if not ok:
            excluded.append({"rank": rank, "reason": "首帧不可解码"}); continue
        h = file_sha256(real)
        if h in hashes:
            excluded.append({"rank": rank, "reason": "内容重复（与排名 %d 相同）" % hashes[h]["rank"]})
            continue
        hashes[h] = {"rank": rank, "path": real}
        selected.append({"rank": rank, "path": real, "width": info.get("width"),
                         "height": info.get("height"), "hash": h})

    report = {"manifest": os.path.basename(manifest_path), "platform": platform,
              "metric": metric, "downloaded": downloaded,
              "denominator": len(selected), "selected": selected, "excluded": excluded}
    return root, report, []


def cmd_candidate_init(a):
    if getattr(a, "from_manifest", None):
        return cmd_candidate_init_from_manifest(a)
    tmpl = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "templates", "候选骨架.json")
    c = read_json(tmpl)
    c["slug"] = a.slug
    c["created"] = date.today().isoformat()
    out = getattr(a, "out", None) or a.file
    write_json(out, c)
    print("CANDIDATE_INIT_OK slug=%s out=%s" % (a.slug, out))
    return 0


def cmd_candidate_init_from_manifest(a):
    """从下载端样本清单初始化候选；0 份不落空候选，1 份只作单片候选。"""
    out = getattr(a, "out", None) or a.file
    root, report, errs = _manifest_samples(a.from_manifest)
    if errs:
        print("MANIFEST_INVALID: " + "；".join(errs), file=sys.stderr)
        return 2
    sel = report["selected"]
    report["status"] = "empty" if not sel else ("single" if len(sel) == 1 else "ok")
    if not sel:
        print("CANDIDATE_INIT_EMPTY: 清单内无合格样本，不生成空候选"
              "（下载成功 %d；实际分母 0）" % report["downloaded"], file=sys.stderr)
        print(json.dumps(report, ensure_ascii=False))
        return 2

    tmpl_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "templates", "候选骨架.json")
    c = read_json(tmpl_path)
    c["slug"] = a.slug
    c["created"] = date.today().isoformat()
    base_dir = os.path.dirname(os.path.abspath(out))
    c["source_samples"] = [os.path.relpath(x["path"], base_dir) for x in sel]
    lines = ["样本来源清单：%s（平台=%s，口径=%s）" %
             (os.path.basename(a.from_manifest), report["platform"],
              "播放量" if report["metric"] == "play" else "点赞数"),
             "实际分母：%d（去重排坏后的入选数）；下载成功 %d 条；排除 %d 条。" %
             (report["denominator"], report["downloaded"], len(report["excluded"])),
             "入选：rank %s" % "、".join(str(x["rank"]) for x in sel),
             "排除：%s" % ("；".join("rank %d %s" % (x["rank"], x["reason"])
                                     for x in report["excluded"]) or "无"),
             "候选只完成样本初始化；五轮拆解、双试片、人工语义审核与用户明确同意仍须完成。"]
    if len(sel) == 1:
        lines.append("单片提示：仅 1 份样本，禁止跨片归纳；strict 校验会要求至少 2 份。")
    c["notes"] = "\n".join(lines)
    write_json(out, c)
    print("CANDIDATE_INIT_FROM_MANIFEST slug=%s out=%s selected=%d denominator=%d" %
          (a.slug, out, len(sel), report["denominator"]))
    print(json.dumps(report, ensure_ascii=False))
    return 0


def is_impl_candidate(c):
    """候选是否声明了统一实现参数协议（v0.3 + implementation 键）。"""
    return c.get("schema_version") == CANDIDATE_SCHEMA_V03 and "implementation" in c


def _impl_num(v, lo, hi):
    """严格数值检查：拒绝布尔/NaN/inf/非数/越界。"""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    f = float(v)
    if math.isnan(f) or math.isinf(f):
        return False
    return lo <= f <= hi


def validate_implementation(impl, c, base_dir=".", strict=False):
    """校验候选 implementation（video-style/1）。返回错误列表。

    - 键集合与子键集合精确相等（缺字段/多余字段必拦）
    - 数值严格检查（布尔/NaN/inf/负数/越界拒绝）
    - easing 须在白名单；bindings 为可选非空字符串对映射（空对象允许）
    - strict 模式额外要求：每个分组附 evidence_ref 指向真实证据（12 维实测
      项或特征 ID），bindings 键须命中 features 或 dimensions 中的语义标签
    """
    errs = []
    if not isinstance(impl, dict):
        return ["implementation 须为对象（当前 %s）" % type(impl).__name__]
    top = set(IMPL_KEYS) | {"bindings"}
    missing = sorted(top - set(impl))
    extra = sorted(set(impl) - top)
    if missing:
        errs.append("implementation 缺字段: %s" % ", ".join(missing))
    if extra:
        errs.append("implementation 多余字段: %s" % ", ".join(extra))

    # 结构：证据引用（可选，键 evidence_ref 不占 IMPL_KEYS 槽位）
    evidence_refs = impl.get("evidence_ref") if isinstance(impl.get("evidence_ref"), dict) else {}
    for grp in IMPL_ORDER:
        g = impl.get(grp)
        if not isinstance(g, dict):
            if grp not in missing:
                errs.append("implementation.%s 须为对象" % grp)
            continue
        keys = set(IMPL_KEYS[grp])
        sub_missing = sorted(keys - set(g))
        sub_extra = sorted(set(g) - keys - {"evidence_ref"})
        if sub_missing:
            errs.append("implementation.%s 缺字段: %s" % (grp, ", ".join(sub_missing)))
        if sub_extra:
            errs.append("implementation.%s 多余字段: %s" % (grp, ", ".join(sub_extra)))
        for k, (lo, hi) in IMPL_RANGES[grp].items():
            v = g.get(k)
            if not _impl_num(v, lo, hi):
                errs.append("implementation.%s.%s=%r 须为 %g..%g 数值（拒布尔/NaN/负数/越界）"
                            % (grp, k, v, lo, hi))
        easing = g.get("easing")
        if "easing" in keys and easing not in EASINGS:
            errs.append("implementation.animation.easing=%r 须为 %s 之一"
                        % (easing, "/".join(EASINGS)))
        # 字号/布局语义约束：titleSize ≥ bodySize（1080p 逻辑 px）
        if grp == "typography":
            ts, bs = g.get("titleSize"), g.get("bodySize")
            if _impl_num(ts, 1, 1080) and _impl_num(bs, 1, 1080) and ts < bs:
                errs.append("implementation.typography.titleSize(%s) 须 ≥ bodySize(%s)"
                            % (ts, bs))
        # 节奏语义约束：min ≤ max
        if grp == "rhythm":
            mn, mx = g.get("minShotDuration"), g.get("maxShotDuration")
            if _impl_num(mn, 0.1, 120) and _impl_num(mx, 0.1, 300) and mn > mx:
                errs.append("implementation.rhythm.minShotDuration(%s) 须 ≤ maxShotDuration(%s)"
                            % (mn, mx))
        if strict and grp in IMPL_EVIDENCE_DIM and "evidence_ref" in g:
            ref = g["evidence_ref"]
            if not isinstance(ref, str) or not ref.strip():
                errs.append("implementation.%s.evidence_ref 须为非空字符串" % grp)
            else:
                dims = c.get("dimensions", {})
                feats = c.get("features", [])
                dim_hit = any(d.get("evidence_id") == ref for d in dims.values() if isinstance(d, dict))
                feat_hit = any(f.get("id") == ref for f in feats if isinstance(f, dict))
                if not (dim_hit or feat_hit):
                    errs.append("implementation.%s.evidence_ref=%r 未命中候选证据（12 维 evidence_id 或特征 ID）"
                                % (grp, ref))
        if strict and grp in IMPL_EVIDENCE_DIM and "evidence_ref" not in g:
            errs.append("implementation.%s 缺 evidence_ref（参数依据，须指向候选证据）" % grp)

    bindings = impl.get("bindings")
    if bindings is None:
        pass
    elif not isinstance(bindings, dict):
        errs.append("implementation.bindings 须为对象映射（当前 %s）" % type(bindings).__name__)
    else:
        for k, v in bindings.items():
            if not isinstance(k, str) or not k.strip():
                errs.append("implementation.bindings 键须为非空字符串: %r" % (k,))
            if not isinstance(v, str) or not v.strip():
                errs.append("implementation.bindings[%r] 值须为非空字符串（组件卡名）" % (k,))
        if strict and bindings:
            comp_cards = c.get("component_cards", [])
            for k, v in bindings.items():
                if isinstance(v, str) and v not in comp_cards:
                    errs.append("implementation.bindings[%r] 组件卡 %r 不在候选 component_cards 中" % (k, v))
                if strict and isinstance(k, str) and k.strip():
                    dim_vals = [str(d.get("value", "")) for d in c.get("dimensions", {}).values()
                                if isinstance(d, dict)]
                    feat_desc = [str(f.get("description", "")) for f in c.get("features", [])]
                    if not any(k in t or t in k for t in dim_vals + feat_desc):
                        errs.append("implementation.bindings 键 %r 未命中候选语义（维度值或特征描述），"
                                    "须人工在候选中补对应语义标签" % k)
    return errs


def _round_ok(v):
    if isinstance(v, list):
        return len(v) > 0 and all(not is_placeholder(x) for x in v)
    if isinstance(v, dict):
        return bool(v) and all(not is_placeholder(x) for k, x in v.items()
                               if k not in ("cut_count", "info_event_count"))
    return not is_placeholder(v)


def validate_candidate(c, base_dir=".", mode="strict"):
    """返回 (errors, warnings)。strict=入库门禁；draft=填写中结构检查。"""
    errs, warns = [], []
    strict = (mode == "strict")

    def need(cond, msg, fatal=True):
        if not cond:
            (errs if (fatal or strict) else warns).append(msg)

    need(c.get("schema_version") in (SCHEMA, CANDIDATE_SCHEMA_V03),
         "schema_version 应为 %s 或 %s" % (SCHEMA, CANDIDATE_SCHEMA_V03))
    slug = c.get("slug", "")
    need(bool(SLUG_RE.match(slug or "")), "slug 非法: %r" % slug)
    need(not is_placeholder(c.get("style_name")), "style_name 缺失或占位")
    # 已声明统一实现参数（v0.3 + implementation 键）则无论 draft/strict 都全量校验：
    # 缺字段、多余字段、值域、easing 枚举、bindings 结构一律阻断（缺字段必拦）。
    if c.get("schema_version") == CANDIDATE_SCHEMA_V03 and "implementation" in c:
        if c["implementation"] is None:
            errs.append("schema_version=v0.3 时 implementation 不得为 null；"
                        "未声明请保持 vsa-candidate-v0.2")
        else:
            errs.extend(validate_implementation(c["implementation"], c, base_dir, strict))
    if c.get("schema_version") == SCHEMA and "implementation" in c:
        errs.append("schema_version=%s 候选不得携带 implementation；"
                    "请改用 vsa-candidate-v0.3" % SCHEMA)

    if strict:
        need(c.get("review_status") == "approved", "review_status 须为 approved（用户确认前不入库）")
        need(c.get("approved") is True, "approved 必须为 true（不得字符串/数字）")
        need(not is_placeholder(c.get("reviewer")), "人工审核人必填")
        need(c.get("technical_acceptance") is True, "技术验收证据未确认（technical_acceptance 非 true）")
        need(not is_placeholder(c.get("manual_review_note")), "人工审核记录必填")
    else:
        need(c.get("review_status") in REVIEW_STATUS, "review_status 枚举非法")

    rounds = c.get("rounds", {})
    need(set(rounds) == set(ROUND_KEYS), "五轮键必须精确为 R1–R5，当前=%s" % sorted(rounds))
    for k in ROUND_KEYS:
        need(_round_ok(rounds.get(k)), "轮次 %s 未填写或占位" % k)

    dims = c.get("dimensions", {})
    need(set(dims) == set(DIMENSION_KEYS), "12 维键必须精确匹配，缺=%s 多=%s" %
         (sorted(set(DIMENSION_KEYS) - set(dims)), sorted(set(dims) - set(DIMENSION_KEYS))))
    seen_evidence = {}
    for k in DIMENSION_KEYS:
        d = dims.get(k)
        if not isinstance(d, dict):
            errs.append("维度 %s 结构错误" % k); continue
        need(d.get("classification") in CLASSIFICATIONS, "维度 %s 分类非法" % k)
        need(not is_placeholder(d.get("value")), "维度 %s 值为占位" % k)
        if d.get("classification") == "实测":
            for fld in ("evidence_id", "timecode"):
                need(not is_placeholder(d.get(fld)), "维度 %s 实测项缺 %s" % (k, fld))
            key = (d.get("evidence_id"), d.get("timecode"))
            if key[0] and key[1]:
                if key in seen_evidence:
                    errs.append("证据 ID+时码重复：%s 与 %s 同为 %s" % (seen_evidence[key], k, key))
                seen_evidence[key] = k

    feats = c.get("features", [])
    scopes = set()
    feat_ids = set()
    for i, f in enumerate(feats):
        if not isinstance(f, dict):
            errs.append("特征 %d 结构错误" % (i + 1)); continue
        need(not is_placeholder(f.get("description")), "特征 %d 描述占位" % (i + 1))
        need(f.get("scope") in SCOPES, "特征 %d scope 非法" % (i + 1))
        need(f.get("classification") in CLASSIFICATIONS, "特征 %d 分类非法" % (i + 1))
        fid = f.get("id")
        need(isinstance(fid, str) and bool(fid.strip()) and not is_placeholder(fid),
             "特征 %d 缺 id（必填且唯一）" % (i + 1))
        if fid in feat_ids:
            errs.append("特征 ID 重复: %s" % fid)
        feat_ids.add(fid)
        if f.get("classification") == "实测":
            for fld in ("evidence_id", "timecode"):
                need(not is_placeholder(f.get(fld)), "特征 %d 实测项缺 %s" % (i + 1, fld))
            key = (f.get("evidence_id"), f.get("timecode"))
            if key[0] and key[1]:
                if key in seen_evidence:
                    errs.append("证据 ID+时码重复：%s 与特征 %s 同为 %s" % (seen_evidence[key], fid, key))
                seen_evidence[key] = "特征" + str(fid)
        scopes.add(f.get("scope"))
    # draft/单片：不因样本数、缺稳定/条件/偶然项报错；strict 才强制跨片与至少 1 稳定项
    if strict:
        need("稳定" in scopes, "缺少稳定类特征（跨片归纳须至少 1 项稳定项）")

    samples = c.get("source_samples", [])
    if strict:
        need(isinstance(samples, list) and len(samples) >= 2,
             "至少 2 份不同源样本（当前 %d）" % (len(samples) if isinstance(samples, list) else 0))
    if isinstance(samples, list):
        if strict:
            hashes = {}
            for s in samples:
                p = resolve_ref(base_dir, s)
                need(p is not None and os.path.isfile(p), "样本文件不存在: %s" % s)
                if p and os.path.isfile(p):
                    hh = file_sha256(p)
                    need(hh not in hashes,
                         "样本内容重复（不同路径但内容相同）: %s 与 %s" % (hashes.get(hh), s))
                    hashes[hh] = s
            need(len(hashes) >= 2, "至少 2 份不同内容样本（当前 %d）" % len(hashes))
        else:
            uniq = set(x for x in samples if isinstance(x, str))
            need(len(uniq) >= 2, "源样本重复：不同样本数 < 2")

    r3 = rounds.get("R3_逐秒", {})
    r4 = rounds.get("R4_关键帧", {})
    if isinstance(r3, dict):
        st = resolve_ref(base_dir, r3.get("secondtable_ref"))
        need(st is not None, "R3 逐秒表引用缺失")
        if strict:
            need(st is not None and os.path.isfile(st) and os.path.getsize(st) > 0,
                 "逐秒表不存在或为空: %s" % r3.get("secondtable_ref"))
        for fld in ("cut_count", "info_event_count"):
            v = r3.get(fld)
            need(isinstance(v, int) and not isinstance(v, bool) and v >= 0,
                 "R3 %s 须非负整数且切镜/信息事件分计" % fld)
    if isinstance(r4, dict):
        kf = resolve_ref(base_dir, r4.get("keyframes_ref"))
        if strict:
            need(kf is not None and os.path.isfile(kf) and os.path.getsize(kf) > 0,
                 "关键帧表不存在或为空: %s" % r4.get("keyframes_ref"))

    tokens = c.get("tokens", {})
    need(set(tokens) == set(TOKEN_KEYS), "theme 必须精确七色扁平键")
    for k in TOKEN_KEYS:
        v = tokens.get(k)
        need(isinstance(v, str) and bool(HEX_RE.match(v or "")), "tokens.%s 须 #RRGGBB" % k)

    need(not is_placeholder(c.get("fonts")), "字体说明（fonts）必填")
    need(bool(c.get("component_cards")) and all(not is_placeholder(x) for x in c["component_cards"]),
         "组件卡清单为空或占位")
    anims = c.get("animation_specs", [])
    need(bool(anims), "动效清单为空")
    for i, an in enumerate(anims):
        if not isinstance(an, dict):
            errs.append("动效 %d 结构错误" % (i + 1)); continue
        for fld in ("component", "trigger", "duration", "easing", "enter", "exit"):
            need(not is_placeholder(an.get(fld)), "动效 %d 缺 %s" % (i + 1, fld))

    rules = c.get("rules", [])
    need(len(rules) == 14, "执行规范须 14 项（当前 %d）" % len(rules))
    if strict:
        rnames = [r.get("name") for r in rules if isinstance(r, dict)]
        need(len(rnames) == len(set(rnames)), "严格模式执行规范名称不得重复")
    for i, r in enumerate(rules):
        if not isinstance(r, dict):
            errs.append("执行规范 %d 结构错误" % (i + 1)); continue
        need(not is_placeholder(r.get("name")), "执行规范 %d 缺 name" % (i + 1))
        for fld in RULE_KEYS:
            need(not is_placeholder(r.get(fld)), "执行规范 %d(%s) 缺 %s" % (i + 1, r.get("name"), fld))
    need(c.get("anti_examples_checked") is True, "反例清单未自查")

    if strict:
        for key, aspect in (("pilot_horizontal", "landscape"), ("pilot_vertical", "portrait")):
            p = resolve_ref(base_dir, c.get(key))
            need(p is not None and os.path.isfile(p), "%s 试片文件不存在" % key)
            if p and os.path.isfile(p):
                info, perr = probe_video(p)
                need(info is not None, "%s 不可解码: %s" % (key, perr))
                if info:
                    w, h = info["width"], info["height"]
                    ok = (w > h) if aspect == "landscape" else (h > w)
                    need(ok, "%s 方向错误：%dx%d（应为 %s）" % (key, w, h, aspect))
                ok2, derr = decode_first_frame(p)
                need(ok2, "%s 首帧解码失败（非真实可播试片）: %s" % (key, derr))
        priv = resolve_ref(base_dir, c.get("private_evidence_root"))
        need(priv is not None and os.path.isdir(priv), "私有证据目录不存在（隔离要求）")

    score = c.get("score", {})
    need(set(score) == set(SCORE_MAX), "评分项键须为 9 项原权重键")
    for k, mx in SCORE_MAX.items():
        v = score.get(k)
        need(isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= mx,
             "评分 %s 须 0..%d 整数（拒负数/布尔）" % (k, mx))
    return errs, warns


def cmd_validate(a):
    c = read_json(a.file)
    errs, warns = validate_candidate(c, os.path.dirname(os.path.abspath(a.file)), a.mode)
    print(json.dumps({"file_ref": a.file, "mode": a.mode, "errors": errs,
                      "warnings": warns, "pass": not errs}, ensure_ascii=False, indent=2))
    return 0 if not errs else 1


def score_result(c):
    sc = c.get("score", {})
    errs, total = [], 0
    for k, mx in SCORE_MAX.items():
        v = sc.get(k)
        if not isinstance(v, int) or isinstance(v, bool):
            errs.append("评分项 %s 缺失/非整数/布尔" % k); continue
        if v < 0 or v > mx:
            errs.append("评分项 %s=%s 超出 0..%d" % (k, v, mx))
        total += v
    if len(sc) != len(SCORE_MAX):
        errs.append("评分项数量=%d，应为 %d" % (len(sc), len(SCORE_MAX)))
    band = "通过" if total >= 90 else "待补复评" if total >= 80 else "大修" if total >= 70 else "不通过"
    return total, band, errs


def print_score_views(c, total, band, view):
    rows = sorted(SCORE_MAX.items(), key=lambda kv: (-kv[1], kv[0]))
    table = ["# 评分总表（满分 100）", "", "| 评分项 | 满分 | 得分 |", "|---|---|---|"]
    detail = ["# 评分子表（按权重分组）", ""]
    for k, mx in rows:
        table.append("| %s | %d | %d |" % (k, mx, c["score"].get(k, 0)))
    table.append("| **合计** | **100** | **%d** |" % total)
    table.append("")
    table.append("分档：%s（90+通过 / 80+待补 / 70+大修 / <70不通过）" % band)
    table.append("")
    table.append("说明：语义评分由人工负责；CLI 只做算术校验与分档，不生成或冒充实测评分。")
    for mx in sorted(set(SCORE_MAX.values()), reverse=True):
        group = [k for k, m in SCORE_MAX.items() if m == mx]
        detail.append("## %d 分组" % mx)
        detail.append("")
        for k in group:
            detail.append("- %s：%d / %d" % (k, c["score"].get(k, 0), mx))
        detail.append("")
    if view in ("table", "both"):
        print("\n".join(table))
    if view in ("detail", "both"):
        print("\n".join(detail))


def cmd_score(a):
    c = read_json(a.file)
    total, band, errs = score_result(c)
    print_score_views(c, total, band, a.view)
    print(json.dumps({"total": total, "band": band, "errors": errs,
                      "pass_arithmetic": not errs, "pass_gate": not errs and total >= 90},
                     ensure_ascii=False, indent=2))
    return 0 if (not errs and total >= 90) else 1


def cmd_status(a):
    c = read_json(a.file)
    base = os.path.dirname(os.path.abspath(a.file))
    errs, warns = validate_candidate(c, base, "draft")
    total, band, se = score_result(c)
    print("== 候选状态（draft 结构检查；语义评分由人工负责）==")
    print("slug: %s | 风格: %s | 审核状态: %s" % (c.get("slug"), c.get("style_name"), c.get("review_status")))
    print("五轮: %d/5 | 12维: %d/12 | 样本: %d（需>=2）| 执行规范: %d/14" %
          (len(c.get("rounds", {})), len(c.get("dimensions", {})),
           len(c.get("source_samples", [])), len(c.get("rules", []))))
    print("评分(人工): %d/100 → %s（算术校验: %s）" % (total, band, "OK" if not se else se))
    print("结构问题: %d；提示: %d" % (len(errs), len(warns)))
    for e in errs[:12]:
        print("  - " + e)
    return 0


def cmd_wizard(a):
    print("== 候选引导界面（其余字段请按模板人工填写）==")
    slug = input("slug: ").strip()
    c = read_json(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "..", "templates", "候选骨架.json"))
    c["slug"] = slug
    c["created"] = date.today().isoformat()
    c["style_name"] = input("风格中文名: ").strip()
    c["review_status"] = "draft"
    c["reviewer"] = input("审核人（可后填）: ").strip()
    for i in range(2):
        c["source_samples"][i] = input("源样本 %d 路径（相对本候选文件）: " % (i + 1)).strip()
    c["pilot_horizontal"] = input("横版试片路径: ").strip()
    c["pilot_vertical"] = input("竖版试片路径: ").strip()
    write_json(a.out, c)
    print("WIZARD_OK out=%s（其余字段请按模板人工填写）" % a.out)
    return 0


def build_docs(c, reviewer, total, band, version):
    rounds = c["rounds"]
    rlines = []
    for k in ROUND_KEYS:
        v = rounds[k]
        if isinstance(v, list):
            text = "；".join(str(x) for x in v)
        elif isinstance(v, dict):
            text = "\n".join("- %s: %s" % (kk, vv) for kk, vv in v.items()
                             if kk not in ("secondtable_ref", "keyframes_ref"))
            if not text:
                text = "原始记录仅存于候选档案，执行时按下方证据编号和规则复核。"
        else:
            text = str(v)
        rlines.append("### %s\n\n%s\n" % (k, text))
    dlines = ["| 维度 | 分类 | 结论 | 证据ID | 时码 |", "|---|---|---|---|---|"]
    for k in DIMENSION_KEYS:
        d = c["dimensions"][k]
        dlines.append("| %s | %s | %s | %s | %s |" %
                      (k, d["classification"], d["value"], d.get("evidence_id", ""), d.get("timecode", "")))
    flines = ["| 特征 | 类别 | 分类 | 证据ID | 时码 |", "|---|---|---|---|---|"]
    for f in c["features"]:
        flines.append("| %s | %s | %s | %s | %s |" %
                      (f["description"], f["scope"], f["classification"],
                       f.get("evidence_id", ""), f.get("timecode", "")))
    rulelines = []
    for i, r in enumerate(c["rules"], 1):
        rulelines.append("### %d. %s\n\n- 规则：%s\n- 适用条件：%s\n- 禁项：%s\n- 横版布局：%s\n- 竖版布局：%s\n" %
                         (i, r["name"], r["rule"], r["applies_when"], r["forbids"],
                          r["horizontal"], r["vertical"]))
    animlines = ["| 组件卡 | 触发 | 时长 | 缓动 | 入场 | 出场 |", "|---|---|---|---|---|---|"]
    for x in c["animation_specs"]:
        animlines.append("| %s | %s | %s | %s | %s | %s |" %
                         (x["component"], x["trigger"], x["duration"], x["easing"], x["enter"], x["exit"]))
    scorelines = ["| 评分项 | 满分 | 得分 |", "|---|---|---|"]
    for k, mx in SCORE_MAX.items():
        scorelines.append("| %s | %d | %d |" % (k, mx, c["score"][k]))
    scorelines.append("| **合计** | **100** | **%d** |" % total)
    fonts = c["fonts"]
    if isinstance(fonts, dict):
        fonttxt = "\n".join("- %s: %s" % (k, v) for k, v in fonts.items())
    else:
        fonttxt = str(fonts)
    common_head = "# %s · %s\n\n> 本文件由 CLI 从候选字段生成，不含本机绝对路径与私有材料。\n" % (c["style_name"], version)
    brief = common_head + """
## 定位
%s

## 核心辨识（稳定项）
%s

## 色板
theme.json 七色扁平键，制作端动态读取。

## 字体
%s

## 组件卡
%s

## 动效总纲
%s

## 审核
%s · %s · %s 分 · %s
""" % (rounds["R1_整片"],
       "；".join(f["description"] for f in c["features"] if f["scope"] == "稳定"),
       fonttxt, "、".join(c["component_cards"]),
       "；".join("%s(%s)" % (x["component"], x["trigger"]) for x in c["animation_specs"]),
       reviewer, date.today().isoformat(), total, band)
    full = common_head + """
## 五轮结论
%s
## 十二维拆解
%s
## 跨片归纳
%s
## 色板与字体
- theme.json：page/surface/field/text/muted/accent/border（七色扁平键）
%s
## 组件卡与动效
%s
## 执行规范（14 项 · 具体规则）
%s
## 反例与门禁
- 反例清单已自查：%s
- 技术验收证据：%s；人工审核记录：%s
- 硬错误与未验证项：按 14 项执行规范逐条判定，未通过不得登记
## 评分（人工语义评分，9 项原权重）
%s
## 版本与回滚
- 版本：%s · 日期：%s
""" % ("\n".join(rlines), "\n".join(dlines), "\n".join(flines), fonttxt,
       "\n".join(animlines), "\n".join(rulelines),
       "是" if c.get("anti_examples_checked") else "否",
       "已确认" if c.get("technical_acceptance") else "未确认",
       c.get("manual_review_note", ""), "\n".join(scorelines),
       version, date.today().isoformat())
    animdoc = "# 组件卡与动效清单 · %s\n\n> 组件名复用现有组件库，禁止杜撰 API。\n\n%s\n" % (
        c["style_name"], "\n".join(animlines))
    for doc in (brief, full, animdoc):
        if STRICT_PLACEHOLDER_RE.search(doc):
            raise ValueError("生成文档残留占位符，拒绝写入")
    impl = is_impl_candidate(c)
    style = build_style_json(c, version) if impl else None
    impl_doc = build_impl_doc(c, version) if impl else ""
    # 只检查实际交付的内容，候选档案本身必须有样本路径。
    exported = "\n".join((brief, full, animdoc, impl_doc, json.dumps(style, ensure_ascii=False)))
    if re.search(r"file://|/Users/|/home/|~/|\.\./|(?<!\w)[a-z]:[\\/]"
                 r"|[\w.-]+/[\w./-]+\.(?:md|py|svg|png|jpe?g|mp4|json|wav|csv)\b"
                 r"|!?\[[^\]]*\]\((?!#|https?://)[^)]+\)", exported, re.I):
        raise ValueError("风格含外部引用，请将规则和示例写入规范，私有证据留在候选档案中")
    return brief, full, animdoc, style, impl_doc


def cmd_register(a):
    c = read_json(a.candidate)
    base = os.path.dirname(os.path.abspath(a.candidate))
    errors = []
    cerr, _ = validate_candidate(c, base, "strict")
    errors.extend(cerr)
    total, band, serr = score_result(c)
    errors.extend(serr)
    if total < 90:
        errors.append("总分 %d < 90，不得登记" % total)
    if not a.approve:
        errors.append("缺少显式 --approve，不得登记")
    if c.get("approved") is not True:
        errors.append("candidate.approved 非 true，不得登记")
    if c.get("review_status") != "approved":
        errors.append("用户确认前不得入库")
    reviewer = a.reviewer or c.get("reviewer") or ""
    if is_placeholder(reviewer):
        errors.append("审核人为空")
    if c.get("reviewer") and reviewer.strip() != c["reviewer"].strip():
        errors.append("--reviewer 与候选不一致")
    slug = c.get("slug", "")
    root = os.path.realpath(a.styles)
    target = os.path.realpath(os.path.join(root, slug))
    if os.path.commonpath([root, target]) != root:
        errors.append("路径穿越：目标不在 styles 根内")
    if os.path.islink(os.path.join(root, slug)):
        errors.append("目标目录为软链，拒绝: styles/%s" % slug)
    if os.path.exists(target):
        errors.append("目标目录已存在，拒绝覆盖: styles/%s/" % slug)
    if os.path.exists(os.path.join(root, slug + ".md")):
        errors.append("同名风格定义 styles/%s.md 已存在，拒绝撞名" % slug)
    version = c.get("version") or "v0.1"
    if errors:
        print("REGISTER_BLOCKED:\n  - " + "\n  - ".join(errors), file=sys.stderr)
        return 2
    try:
        brief, full, animdoc, style, impl_doc = build_docs(c, reviewer, total, band, version)
    except ValueError as e:
        print("REGISTER_BLOCKED: " + str(e), file=sys.stderr)
        return 2
    os.makedirs(target, exist_ok=False)
    write_json(os.path.join(target, "theme.json"), {k: c["tokens"][k] for k in TOKEN_KEYS})
    write_text(os.path.join(target, "规范简版.md"), brief)
    write_text(os.path.join(target, "规范完整.md"), full)
    write_text(os.path.join(target, "组件动效清单.md"), animdoc)
    # 统一实现参数（v0.3 + implementation）：扩展输出 style.json 与 技术实现规范.md；
    # 旧候选（v0.2 / 未声明）不生成，保持五文件协议与 v0.3 收据不变。
    impl_mode = style is not None
    if impl_mode:
        write_json(os.path.join(target, "style.json"), style)
        write_text(os.path.join(target, "技术实现规范.md"), impl_doc)
    # 收据：只含脱敏摘要，不含任何本机绝对路径/样本路径/私有目录
    receipt = {"schema": "vsa-receipt-v0.4" if impl_mode else "vsa-receipt-v0.3",
               "slug": slug, "style_name": c["style_name"],
               "version": version, "date": date.today().isoformat(), "score": total,
               "band": band, "approved": True, "reviewed_by": reviewer,
               "rehearsal": bool(getattr(a, "rehearsal", False)),
               "artifact_hint": "styles/" + slug + "/",
               **({"impl_schema": IMPL_SCHEMA,
                   "extras": ["style.json", "技术实现规范.md"]} if impl_mode else {}),
               "evidence_summary": {"measured": sum(1 for d in c["dimensions"].values()
                                    if d["classification"] == "实测"),
                                    "stable": sum(1 for f in c["features"] if f["scope"] == "稳定")}}
    write_json(os.path.join(target, "_registration.json"), receipt)
    print("REGISTER_OK slug=%s version=%s score=%d" % (slug, version, total))
    return 0


def build_style_json(c, version):
    """从候选 implementation 生成统一机器接口 style.json（video-style/1）。

    分组内的 evidence_ref 只进 技术实现规范.md，不进机器接口；bindings 为空映射
    也按顶层键输出（协议允许空对象）。
    """
    impl = c["implementation"]
    out = {"schema": IMPL_SCHEMA, "slug": c["slug"], "version": version}
    for grp in IMPL_ORDER:
        g = dict(impl[grp])
        g.pop("evidence_ref", None)
        out[grp] = g
    out["bindings"] = impl.get("bindings") or {}
    return out


def build_impl_doc(c, version):
    """生成 技术实现规范.md：参数表（含依据）、动效、绑定、适用条件与验收边界。"""
    impl = c["implementation"]
    lines = ["# 技术实现规范 · %s · %s" % (c["style_name"], version), "",
             "> 由 CLI 从候选 implementation（%s）生成；evidence_ref 指向候选"
             " 12 维实测项或特征 ID，是参数依据，不进入 style.json。" % IMPL_SCHEMA, ""]
    lines += ["## 参数表（1080p 逻辑 px · 时长秒）", "",
              "| 分组 | 参数 | 值 | 依据 | 约束范围 |", "|---|---|---|---|---|"]
    for grp in IMPL_ORDER:
        g = impl[grp]
        for k in IMPL_KEYS[grp]:
            if k == "easing":
                lines.append("| %s | %s | %s | %s | %s |" %
                             (grp, k, g.get(k), g.get("evidence_ref", ""),
                              "/".join(EASINGS)))
                continue
            lo, hi = IMPL_RANGES[grp][k]
            lines.append("| %s | %s | %s | %s | %s..%s |" %
                         (grp, k, g.get(k), g.get("evidence_ref", ""), lo, hi))
    lines += ["", "## 动效语义（来自候选 animation_specs，供人工与参数表互相核对）", "",
              "| 组件卡 | 触发 | 时长 | 缓动 |", "|---|---|---|---|"]
    for x in c.get("animation_specs", []):
        if isinstance(x, dict):
            lines.append("| %s | %s | %s | %s |" %
                         (x.get("component", ""), x.get("trigger", ""),
                          x.get("duration", ""), x.get("easing", "")))
    lines += ["", "## 组件绑定（bindings）", ""]
    bindings = impl.get("bindings") or {}
    if bindings:
        lines += ["| 语义标签 | 组件卡 |", "|---|---|"]
        for k, v in bindings.items():
            lines.append("| %s | %s |" % (k, v))
    else:
        lines.append("空映射（本风格暂未绑定组件卡；制作端按规范文档语义落卡）。")
    lines += ["", "## 适用条件（来自候选 14 项执行规范）", ""]
    for r in c.get("rules", []):
        if isinstance(r, dict):
            lines.append("- %s：适用 %s；禁 %s" %
                         (r.get("name", ""), r.get("applies_when", ""), r.get("forbids", "")))
    lines += ["", "## 验收与边界", "",
              "- 技术验收：候选 technical_acceptance=%s 为候选自申报值，须由人工与制作端实际验收确认；"
              "试片方向与首帧解码的严格模式校验仅在登记（register）环节执行，preview 预演不含试片校验。"
              % ("true" if c.get("technical_acceptance") else "false"),
              "- 缺能力路线（人工语义）：camera 缩放仅对分镜显式声明 shot.camera 的镜头推近，"
              "未声明镜头不缩放；制作端尚不能自动落地的参数必须在此列明缺口，由人工在"
              " 规范完整.md 记录回退策略；CLI 不自动生成、不得以默认参数冒充完整风格。",
              "- 触发语义：以候选 animation_specs 与上方参数表为准；两处冲突以候选为准并"
              " 人工复核后再登记。"]
    doc = "\n".join(lines) + "\n"
    if STRICT_PLACEHOLDER_RE.search(doc):
        raise ValueError("技术实现规范生成残留占位符，拒绝写入")
    return doc


def cmd_rollback(a):
    root = os.path.realpath(a.styles)
    slug = a.slug
    if not SLUG_RE.match(slug or ""):
        print("ROLLBACK_BLOCKED: slug 非法", file=sys.stderr); return 2
    target = os.path.join(root, slug)
    if os.path.commonpath([root, os.path.realpath(target)]) != root:
        print("ROLLBACK_BLOCKED: 路径穿越", file=sys.stderr); return 2
    if os.path.islink(target):
        print("ROLLBACK_BLOCKED: 目标为软链，拒绝回滚", file=sys.stderr); return 2
    if not os.path.isdir(target):
        print("ROLLBACK_BLOCKED: 目录不存在 styles/%s/" % slug, file=sys.stderr); return 2
    rp = os.path.join(target, "_registration.json")
    if os.path.islink(rp) or not os.path.isfile(rp):
        print("ROLLBACK_BLOCKED: 缺有效收据或收据为软链", file=sys.stderr); return 2
    try:
        receipt = read_json(rp)
    except (OSError, ValueError) as e:
        print("ROLLBACK_BLOCKED: 收据坏数据: %s" % e, file=sys.stderr); return 2
    if not isinstance(receipt, dict):
        print("ROLLBACK_BLOCKED: 收据非 JSON 对象", file=sys.stderr); return 2
    if receipt.get("schema") not in ("vsa-receipt-v0.2", "vsa-receipt-v0.3", "vsa-receipt-v0.4"):
        print("ROLLBACK_BLOCKED: 非本工具收据", file=sys.stderr); return 2
    if receipt.get("approved") is not True:
        print("ROLLBACK_BLOCKED: 收据 approved 非严格 true", file=sys.stderr); return 2
    if receipt.get("slug") != slug:
        print("ROLLBACK_BLOCKED: 收据 slug 与目录名不一致", file=sys.stderr); return 2
    sc = receipt.get("score")
    if isinstance(sc, bool) or not isinstance(sc, (int, float)) or not (90 <= sc <= 100):
        print("ROLLBACK_BLOCKED: 收据 score 非法", file=sys.stderr); return 2
    for kf in ("style_name", "version"):
        if not isinstance(receipt.get(kf), str) or not receipt[kf].strip():
            print("ROLLBACK_BLOCKED: 收据 %s 缺失" % kf, file=sys.stderr); return 2
    stamp = date.today().isoformat()
    bak = os.path.join(root, slug + ".rolled-back-" + stamp)
    n = 1
    while os.path.exists(bak) or os.path.islink(bak):
        n += 1
        bak = os.path.join(root, slug + ".rolled-back-" + stamp + "-" + str(n))
    os.rename(target, bak)
    print("ROLLBACK_OK slug=%s 备份为 styles/%s/" % (slug, os.path.basename(bak)))
    return 0


def cmd_preview(a):
    """预演导出：未批准候选的完整可读风格包只落演练目录。

    产出 theme.json、规范简版/完整、组件动效清单、style.json、技术实现规范.md、
    _preview.json（approved=false）。不写正式 styles 根、不伪造批准收据；目录名必须
    等于候选 slug（便于制作端按 styles/<slug> 读取），已存在时需显式 --force。
    """
    c = read_json(a.candidate)
    base = os.path.dirname(os.path.abspath(a.candidate))
    if not is_impl_candidate(c):
        print("PREVIEW_FAIL: 候选未声明 implementation（vsa-candidate-v0.3 + implementation 键），"
              "无预演内容", file=sys.stderr)
        return 2
    cerr, _ = validate_candidate(c, base, "draft")
    if cerr:
        print("PREVIEW_BLOCKED:\n  - " + "\n  - ".join(cerr), file=sys.stderr)
        return 2
    total, band, serr = score_result(c)
    if serr:
        print("PREVIEW_BLOCKED: 候选评分不完整，无法生成完整规范:\n  - "
              + "\n  - ".join(serr), file=sys.stderr)
        return 2
    slug = c.get("slug", "")
    out = os.path.realpath(a.out)
    styles_root = os.path.realpath(a.styles) if getattr(a, "styles", "") else None
    if styles_root and os.path.exists(styles_root):
        if os.path.commonpath([styles_root, out]) == styles_root:
            print("PREVIEW_FAIL: 预演目录不得位于正式 styles 根内: %s" % out, file=sys.stderr)
            return 2
    if os.path.basename(out) != slug:
        print("PREVIEW_FAIL: 预演目录名必须等于候选 slug %r（得到 %r），"
              "以保证 styles/<slug> 可读" % (slug, os.path.basename(out)), file=sys.stderr)
        return 2
    if os.path.exists(out) and not a.force:
        print("PREVIEW_FAIL: 预演目录已存在，拒绝覆盖（请换目录或加 --force）: %s" % out,
              file=sys.stderr)
        return 2
    version = c.get("version") or "v0.1"
    reviewer = c.get("reviewer") or ""
    if is_placeholder(reviewer):
        reviewer = "预演（未经用户审核）"
    try:
        brief, full, animdoc, style, impl_doc = build_docs(c, reviewer, total, band, version)
    except ValueError as e:
        print("PREVIEW_BLOCKED: " + str(e), file=sys.stderr)
        return 2
    stage = None
    try:
        os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
        stage = tempfile.mkdtemp(prefix=slug + "-preview-staging-",
                                 dir=os.path.dirname(out) or ".")
        write_json(os.path.join(stage, "theme.json"),
                   {k: c["tokens"][k] for k in TOKEN_KEYS})
        write_text(os.path.join(stage, "规范简版.md"), brief)
        write_text(os.path.join(stage, "规范完整.md"), full)
        write_text(os.path.join(stage, "组件动效清单.md"), animdoc)
        write_json(os.path.join(stage, "style.json"), style)
        write_text(os.path.join(stage, "技术实现规范.md"), impl_doc)
        write_json(os.path.join(stage, "_preview.json"), {
            "schema": "vsa-preview-v0.5", "slug": slug, "version": version,
            "date": date.today().isoformat(), "approved": False,
            "extras": ["theme.json", "规范简版.md", "规范完整.md", "组件动效清单.md",
                       "style.json", "技术实现规范.md"],
            "note": "预演导出：未经用户批准、非入库收据，不得用于生产或登记",
        })
        if os.path.isdir(out):
            # --force 重跑：只覆盖本工具自产文件，不清理目录内外来文件
            for name in os.listdir(stage):
                dst = os.path.join(out, name)
                if os.path.isdir(dst):
                    raise OSError("预演目录内同名路径为目录，拒绝覆盖: %s" % name)
                shutil.move(os.path.join(stage, name), dst)
            os.rmdir(stage)
        else:
            os.rename(stage, out)
        stage = None
    except OSError as e:
        if stage and os.path.isdir(stage):
            shutil.rmtree(stage, ignore_errors=True)
        print("PREVIEW_FAIL: " + str(e), file=sys.stderr)
        return 2
    print("PREVIEW_OK out=%s（预演产物：主题/完整规范/组件清单/参数，无批准收据）" % out)
    return 0


def _frame_times(dur):
    d = float(dur or 0)
    if d <= 0:
        return None
    return {"opening": min(0.5, d * 0.2), "key": d / 2.0, "end": max(0.0, d - 0.2)}


def cmd_export_examples(a):
    """从候选横竖试片导出参考示例：首/中/尾 PNG + 参考短片段 mp4 + manifest。

    门禁：候选 draft 校验通过、review_status=approved、显式 --approve（用户单独
    授权的原创审核通过试片）；只接受候选相对路径，软链/绝对路径/commonpath
    越界一律拒绝；试片画幅必须与 side 一致；styles/<slug> 为软链拒绝。
    暂存目录用 tempfile.mkdtemp 唯一命名，只清理自己创建的文件，绝不清理
    已存在的旧暂存目录或外来文件；目标 examples/ 已存在（含软链）一律拒绝，
    不做重导出、不删除任何已有文件；上级已登记（style.json 或登记收据存在）
    时首次创建 examples 也须与候选 slug/version/参数一致（防串风格）；
    先写暂存再原子改名杜绝部分写入。
    """
    c = read_json(a.candidate)
    base = os.path.dirname(os.path.abspath(a.candidate))
    cerr, _ = validate_candidate(c, base, "draft")
    if cerr:
        print("EXPORT_EXAMPLES_BLOCKED:\n  - " + "\n  - ".join(cerr), file=sys.stderr)
        return 2
    if c.get("review_status") != "approved":
        print("EXPORT_EXAMPLES_BLOCKED: 候选 review_status 非 approved"
              "（参考示例只来自审核通过的试片）", file=sys.stderr)
        return 2
    if not a.approve:
        print("EXPORT_EXAMPLES_BLOCKED: 需显式 --approve（用户单独授权导出参考示例）",
              file=sys.stderr)
        return 2
    slug = c.get("slug", "")
    if not SLUG_RE.match(slug or ""):
        print("EXPORT_EXAMPLES_BLOCKED: slug 非法", file=sys.stderr)
        return 2
    root = os.path.realpath(a.styles)
    slugdir = os.path.join(root, slug)
    if os.path.islink(slugdir):
        print("EXPORT_EXAMPLES_BLOCKED: styles/%s 为软链，拒绝写入" % slug,
              file=sys.stderr)
        return 2
    exdir = os.path.join(slugdir, "examples")
    if os.path.lexists(exdir):
        print("EXPORT_EXAMPLES_BLOCKED: styles/%s/examples/ 已存在，拒绝覆盖"
              "（不做重导出，不删除任何已有文件）" % slug, file=sys.stderr)
        return 2
    # 上级已登记（style.json 或登记收据存在）时，首次创建 examples 也须与候选一致
    if os.path.lexists(os.path.join(slugdir, "style.json")) or \
            os.path.lexists(os.path.join(slugdir, "_registration.json")):
        why = _registered_match_check(c, slug, slugdir)
        if why:
            print("EXPORT_EXAMPLES_BLOCKED: " + why, file=sys.stderr)
            return 2
    sources = {"landscape": c.get("pilot_horizontal"), "portrait": c.get("pilot_vertical")}
    base_real = os.path.realpath(base)
    resolved = {}
    for side, ref in sources.items():
        if not isinstance(ref, str) or os.path.isabs(ref):
            print("EXPORT_EXAMPLES_BLOCKED: %s 试片引用非法或为绝对路径: %r" % (side, ref),
                  file=sys.stderr)
            return 2
        joined = os.path.normpath(os.path.join(base, ref))
        expect = os.path.realpath(joined)
        if expect != joined:
            print("EXPORT_EXAMPLES_BLOCKED: %s 试片路径含软链: %r" % (side, ref),
                  file=sys.stderr)
            return 2
        if os.path.commonpath([base_real, expect]) != base_real:
            print("EXPORT_EXAMPLES_BLOCKED: %s 试片路径越界（候选目录外）: %r"
                  % (side, ref), file=sys.stderr)
            return 2
        if not os.path.isfile(expect):
            print("EXPORT_EXAMPLES_BLOCKED: %s 试片不存在: %r" % (side, ref), file=sys.stderr)
            return 2
        info, perr = probe_video(expect, a.ffprobe)
        if info is None:
            print("EXPORT_EXAMPLES_BLOCKED: %s 试片不可解码: %s" % (side, perr), file=sys.stderr)
            return 2
        w, h = info.get("width") or 0, info.get("height") or 0
        wide = w > h
        if w <= 0 or h <= 0 or (side == "landscape") != wide:
            print("EXPORT_EXAMPLES_BLOCKED: %s 试片画幅与 side 不符: %dx%d"
                  % (side, w, h), file=sys.stderr)
            return 2
        resolved[side] = (expect, info)
    stage = None
    try:
        os.makedirs(os.path.dirname(exdir), exist_ok=True)
        # 唯一暂存目录：不清理任何已存在的目录（旧 .staging 可能含用户文件）
        stage = tempfile.mkdtemp(prefix=slug + "-examples-staging-",
                                 dir=os.path.dirname(exdir))
        items = []
        for side, (src, info) in resolved.items():
            times = _frame_times(info.get("duration"))
            if times is None:
                raise ValueError("%s 试片时长不可得" % side)
            for role, t in times.items():
                outp = os.path.join(stage, "%s-%s-%s.png" % (slug, side, role))
                # 尾帧：d-0.2 可能越过最后一帧 PTS（短试片常见），按 0.75d、d/2 依次回退
                t_cands = [round(t, 3)]
                if role == "end":
                    d = float(info.get("duration") or 0)
                    t_cands += [round(d * 0.75, 3), round(d / 2.0, 3)]
                done, last_err = False, ""
                for tt in t_cands:
                    rc, _, err = run([a.ffmpeg, "-y", "-v", "error", "-ss", str(tt),
                                      "-i", src, "-frames:v", "1", outp])
                    if rc == 0 and os.path.isfile(outp) and os.path.getsize(outp) > 0:
                        done = True
                        break
                    last_err = err.strip()
                if not done:
                    raise ValueError("%s/%s 帧导出失败: %s" % (side, role, last_err))
                items.append({"side": side, "role": role, "file": os.path.basename(outp)})
            mp = os.path.join(stage, "%s-%s-motion.mp4" % (slug, side))
            shutil.copyfile(src, mp)
            items.append({"side": side, "role": "motion", "file": os.path.basename(mp)})
        write_json(os.path.join(stage, "manifest.json"),
                   {"schema": EXAMPLES_SCHEMA, "items": items})
        os.rename(stage, exdir)
        stage = None
    except Exception as e:
        if stage and os.path.isdir(stage):
            shutil.rmtree(stage, ignore_errors=True)
        print("EXPORT_EXAMPLES_BLOCKED: " + str(e), file=sys.stderr)
        return 2
    print("EXPORT_EXAMPLES_OK dir=styles/%s/examples/ items=%d"
          "（每侧 opening/key/end PNG + motion 参考短片段）" % (slug, len(items)))
    return 0


def _registered_match_check(c, slug, slugdir):
    """上级已登记时的一致性校验（防串风格）：style.json 与登记收据必须与
    当前候选 slug/version/参数一致。返回拒绝原因，None 表示一致。"""
    version = c.get("version") or "v0.1"
    style_p = os.path.join(slugdir, "style.json")
    reg_p = os.path.join(slugdir, "_registration.json")
    if not (os.path.isfile(style_p) and os.path.isfile(reg_p)):
        return ("styles/%s 已有部分登记文件但缺 style.json 或登记收据"
                "（旧协议风格或非本工具产物），拒绝写入 examples" % slug)
    try:
        have = read_json(style_p)
        reg = read_json(reg_p)
    except Exception:
        return "styles/%s/style.json 或登记收据不可读，拒绝写入 examples" % slug
    expect = build_style_json(c, version)
    diff = sorted(k for k in set(have) | set(expect)
                  if have.get(k) != expect.get(k))
    if diff:
        return ("styles/%s/style.json 与当前候选参数不一致（防串风格）: %s"
                % (slug, ", ".join(diff)))
    if reg.get("slug") != slug or reg.get("version") != version:
        return ("styles/%s 登记收据与当前候选 slug/version 不一致（防串风格）" % slug)
    return None


DEFAULT_FONTS = (
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/PingFang.ttc",
)


def _pick_font(font_arg):
    for f in ([font_arg] if font_arg else []) + list(DEFAULT_FONTS):
        if f and os.path.isfile(f):
            return f
    raise ValueError("未找到可用中文字体（可用 --font 指定 ttf/ttc 路径）")


def _wrap_text(draw, text, font, max_w):
    lines, cur = [], ""
    for ch in text:
        trial = cur + ch
        if not cur or draw.textlength(trial, font=font) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    return lines or [""]


def _render_card(size, tokens, layout, typo, title, body, scale, font_path, path):
    """按 implementation 参数渲染单张中文字卡（局部导入 Pillow，仅内容卡需要）。"""
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", size, tokens.get("page", "#111111"))
    d = ImageDraw.Draw(img)
    pad = max(4, int(float(layout.get("cardPadding", 24)) * scale))
    radius = max(0, int(float(layout.get("cardRadius", 0)) * scale))
    gap = max(2, int(float(layout.get("cardGap", 16)) * scale))
    tfont = ImageFont.truetype(font_path, max(9, int(float(typo.get("titleSize", 64)) * scale)))
    bfont = ImageFont.truetype(font_path, max(8, int(float(typo.get("bodySize", 32)) * scale)))
    th = max(1, int(tfont.size * 1.45))
    bh = max(1, int(bfont.size * 1.45))
    tlines = _wrap_text(d, title, tfont, size[0] - pad * 2)[:4]
    blines = _wrap_text(d, body, bfont, size[0] - pad * 2)[:6]
    box_w = size[0] - pad * 2
    box_h = pad + len(tlines) * th + gap + len(blines) * bh + pad
    x0, y0 = pad, (size[1] - box_h) // 2
    d.rounded_rectangle([x0, y0, x0 + box_w, y0 + box_h], radius=radius,
                        fill=tokens.get("surface", "#1c1c1e"))
    y = y0 + pad
    for ln in tlines:
        d.text((x0 + pad, y), ln, font=tfont, fill=tokens.get("text", "#f5f5f5"))
        y += th
    y += gap
    for ln in blines:
        d.text((x0 + pad, y), ln, font=bfont, fill=tokens.get("muted", "#bbbbbb"))
        y += bh
    img.save(path)


def _pilot_content_cards(a):
    """--candidate 内容卡小样：按 implementation 排版中文字卡（非彩条）。"""
    c = read_json(a.candidate)
    base = os.path.dirname(os.path.abspath(a.candidate))
    cerr, _ = validate_candidate(c, base, "draft")
    if cerr:
        print("PILOT_FAIL: 候选未通过 draft 校验:\n  - " + "\n  - ".join(cerr[:8]),
              file=sys.stderr)
        return 2
    if not is_impl_candidate(c):
        print("PILOT_FAIL: --candidate 需要已声明 implementation 的 v0.3 候选"
              "（内容卡按统一参数排版）", file=sys.stderr)
        return 2
    try:
        font_path = _pick_font(getattr(a, "font", ""))
    except ValueError as e:
        print("PILOT_FAIL: " + str(e), file=sys.stderr)
        return 2
    impl = c["implementation"]
    scale_map = {"horizontal": (640, 360, 1920.0), "vertical": (360, 640, 1080.0)}
    os.makedirs(a.dir, exist_ok=True)
    outs = {name: os.path.join(a.dir, name + ".mp4") for name in scale_map}
    for out in outs.values():
        if os.path.exists(out) and not FORCE:
            print("PILOT_FAIL: 试片已存在，拒绝覆盖（如需重建请加 --force）: " + out,
                  file=sys.stderr)
            return 2
    tmp = None
    try:
        for name, (w, h, refw) in scale_map.items():
            sc = w / refw
            tokens = c.get("tokens", {})
            feats = [f.get("description", "") for f in c.get("features", [])
                     if isinstance(f, dict)]
            comps = c.get("component_cards", []) or []
            cards = [
                (c.get("style_name") or c.get("slug", ""), "slug: " + c.get("slug", "")),
                (feats[0] if feats else "", "稳定特征 1/2"),
                (feats[1] if len(feats) > 1 else "", "稳定特征 2/2"),
                ("组件卡：" + "、".join(comps[:3]), "组件与动效"),
            ]
            tmp = os.path.join(a.dir, ".cards-" + name)
            if os.path.isdir(tmp):
                if FORCE:
                    shutil.rmtree(tmp)
                else:
                    raise ValueError("临时卡目录已存在，拒绝覆盖: %s" % tmp)
            os.makedirs(tmp, exist_ok=False)
            frames = []
            for i, (t, b) in enumerate(cards, 1):
                fp = os.path.join(tmp, "card-%02d.png" % i)
                _render_card((w, h), tokens, impl.get("layout", {}),
                             impl.get("typography", {}), t, b, sc, font_path, fp)
                frames.append(fp)
            # 每卡重复两帧（framerate 2 → 每卡 1 秒），共 8 帧 4 秒
            for i, fp in enumerate(frames, 1):
                shutil.copyfile(fp, os.path.join(tmp, "f%02d.png" % (2 * i - 1)))
                shutil.copyfile(fp, os.path.join(tmp, "f%02d.png" % (2 * i)))
            out = outs[name]
            rc, _, err = run([a.ffmpeg, "-y", "-v", "error", "-framerate", "2",
                              "-i", os.path.join(tmp, "f%02d.png"),
                              "-frames:v", "8", "-c:v", "libx264",
                              "-pix_fmt", "yuv420p", out])
            if rc != 0:
                raise ValueError("%s 编码失败: %s" % (name, err.strip()))
            ok, derr = decode_first_frame(out, a.ffmpeg)
            if not ok:
                raise ValueError("%s 首帧解码失败: %s" % (name, derr))
            shutil.rmtree(tmp)
            tmp = None
    except Exception as e:
        if tmp and os.path.isdir(tmp):
            shutil.rmtree(tmp, ignore_errors=True)
        print("PILOT_FAIL: " + str(e), file=sys.stderr)
        return 2
    print("PILOT_OK dir=%s mode=content-cards（按 implementation 排版的中文字卡，非彩条；"
          "静态卡序列 4s，不含动效插值）" % a.dir)
    return 0


def cmd_pilot(a):
    """生成极小双版试片（仅用于演练，方向正确且首帧可解码）。"""
    if getattr(a, "candidate", None):
        return _pilot_content_cards(a)
    os.makedirs(a.dir, exist_ok=True)
    specs = {"horizontal": (160, 90), "vertical": (90, 160)}
    outs = {name: os.path.join(a.dir, name + ".mp4") for name in specs}
    for name, out in outs.items():
        if os.path.exists(out) and not FORCE:
            print("PILOT_FAIL: 试片已存在，拒绝覆盖（如需重建请加 --force）: " + out,
                  file=sys.stderr)
            return 2
    for name, (w, h) in specs.items():
        out = outs[name]
        rc, _, err = run([a.ffmpeg, "-y", "-v", "error", "-f", "lavfi",
                          "-i", "testsrc=size=%dx%d:rate=2" % (w, h),
                          "-frames:v", "4", "-c:v", "libx264", "-pix_fmt", "yuv420p", out])
        if rc != 0:
            print("PILOT_FAIL %s: %s" % (name, err.strip()), file=sys.stderr); return 2
        ok, derr = decode_first_frame(out, a.ffmpeg)
        if not ok:
            print("PILOT_FAIL %s 首帧解码失败: %s" % (name, derr), file=sys.stderr)
            return 2
    print("PILOT_OK dir=%s (horizontal 160x90 / vertical 90x160, 首帧解码通过)" % a.dir)
    return 0


def main():
    global FORCE
    p = argparse.ArgumentParser(prog="vsa.py", description="视频风格拆解与入库 CLI v0.3")
    sub = p.add_subparsers(dest="cmd", required=True)
    x = sub.add_parser("probe"); x.add_argument("video"); x.add_argument("--ffprobe", default="ffprobe"); x.set_defaults(fn=cmd_probe)
    x = sub.add_parser("frames"); x.add_argument("video"); x.add_argument("--dir", required=True)
    x.add_argument("--fps", type=int, default=10); x.add_argument("--start", type=float, default=0.0)
    x.add_argument("--end", type=float); x.add_argument("--scale", action="store_true")
    x.add_argument("--ffmpeg", default="ffmpeg"); x.add_argument("--ffprobe", default="ffprobe")
    x.add_argument("--force", action="store_true"); x.set_defaults(fn=cmd_frames)
    x = sub.add_parser("keyframes"); x.add_argument("--manifest", required=True)
    x.add_argument("--out", required=True); x.add_argument("--every", type=int, default=5)
    x.add_argument("--prefix", default="K"); x.add_argument("--force", action="store_true"); x.set_defaults(fn=cmd_keyframes)
    x = sub.add_parser("secondtable"); x.add_argument("--manifest", required=True)
    x.add_argument("--out", required=True); x.add_argument("--prefix", default="S")
    x.add_argument("--force", action="store_true"); x.set_defaults(fn=cmd_secondtable)
    x = sub.add_parser("candidate"); x.add_argument("action", choices=["init", "validate"])
    x.add_argument("file"); x.add_argument("--slug"); x.add_argument("--from-manifest")
    x.add_argument("--mode", default="strict",
                    choices=["strict", "draft"]); x.add_argument("--force", action="store_true"); x.set_defaults(fn=None)
    x = sub.add_parser("score"); x.add_argument("file"); x.add_argument("--view", default="both",
                    choices=["table", "detail", "both"]); x.set_defaults(fn=cmd_score)
    x = sub.add_parser("status"); x.add_argument("file"); x.set_defaults(fn=cmd_status)
    x = sub.add_parser("wizard"); x.add_argument("--out", required=True)
    x.add_argument("--force", action="store_true"); x.set_defaults(fn=cmd_wizard)
    x = sub.add_parser("pilot"); x.add_argument("--dir", required=True)
    x.add_argument("--candidate"); x.add_argument("--font", default="")
    x.add_argument("--ffmpeg", default="ffmpeg"); x.add_argument("--force", action="store_true"); x.set_defaults(fn=cmd_pilot)
    x = sub.add_parser("preview"); x.add_argument("candidate"); x.add_argument("--out", required=True)
    x.add_argument("--styles", default="")
    x.add_argument("--force", action="store_true"); x.set_defaults(fn=cmd_preview)
    x = sub.add_parser("export-examples"); x.add_argument("candidate")
    x.add_argument("--styles", required=True)
    x.add_argument("--approve", action="store_true")
    x.add_argument("--ffmpeg", default="ffmpeg"); x.add_argument("--ffprobe", default="ffprobe")
    x.set_defaults(fn=cmd_export_examples)
    x = sub.add_parser("register"); x.add_argument("candidate"); x.add_argument("--styles", required=True)
    x.add_argument("--approve", action="store_true"); x.add_argument("--reviewer", default="")
    x.add_argument("--rehearsal", action="store_true", help="标记为演练收据，不得用于真实审核")
    x.set_defaults(fn=cmd_register)
    x = sub.add_parser("rollback"); x.add_argument("--styles", required=True)
    x.add_argument("--slug", required=True); x.set_defaults(fn=cmd_rollback)
    a = p.parse_args()
    FORCE = bool(getattr(a, "force", False))
    try:
        if a.cmd == "candidate":
            if a.action == "init":
                if not a.slug:
                    print("candidate init 需要 --slug", file=sys.stderr); return 2
                return cmd_candidate_init(a)
            return cmd_validate(a)
        return a.fn(a)
    except FileExistsError as e:
        print("REFUSE_OVERWRITE: " + str(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
