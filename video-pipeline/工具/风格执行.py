#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""风格执行.py — 风格包参数 → 制作端逐镜执行方案（plan）/ 复跑渲染（render）/ 组件登记与资产（components）。

真实读取（方案里落证据）：styles/<slug>/ 的 style.json（参数、schema、version）、技术实现规范.md（章节与条目、
不支持标记）、examples/manifest.json（横竖参考清单）、收据（approved / slug / score）、theme.json（七色），
以及 组件库/registry/components.json 登记。只读 JSON/文本，绝不执行风格包里的任何代码。

命令：
  plan      <timeline.json> --out <目录> [--style SLUG] [--styles-root DIR] [--rehearsal]
            产出 <out>/风格执行方案.md + <out>/plan.json：逐镜组件、匹配理由/数据/缺口/禁项/帧数、
            参数执行映射、节奏校验、缓存依赖、复跑命令行、QA 证据字段。
  render    <plan.json> --out <目录> [--cache DIR] [--scene PATH] [--pilot]
            按 plan 复跑 增量渲染（双版 mp4 + 逐帧 boxes jsonl）；演练/未登记风格默认拒绝（--pilot 显式放行）。
  components list | register | assets

运行：/usr/bin/python3 -B（自带 Pillow）。纯本地，不联网、不安装。
"""
import argparse, hashlib, json, os, subprocess, sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LIB = ROOT / "组件库"
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(HERE))

import 时间轴 as TL
from comp_lib.style import load_style, parse_norm, sha256_file
from comp_lib.theme import Theme
from comp_lib.registry_ext import ensure_registered, load_registry, check_module, REG_PATH, RegistryError
from comp_lib.components import get_component

PY = sys.executable  # 跟随当前虚拟环境，避免把渲染/子进程固定到系统 Python
RENDER_TOOL = HERE / "增量渲染.py"
SCENE = HERE / "风格场景.py"
ASSETS = Path(os.environ.get("VP_COMPONENT_ASSETS") or
               (ROOT / "组件库" / "registry" / "assets.jsonl"))
VIDEOS = {"landscape": "horizontal.mp4", "portrait": "vertical.mp4"}
JSONLS = {"landscape": "horizontal.jsonl", "portrait": "vertical.jsonl"}

PARAM_DRIVERS = [
    ("layout.cardRadius", "场景层内容卡圆角", "已执行：场景卡片圆角按参数"),
    ("layout.cardPadding", "场景层内容卡内边距/标题边距", "已执行：内容区与卡片留白按参数"),
    ("layout.cardGap", "场景层内容卡外间距", "已执行：卡片与安全区边距按参数"),
    ("typography.titleSize", "场景层标题/功能标签字号", "已执行：标题字号按参数（竖版×0.88）"),
    ("typography.bodySize", "场景层副文本/说明字号 + 组件参数", "已执行：说明字号按参数；支持参数的组件按其口径接收"),
    ("animation.enterDuration", "全镜入场（缩放+淡入）时长", "已执行：入场时长按参数，帧边界 round(t*fps)"),
    ("animation.exitDuration", "全镜退场（缩放+淡出）时长", "已执行：退场时长按参数"),
    ("animation.staggerDelay", "错峰间隔：标题→内容→说明", "已执行：δprogress=参数/镜时长；stage_rail 内部按档点亮"),
    ("animation.easing", "入场/退场缓动函数", "已执行：scene 调 comp_lib.style.ease"),
    ("camera.zoomScale", "按镜头触发的推近倍数", "已执行：命中镜头内 1→zoomScale 中心裁切放大"),
    ("camera.zoomDuration", "推近时长", "已执行：窗口=round(zoomDuration*fps)，钳在镜头内"),
    ("rhythm.minShotDuration", "镜头时长下限校验", "已执行：plan 校验并报错"),
    ("rhythm.maxShotDuration", "镜头时长上限校验", "已执行：plan 校验并报错"),
    ("rhythm.informationInterval", "信息间隔校验（超时需二次画面变化）", "已执行：plan 报 warn，需人工确认"),
    ("bindings", "功能词→组件", "已执行：plan 逐镜匹配并写理由"),
]


def die(msg, code=2):
    print("错误: " + str(msg))
    sys.exit(code)


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def dump(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def get(params, section, key, default=None):
    s = (params or {}).get(section) or {}
    v = s.get(key, default)
    return default if v is None else v


def table(headers, rows):
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join("" if c is None else str(c) for c in r) + " |")
    return out


def count(x):
    return len(x) if isinstance(x, (list, tuple, dict)) else (x or 0)


def match_component(sh, bindings, entries):
    fn = str(sh.get("function") or "")
    issues = []
    name = sh.get("component")
    if isinstance(name, str) and name.strip():
        name = name.strip()
        if name not in entries:
            issues.append("显式 component=%r 未在 registry/components.json 登记，禁止静默替换" % name)
            return None, {"type": "explicit", "source": "timeline.shot.component", "keyword": None,
                          "reason": "显式指定但未登记"}, issues
        return name, {"type": "explicit", "source": "timeline.shot.component", "keyword": None,
                      "reason": "镜头显式指定"}, issues
    hits = []
    for k, v in sorted(bindings.items(), key=lambda kv: -len(kv[0])):
        if k and k in fn:
            hits.append((k, v))
            break
    if hits:
        k, v = hits[0]
        if v not in entries:
            issues.append("bindings[%r]=%r 指向未登记组件，禁止静默替换" % (k, v))
            return None, {"type": "binding", "source": "style.bindings", "keyword": k,
                          "reason": "风格绑定命中功能词，但目标组件未登记"}, issues
        return v, {"type": "binding", "source": "style.bindings", "keyword": k,
                   "reason": "功能词 %r 命中风格绑定" % k}, issues
    kw_hit = []
    for cname, e in entries.items():
        for kw in e.get("keywords") or []:
            if kw and kw in fn:
                kw_hit.append((len(kw), cname, kw))
    if kw_hit:
        kw_hit.sort(reverse=True)
        _, cname, kw = kw_hit[0]
        return cname, {"type": "keyword", "source": "registry.components.keywords", "keyword": kw,
                       "reason": "功能词 %r 命中组件关键词 %r" % (fn, kw)}, issues
    issues.append("功能词 %r 未命中任何登记组件（bindings=空/关键词不匹配），禁止静默替换" % fn)
    return None, {"type": "none", "source": None, "keyword": None, "reason": "未命中，缺口待补"}, issues


def comp_params(params, duration):
    p = dict(params or {})
    layout = p.get("layout") or {}
    typo = p.get("typography") or {}
    anim = p.get("animation") or {}
    out = {"cardRadius": layout.get("cardRadius"),
           "cardPadding": layout.get("cardPadding"),
           "cardGap": layout.get("cardGap"),
           "titleSize": typo.get("titleSize"),
           "bodySize": typo.get("bodySize"),
           "easing": anim.get("easing", "easeOutCubic")}
    if anim.get("staggerDelay") is not None and duration:
        out["staggerProgress"] = min(0.30, max(0.01, float(anim["staggerDelay"]) / float(duration)))
    return {k: v for k, v in out.items() if v is not None}


def dry_run(name, data, tokens, params, duration):
    from PIL import Image
    from comp_lib.canvas import Geo
    from comp_lib.drawing import Ctx
    comp = get_component(name)
    theme = Theme("dryrun", tokens)
    geo = Geo("h", "1080p")
    img = Image.new("RGBA", (geo.width, geo.height), theme.c("page"))
    ctx = Ctx(img, geo, theme, comp_params(params, duration))
    comp.draw(ctx, data, 0.5)


def camera_plan(sh, frames, fps, params):
    enabled = bool(sh.get("camera"))
    anim = params.get("animation") or {}
    cam = params.get("camera") or {}
    n = frames[1] - frames[0]
    zoom = float(cam.get("zoomScale") or 1.0)
    dur = float(cam.get("zoomDuration") or 0.0)
    win_len = max(1, int(round(dur * fps))) if enabled else 0
    start_off = min(max(0, int(round(0.20 * n))), max(0, n - win_len)) if enabled else 0
    start = frames[0] + start_off
    end = min(frames[1], start + win_len)
    return {"enabled": enabled, "zoomScale": zoom if enabled else 1.0,
            "zoomDuration": dur, "easing": anim.get("easing", "easeOutCubic"),
            "window": {"startFrame": start, "endFrame": end, "frames": end - start} if enabled else None,
            "trigger": "timeline.shot.camera" if enabled else None}


def _norm_summary(path, label):
    try:
        return dict(parse_norm(Path(path).read_text(encoding="utf-8"), label),
                    exists=True, sha256=sha256_file(str(path)))
    except (OSError, UnicodeDecodeError):
        return {"exists": False, "path": label}


def style_evidence(spec):
    version = None
    norms = {}
    if spec.dirpath:
        d = Path(spec.dirpath)
        files = []
        for rel in ("style.json", "技术实现规范.md", "examples/manifest.json", "theme.json",
                    "规范简版.md", "规范完整.md", "组件动效清单.md", "_registration.json", "收据.json"):
            p = d / rel
            files.append({"file": rel, "exists": p.is_file(),
                          "sha256": sha256_file(str(p)) if p.is_file() else None})
        p = d / "style.json"
        if p.is_file():
            try:
                version = read_json(p).get("version")
            except ValueError:
                version = "不可解析"
        for name in ("技术实现规范.md", "规范简版.md", "规范完整.md", "组件动效清单.md"):
            norms[name] = _norm_summary(d / name, name) if (d / name).is_file() else {
                "exists": False, "path": name}
        evdir = str(d)
    else:
        md = ROOT / "styles" / (spec.slug + ".md")
        files = [{"file": "styles/" + spec.slug + ".md", "exists": md.is_file(),
                  "sha256": sha256_file(str(md)) if md.is_file() else None}]
        norms["内置扁平规范"] = dict(spec.norm, exists=True) if spec.norm.get("exists") else {
            "exists": False, "path": "styles/" + spec.slug + ".md"}
        evdir = None
    return {"dir": evdir, "source": spec.source, "mode": spec.mode, "version": version,
            "files": files, "norms": norms,
            "spec_issues": spec.spec_issues, "spec_warnings": spec.spec_warns,
            "norm": spec.norm, "references": spec.references, "ref_issues": spec.ref_issues,
            "registration": spec.receipt, "gaps": spec.gaps,
            "complete": spec.complete, "production_allowed": spec.production_allowed}


def cmd_plan(args):
    tl_path = Path(args.timeline).resolve()
    if not tl_path.is_file():
        die("timeline 不存在: %s" % tl_path)
    data = TL.load(str(tl_path))
    errs, warns, ctx = TL.validate(data)
    if errs or ctx is None or ctx.get("frames") is None:
        for e in (errs or ["无法推导帧区间（句子缺 start/end）"]):
            print("错误: " + str(e))
        die("timeline 校验失败，先修时间轴（未生成 plan）", 2)
    meta = ctx["meta"]
    fps = int(ctx["fps"])
    style_slug = args.style or str(meta.get("style") or "")
    if not style_slug:
        die("timeline.meta.style 为空且未传 --style")
    if args.style and meta.get("style") and args.style != meta.get("style"):
        die("timeline.meta.style=%r 与 --style=%r 不一致（选定风格必须一致）" % (meta.get("style"), args.style))
    try:
        spec = load_style(style_slug, styles_root=args.styles_root, rehearsal=bool(args.rehearsal))
    except ValueError as e:
        die("风格不可用: %s" % e)
    params = spec.params or {}
    bindings = params.get("bindings") or {}
    entries = load_registry()
    out_dir = Path(args.out).resolve() if args.out else tl_path.parent / ("风格执行-" + style_slug)
    out_dir.mkdir(parents=True, exist_ok=True)
    issues = []
    if spec.mode == "rehearsal":
        issues.append({"level": "warn", "what": "演练模式",
                       "detail": "风格未通过收据校验，仅可试片，不得用于正式生产"})
    if spec.mode == "legacy":
        issues.append({"level": "warn", "what": "旧风格缺参数",
                       "detail": "收据通过但无 style.json：参数不生效，按缺口清单处理"})
    shots = []
    used_names = []
    errors = list(spec.spec_issues)
    for (sid, sh, refs), fr in zip(ctx["shots"], ctx["frames"]):
        duration = (fr[1] - fr[0]) / float(fps)
        name, match, missues = match_component(sh, bindings, entries)
        d = sh.get("data") if isinstance(sh.get("data"), dict) else {}
        side_data = {}
        layout = sh.get("layout") or {}
        for side in ("landscape", "portrait"):
            ls = layout.get(side) if isinstance(layout.get(side), dict) else {}
            if isinstance(ls.get("data"), dict):
                side_data[side] = ls["data"]
        shot_issues = list(missues)
        if name is None:
            shot_issues.append("组件缺口：本镜未解析出登记组件（禁静默替换）")
        else:
            used_names.append(name)
        if name and not d and not side_data:
            shot_issues.append("data 为空：组件无数据可画")
        if side_data and len({json.dumps(v, sort_keys=True, ensure_ascii=False) for v in side_data.values()}) > 1:
            shot_issues.append("横竖布局数据不一致：双版内容一致性风险")
        dry_ok = None
        if name and (d or side_data):
            try:
                ensure_registered([name])
                dry_run(name, d or next(iter(side_data.values())), spec.tokens, params, duration)
                dry_ok = True
            except RegistryError as e:
                shot_issues.append("组件加载失败：%s" % e)
                dry_ok = False
            except Exception as e:
                shot_issues.append("预渲染失败（%s）：%s" % (type(e).__name__, e))
                dry_ok = False
        e = entries.get(name) or {}
        unsupported = []
        if name and not e.get("style_params"):
            unsupported = [
                {"param": "typography.titleSize/bodySize", "reason": "组件内部字号为源码常量，不读 style"},
                {"param": "layout.cardRadius/cardPadding/cardGap", "reason": "组件内部几何为源码常量，仅场景外框按 style"},
                {"param": "animation.staggerDelay", "reason": "组件内部时序自定，场景只控整体入退场"},
            ]
        cam = camera_plan(sh, fr, fps, params)
        shots.append({"id": sid, "function": sh.get("function"), "sentences": list(refs),
                      "frames": [fr[0], fr[1]], "duration": round(duration, 3),
                      "component": name, "component_version": e.get("version"),
                      "module": e.get("module"), "match": match,
                      "data_keys": sorted(d.keys()), "data": (side_data or d), "side_data": sorted(side_data.keys()),
                      "params": comp_params(params, duration), "style_params": bool(e.get("style_params")),
                      "camera": cam, "unsupported": unsupported, "dry_run": dry_ok,
                      "issues": shot_issues})
        for m in shot_issues:
            errors.append("%s: %s" % (sid, m))
    rhythm = {"min": (params.get("rhythm") or {}).get("minShotDuration"),
              "max": (params.get("rhythm") or {}).get("maxShotDuration"),
              "interval": (params.get("rhythm") or {}).get("informationInterval"),
              "durations": [{"id": s["id"], "duration": s["duration"]} for s in shots],
              "violations": []}
    for s in shots:
        d = s["duration"]
        if rhythm["min"] is not None and d + 1e-9 < float(rhythm["min"]):
            rhythm["violations"].append({"id": s["id"], "level": "error",
                                         "what": "低于 minShotDuration", "value": d,
                                         "limit": float(rhythm["min"])})
        if rhythm["max"] is not None and d - 1e-9 > float(rhythm["max"]):
            rhythm["violations"].append({"id": s["id"], "level": "error",
                                         "what": "高于 maxShotDuration", "value": d,
                                         "limit": float(rhythm["max"])})
        if rhythm["interval"] is not None and d > float(rhythm["interval"]) + 0.5:
            rhythm["violations"].append({"id": s["id"], "level": "warn",
                                         "what": "超过 informationInterval，需二次画面变化",
                                         "value": d, "limit": float(rhythm["interval"])})
    for v in rhythm["violations"]:
        if v["level"] == "error":
            errors.append("节奏校验 %s: %s（%s vs %s）" % (v["id"], v["what"], v["value"], v["limit"]))
    asset_records = []
    if ASSETS.is_file():
        for line in ASSETS.read_text(encoding="utf-8").splitlines():
            try:
                asset_records.append(json.loads(line))
            except ValueError:
                continue
    reused = []
    for name in sorted(set(used_names)):
        e = entries[name]
        mod_sha = sha256_file(str(e["path"])) if Path(e["path"]).is_file() else None
        projects = sorted({r.get("project") for r in asset_records
                           if r.get("component") == name and r.get("module_sha") == mod_sha})
        reused.append({"component": name, "version": e.get("version"), "module_sha": mod_sha,
                       "projects": projects, "second_reuse": len(projects) >= 2})
    cache_deps = []
    if spec.dirpath:
        style_files = [Path(spec.dirpath) / n for n in
                       ("style.json", "技术实现规范.md", "theme.json", "规范简版.md",
                        "规范完整.md", "组件动效清单.md", "_registration.json",
                        "_preview.json", "收据.json", "examples/manifest.json")]
        style_files += [Path(spec.dirpath) / i["path"] for i in (spec.references.get("items") or [])]
    else:
        style_files = [ROOT / "styles" / (spec.slug + ".md")]
    for p in [tl_path] + style_files + [Path(REG_PATH), RENDER_TOOL, SCENE]:
        if p.is_file():
            cache_deps.append({"file": str(p), "exists": True,
                               "sha256": sha256_file(str(p))})
    for name in sorted(set(used_names)):
        e = entries[name]
        if Path(e["path"]).is_file():
            cache_deps.append({"file": e["path"], "exists": True,
                               "sha256": sha256_file(str(e["path"]))})
    status = "ok" if not errors else "needs_fix"
    plan_path = out_dir / "plan.json"
    plan = {"schema": "style-plan/1", "generated": now(), "status": status,
            "style": {"slug": style_slug, "mode": spec.mode,
                      "version": style_evidence(spec).get("version"),
                      "dir": spec.dirpath, "params": params, "tokens": spec.tokens,
                      "production_allowed": spec.production_allowed,
                      "evidence": style_evidence(spec)},
            "timeline": str(tl_path), "fps": fps,
            "total_frames": int(ctx["frames"][-1][1]),
            "total_seconds": round(ctx["frames"][-1][1] / float(fps), 3),
            "shots": shots, "rhythm": rhythm,
            "checks": {"errors": errors,
                       "warns": list(warns) + [i["detail"] for i in issues if i["level"] == "warn"]},
            "registry": {"components": {n: (entries[n].get("version") if n in entries else None)
                                        for n in set(used_names)}},
            "reuse": reused, "cache_deps": cache_deps,
            "render": {"timeline": str(tl_path), "scene": str(SCENE),
                       "command": " ".join([PY, "-B",
                                            str(HERE / "风格执行.py"), "render", str(plan_path),
                                            "--out", str(out_dir / "out")]),
                       "videos": {s: str(out_dir / "out" / VIDEOS[s]) for s in VIDEOS},
                       "boxes": {s: str(out_dir / "out" / JSONLS[s]) for s in VIDEOS}},
            "evidence": {"boxes_subtitle_rule": "每帧每句一个 subtitle box（id=句ID），同句内 rect 逐帧完全一致",
                         "camera_windows": [{"id": s["id"], "window": s["camera"]["window"]} for s in shots],
                         "rhythm": rhythm,
                         "unsupported": [{"id": s["id"], "items": s["unsupported"]} for s in shots],
                         "plan_md": str(out_dir / "风格执行方案.md")}}
    dump(plan_path, plan)
    (out_dir / "风格执行方案.md").write_text("\n".join(build_md(plan)) + "\n", encoding="utf-8")
    print(json.dumps({"status": status, "plan": str(plan_path),
                      "md": str(out_dir / "风格执行方案.md"), "shots": len(shots),
                      "errors": errors, "style_mode": spec.mode,
                      "components": plan["registry"]["components"]}, ensure_ascii=False, indent=2))
    return 1 if errors else 0


def build_md(plan):
    st = plan["style"]
    ev = st["evidence"]
    md = ["# 风格执行方案 — " + str(st["slug"]), ""]
    md += ["> 由 工具/风格执行.py plan 生成于 " + plan["generated"] + "；本文件与 plan.json 一一对应。"]
    md += ["> 状态：**" + plan["status"] + "**（errors=" + str(len(plan["checks"]["errors"])) +
           "）；风格模式：" + str(st["mode"]) + "；生产许可：" + str(st["production_allowed"]) + "。", ""]
    md += ["## 1. 真实读取与登记", ""]
    md += table(["项", "值"], [
        ("风格来源", ev.get("source")),
        ("风格目录", ev.get("dir")),
        ("版本", ev.get("version")),
        ("收据 approved", (ev.get("registration") or {}).get("approved")),
        ("收据 slug", (ev.get("registration") or {}).get("slug")),
        ("收据 score", (ev.get("registration") or {}).get("score")),
        ("参数完整", bool(st.get("params"))),
        ("规范/参考/参数/收据齐备", ev.get("complete")),
        ("可直接生产", ev.get("production_allowed")),
    ])
    md += [""]
    md += table(["文件", "状态", "sha256(前12)"],
                [(f["file"], "有" if f["exists"] else "缺", (f["sha256"] or "-")[:12])
                 for f in ev["files"]])
    md += [""]
    norms = ev.get("norms") or {}
    if not norms and (ev.get("norm") or {}).get("exists"):
        norms = {"技术实现规范.md": ev["norm"]}
    for name, nm in norms.items():
        if not nm.get("exists"):
            md += ["规范「" + str(name) + "」：缺失或为空（缺口见 §5）。"]
            continue
        rule_list = [str(x) for x in (nm.get("rules") or [])]
        motion = [x for x in rule_list if "触发：" in x and ("入场：" in x or "出场：" in x)]
        sections = [x for x in rule_list
                    if "适用条件：" in x and "横版布局：" in x and "竖版布局：" in x]
        legacy_rules = [x for x in rule_list if x not in sections and x not in motion]
        if sections:
            rule_count = len(sections)
            extra = (" / 其他条目 " + str(len(legacy_rules))) if legacy_rules else ""
            md += ["规范「" + str(name) + "」：标题 " + str(count(nm.get("headings"))) + " 节 / 条目 "
                   + str(count(nm.get("bullets"))) + " / 不支持标记 "
                   + str(count(nm.get("unsupported"))) + " 处；关键规则 "
                   + str(rule_count) + " 条（逐条列出）" + extra + " / 动效表 "
                   + str(len(motion)) + " 行 / 禁用 "
                   + str(count(nm.get("forbidden"))) + " 条。"]
            md += ["- 执行规范（%d 项，逐条）：" % rule_count]
            for item in sections:
                md += ["  - " + item]
            if legacy_rules:
                md += ["- 其他规则：" + "；".join(legacy_rules)]
            for item in motion:
                md += ["- 组件动效表行：" + item]
        else:
            md += ["规范「" + str(name) + "」：标题 " + str(count(nm.get("headings"))) + " 节 / 条目 "
                   + str(count(nm.get("bullets"))) + " / 不支持标记 "
                   + str(count(nm.get("unsupported"))) + " 处；关键规则 "
                   + str(len(rule_list)) + " 条 / 禁用 "
                   + str(count(nm.get("forbidden"))) + " 条。"]
            if rule_list:
                md += ["- 关键规则：" + "；".join(rule_list[:6])]
            if nm.get("forbidden"):
                md += ["- 禁用条目：" + "；".join(nm["forbidden"][:6])]
    md += [""]
    refs = (ev.get("references") or {}).get("items") or []
    md += ["参考清单 " + str(len(refs)) + " 项："]
    for i in refs:
        md += ["- " + str(i.get("side")) + " / " + str(i.get("role")) + " -> "
               + str(i.get("file")) + "（存在 " + str(i.get("size")) + "B）"]
    md += [""]
    md += ["## 2. 参数执行映射", ""]
    md += table(["参数", "驱动位置", "实现"], PARAM_DRIVERS)
    md += ["", "实际参数值：`" + json.dumps(st.get("params"), ensure_ascii=False, sort_keys=True) + "`", ""]
    anim = st.get("params") or {}
    md += ["## 3. 逐镜执行", ""]
    md += table(["镜", "功能", "帧区间", "时长", "组件", "版本", "匹配", "信号", "入退场", "推近", "数据键", "状态"],
                [(s["id"], s.get("function"),
                  str(s["frames"][0]) + "-" + str(s["frames"][1]), "%.2fs" % s["duration"],
                  s["component"], s["component_version"], s["match"]["type"],
                  s["match"].get("keyword"),
                  "%.2fs/%.2fs" % (float(get(anim, "animation", "enterDuration", 0.3)),
                                    float(get(anim, "animation", "exitDuration", 0.2))),
                  ("无" if not s["camera"]["enabled"] else
                   "z=" + str(s["camera"]["zoomScale"]) + " 帧 "
                   + str(s["camera"]["window"]["startFrame"]) + "-"
                   + str(s["camera"]["window"]["endFrame"])),
                  ",".join(s["data_keys"]) or "-",
                  "ok" if not s["issues"] else "；".join(s["issues"])) for s in plan["shots"]])
    md += [""]
    md += ["## 4. 匹配理由、数据与禁项", ""]
    for s in plan["shots"]:
        md += ["- **" + str(s["id"]) + "**（" + str(s.get("function")) + "）-> `"
               + str(s["component"]) + "`：" + str(s["match"]["reason"])
               + "；数据键 " + (",".join(s["data_keys"]) or "无")
               + "；预渲染校验 " + str(s["dry_run"])
               + "；禁项：未登记组件不得静默替换、演练风格不得生产、超界不裁剪只报错。"]
    md += [""]
    md += ["## 5. 缺口与不支持", ""]
    uniq = {}
    for s in plan["shots"]:
        for u in s["unsupported"]:
            uniq.setdefault(u["param"], set()).add(u["reason"])
    rows5 = [("风格缺口", g) for g in (ev.get("gaps") or [])]
    rows5 += [("参考清单缺口", i) for i in (ev.get("ref_issues") or [])]
    rows5 += [("组件不支持", k + "：" + "/".join(sorted(v))) for k, v in uniq.items()]
    if not rows5:
        rows5 = [("无", "本片所选组件与参数均已执行")]
    md += table(["类别", "内容"], rows5)
    md += [""]
    rh = plan["rhythm"]
    md += ["## 6. 节奏校验", ""]
    md += ["minShotDuration=" + str(rh["min"]) + " / maxShotDuration=" + str(rh["max"])
           + " / informationInterval=" + str(rh["interval"]), ""]
    if rh["violations"]:
        for v in rh["violations"]:
            md += ["- " + str(v["level"]) + "：" + str(v["id"]) + " " + str(v["what"])
                   + "（" + str(v["value"]) + " vs " + str(v["limit"]) + "）"]
    else:
        md += ["- 无越界；镜头时长 "
               + "，".join(s["id"] + "=" + ("%.2fs" % s["duration"]) for s in plan["shots"]) + "。"]
    md += [""]
    md += ["## 7. 复用与缓存依赖", ""]
    for r in plan["reuse"]:
        md += ["- `" + str(r["component"]) + "` v" + str(r["version"]) + "，module_sha "
               + str(r["module_sha"])[:12] + "，用过项目 " + str(r["projects"])
               + ("（已达到第二项目复用）" if r["second_reuse"] else "（仅一项目，待第二项目复用）")]
    md += ["", "缓存依赖（内容变化即失效）：", ""]
    md += table(["文件", "状态", "sha256(前12)"],
                [(d["file"], "有" if d["exists"] else "缺", (d["sha256"] or "-")[:12])
                 for d in plan["cache_deps"]])
    md += [""]
    md += ["## 8. 复跑与 QA 证据字段", ""]
    md += ["```", plan["render"]["command"], "```", ""]
    md += ["- 双版成片：" + "，".join(plan["render"]["videos"][s] for s in plan["render"]["videos"])]
    md += ["- 逐帧 boxes：" + "，".join(plan["render"]["boxes"][s] for s in plan["render"]["boxes"])]
    md += ["- 片幅 " + str(plan["fps"]) + "fps / 总帧 " + str(plan["total_frames"]) + "。"]
    md += ["- QA 需核对：" + plan["evidence"]["boxes_subtitle_rule"]
           + "；推近窗口见 plan.json 的 evidence.camera_windows；节奏结论见 §6；不支持项见 §5。"]
    md += [""]
    return md


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "quiet", "-select_streams", "v:0",
                        "-show_entries", "stream=width,height,duration", "-of", "json",
                        str(path)], capture_output=True, text=True)
    try:
        j = json.loads(r.stdout or "{}")
    except ValueError:
        return None
    st = (j.get("streams") or [{}])[0]
    try:
        return {"width": int(st.get("width")), "height": int(st.get("height")),
                "duration": float(st.get("duration"))}
    except (TypeError, ValueError):
        return None


def audit_render_inputs(plan):
    """渲染前重算依赖并重载风格，返回 (问题列表, 实际 StyleSpec)。

    plan.mode 只作声明：实际模式、滑块、色板、收据与参考 hash 一律以现盘重载为准；
    非空问题即拒绝渲染，防止旧计划、被改依赖或版本漂移借缓存出片。
    """
    bad = []
    style = plan.get("style") or {}
    declared = style.get("mode")
    slug = style.get("slug")
    sdir = Path(style["dir"]) if style.get("dir") else None
    deps = plan.get("cache_deps") or []
    ev = style.get("evidence") or {}
    files = ev.get("files") or []
    if not deps:
        bad.append("旧版/不完整计划缺少 cache_deps 依赖指纹；请重跑 plan")
    for d in deps:
        f = d.get("file")
        if not f:
            bad.append("cache_deps 条目缺 file")
            continue
        p = Path(f)
        if not p.is_file():
            bad.append("依赖文件缺失: " + str(p))
            continue
        if d.get("sha256") and sha256_file(str(p)) != d.get("sha256"):
            bad.append("依赖文件已变更: " + str(p))
    if not files:
        bad.append("计划缺少风格包证据文件清单；请重跑 plan")
    for d in files:
        f = d.get("file")
        if not f:
            continue
        p = Path(f)
        if not p.is_absolute():
            p = (sdir / f) if sdir else (ROOT / f)
        if not p.is_file():
            if d.get("exists") is False:
                continue
            bad.append("风格包文件缺失: " + str(p))
            continue
        if d.get("sha256") and sha256_file(str(p)) != d.get("sha256"):
            bad.append("风格包文件已变更: " + str(p))
    timeline = plan.get("timeline")
    if timeline and not any(Path(d.get("file") or "") == Path(timeline) for d in deps):
        bad.append("计划时间轴未列入 cache_deps: " + str(timeline))
    actual = None
    if not isinstance(slug, str) or not slug:
        bad.append("计划缺风格 slug")
    else:
        root = str(sdir.parent) if sdir else None
        try:
            actual = load_style(slug, root, rehearsal=(declared == "rehearsal"))
        except (ValueError, OSError) as e:
            bad.append("现盘重载风格失败: %s" % e)
    if actual is not None:
        if actual.mode != declared:
            bad.append("计划声明模式 %s ≠ 现盘 %s" % (declared, actual.mode))
        if (actual.params or None) != (style.get("params") or None):
            bad.append("计划参数与现盘 style.json 不一致")
        if actual.tokens != style.get("tokens"):
            bad.append("计划色板与现盘 theme.json 不一致")
        if sdir is None and actual.dirpath is not None:
            bad.append("计划未记风格目录，但现盘解析到目录包")
        if sdir is not None and (actual.dirpath is None
                                 or Path(actual.dirpath).resolve() != sdir.resolve()):
            bad.append("计划风格目录与现盘解析不一致")
        if bool(ev.get("production_allowed")) != bool(actual.production_allowed):
            bad.append("计划生产许可与现盘重载不一致")
        planned_rec = ev.get("registration") or {}
        for key in ("approved", "rehearsal", "slug", "score", "style_name", "version", "schema"):
            if key in planned_rec and planned_rec.get(key) != (actual.receipt or {}).get(key):
                bad.append("收据字段 %s 与现盘不一致" % key)
        planned_refs = (ev.get("references") or {}).get("items") or []
        actual_refs = (actual.references or {}).get("items") or []
        for i in planned_refs:
            hit = next((a for a in actual_refs
                        if (a.get("side"), a.get("role"), a.get("file"))
                        == (i.get("side"), i.get("role"), i.get("file"))), None)
            if hit is None:
                bad.append("参考文件现盘缺失: %s/%s %s"
                           % (i.get("side"), i.get("role"), i.get("file")))
            elif i.get("sha256") and hit.get("sha256") != i.get("sha256"):
                bad.append("参考文件内容已变更: " + str(i.get("file")))
        norms = ev.get("norms") or {}
        for label, nm in norms.items():
            if not nm.get("exists"):
                continue
            if label == "内置扁平规范":
                now_norm = actual.norm
            elif sdir is not None:
                now_norm = _norm_summary(sdir / label, label)
            else:
                now_norm = {}
            if not now_norm.get("exists"):
                bad.append("规范现盘缺失: " + str(label))
            elif nm.get("sha256") and now_norm.get("sha256") != nm.get("sha256"):
                bad.append("规范内容已变更: " + str(label))
    entries = load_registry()
    for sh in plan.get("shots") or []:
        name = sh.get("component")
        if not name:
            continue
        e = entries.get(name)
        if e is None:
            bad.append("组件已从注册表移除: " + str(name))
            continue
        if sh.get("component_version") and e.get("version") != sh.get("component_version"):
            bad.append("组件版本漂移: %s 计划 %s 现 %s"
                       % (name, sh.get("component_version"), e.get("version")))
    return bad, actual


def verify_render_inputs(plan):
    """兼容旧调用：只返回问题列表。"""
    return audit_render_inputs(plan)[0]


def cmd_render(args):
    plan_path = Path(args.plan).resolve()
    if not plan_path.is_file():
        die("plan 不存在: %s（先跑 plan 子命令）" % plan_path)
    plan = read_json(plan_path)
    if plan.get("schema") != "style-plan/1":
        die("plan.schema 必须是 style-plan/1")
    if plan.get("status") != "ok":
        die("plan 状态=%s：先修缺口/节奏越界再渲染（不允许带病出片）" % plan.get("status"), 2)
    problems, actual = audit_render_inputs(plan)
    if problems:
        print("RENDER_BLOCKED:\n  - " + "\n  - ".join(problems), file=sys.stderr)
        die("计划依赖已变更或不完整（拒绝使用旧缓存出片，请重跑 plan）", 6)
    mode = actual.mode
    if mode not in ("production", "legacy") and not args.pilot:
        die("风格模式=%s：演练/未登记风格不得生产；试片请显式加 --pilot" % mode, 3)
    scene = Path(args.scene).resolve() if args.scene else SCENE
    if not scene.is_file():
        die("场景回调不存在: %s" % scene)
    out = Path(args.out).resolve()
    cmd = [PY, "-B", str(RENDER_TOOL),
           plan["timeline"], "--scene", str(scene), "--out", str(out)]
    if args.cache:
        cmd += ["--cache", str(Path(args.cache).resolve())]
    env = dict(os.environ)
    env["VP_STYLE_PLAN"] = str(plan_path)
    print("运行: " + " ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=str(ROOT))
    print((r.stdout or "")[-2000:])
    if r.returncode != 0:
        print((r.stderr or "")[-3000:])
        die("增量渲染失败（退出码 %d）" % r.returncode, 4)
    result = {"schema": "style-render/1", "at": now(), "plan": str(plan_path),
              "mode": mode, "pilot": bool(args.pilot), "out": str(out),
              "videos": {}, "boxes": {}}
    bad = []
    for side, name in VIDEOS.items():
        p = out / name
        j = out / JSONLS[side]
        info = probe(p) if p.is_file() else None
        result["videos"][side] = {"file": str(p), "exists": p.is_file(), "ffprobe": info}
        if not p.is_file() or not info:
            bad.append("成片缺失或不可探测: " + str(p))
        lines = 0
        if j.is_file():
            lines = sum(1 for _ in open(j, encoding="utf-8"))
        result["boxes"][side] = {"file": str(j), "lines": lines,
                                 "expected_frames": int(plan.get("total_frames") or 0)}
        if lines != int(plan.get("total_frames") or -1):
            bad.append("boxes 行数 %d != 总帧数 %s (%s)"
                       % (lines, plan.get("total_frames"), j))
    result["ok"] = not bad
    result["problems"] = bad
    dump(plan_path.with_name("render-result.json"), result)
    print(json.dumps({"ok": result["ok"], "problems": bad,
                      "videos": result["videos"],
                      "result": str(plan_path.with_name("render-result.json"))},
                     ensure_ascii=False, indent=2))
    return 0 if not bad else 5


def cmd_components(args):
    if args.action == "list":
        entries = load_registry()
        print(json.dumps({n: {"version": e["version"], "module": e["module"],
                              "keywords": e["keywords"], "inputs": e["inputs"],
                              "style_params": e["style_params"]}
                          for n, e in entries.items()}, ensure_ascii=False, indent=2))
        return 0
    if args.action == "register":
        if not (args.name and args.module and args.version):
            die("register 需要 --name --module --version")
        data = read_json(REG_PATH)
        comps = data.setdefault("components", {})
        name = args.name
        if name in comps and not args.force:
            die("组件 %r 已登记；升级请 --force 并同步升 version" % name)
        p, errs = check_module(args.module)
        if errs:
            die("；".join(errs))
        import importlib.util
        stem = Path(args.module).stem
        spec_ = importlib.util.spec_from_file_location("comp_lib.components." + stem, p)
        m = importlib.util.module_from_spec(spec_)
        sys.modules["comp_lib.components." + stem] = m
        spec_.loader.exec_module(m)
        cls = next((v for v in vars(m).values() if getattr(v, "NAME", None) == name), None)
        if cls is None:
            die("模块里没有 NAME=%r 的组件类" % name)
        if getattr(cls, "VERSION", None) != args.version:
            die("版本不一致：代码 %r vs --version %r" % (getattr(cls, "VERSION", None), args.version))
        comps[name] = {"module": args.module, "version": args.version,
                       "keywords": [k for k in (args.keywords or "").split("/") if k.strip()],
                       "inputs": [k for k in (args.inputs or "").split("/") if k.strip()],
                       "style_params": bool(args.style_params),
                       "doc": args.doc or ""}
        data["components"] = dict(sorted(comps.items()))
        dump(REG_PATH, data)
        print(json.dumps({"registered": name, "version": args.version,
                          "module_sha256": sha256_file(str(p)),
                          "registry": str(REG_PATH)}, ensure_ascii=False, indent=2))
        return 0
    if args.action == "assets":
        if not args.input:
            die("assets 需要 --input（存在的输入文件，如 timeline.json / 需求单）")
        inp = Path(args.input).resolve()
        if not inp.is_file():
            die("--input 不存在: %s" % inp)
        entries = load_registry()
        e = entries.get(args.component)
        if e is None:
            die("组件未登记：%s" % args.component)
        if e.get("version") != args.version:
            die("版本不一致：清单 %r vs --version %r" % (e.get("version"), args.version))
        if not args.project:
            die("assets 需要 --project（项目名，用于判第二项目复用）")
        rec = {"schema": "component-asset/1", "at": now(), "project": args.project,
               "component": args.component, "version": args.version,
               "module_sha": sha256_file(str(e["path"])) if Path(e["path"]).is_file() else None,
               "input": {"path": str(inp), "sha256": sha256_file(str(inp))},
               "evidence": {"path": str(Path(args.evidence).resolve()) if args.evidence else None,
                            "sha256": sha256_file(args.evidence) if args.evidence else None},
               "note": args.note or ""}
        ASSETS.parent.mkdir(parents=True, exist_ok=True)
        with open(ASSETS, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(json.dumps(rec, ensure_ascii=False, indent=2))
        return 0
    die("未知 components 子命令: %s" % args.action)


def main(argv=None):
    p = argparse.ArgumentParser(description="风格执行：plan / render / components")
    sub = p.add_subparsers(dest="cmd", required=True)
    pp = sub.add_parser("plan", help="生成 风格执行方案.md + plan.json")
    pp.add_argument("timeline")
    pp.add_argument("--out", help="输出目录（默认 timeline 同级 风格执行-<slug>）")
    pp.add_argument("--style", help="风格 slug（必须与 timeline.meta.style 一致）")
    pp.add_argument("--styles-root", help="临时/正式风格根目录")
    pp.add_argument("--rehearsal", action="store_true",
                    help="显式试片模式（未登记风格；不得生产）")
    pr = sub.add_parser("render", help="按 plan 复跑实际渲染（双版 mp4 + boxes jsonl）")
    pr.add_argument("plan")
    pr.add_argument("--out", required=True)
    pr.add_argument("--cache")
    pr.add_argument("--scene")
    pr.add_argument("--pilot", action="store_true", help="演练风格显式试片")
    pc = sub.add_parser("components", help="组件登记与资产")
    pc.add_argument("action", choices=["list", "register", "assets"])
    pc.add_argument("--name")
    pc.add_argument("--module")
    pc.add_argument("--version")
    pc.add_argument("--keywords", help="功能词，用斜杠分隔")
    pc.add_argument("--inputs", help="数据键，用斜杠分隔")
    pc.add_argument("--style-params", action="store_true")
    pc.add_argument("--doc")
    pc.add_argument("--force", action="store_true")
    pc.add_argument("--project")
    pc.add_argument("--component")
    pc.add_argument("--input")
    pc.add_argument("--evidence")
    pc.add_argument("--note")
    args = p.parse_args(argv)
    if args.cmd == "plan":
        return cmd_plan(args)
    if args.cmd == "render":
        return cmd_render(args)
    return cmd_components(args)


if __name__ == "__main__":
    sys.exit(main())
