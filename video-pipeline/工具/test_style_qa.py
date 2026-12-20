#!/usr/bin/python3 -B
"""风格验收自测（不联网、不装依赖、只读传入的夹具目录）。

覆盖 D 联调场景：候选试片（无参考 → 待建立）、成片 fixture（8 项参考含 2 个视频）、
错风格换片、旧计划漂移、篡改 mode 冒充正式、缺参考进 final、boxes 与成片不同版、
黑视频、候选进成片被门禁拒绝。

用法：/usr/bin/python3 -B 工具/test_style_qa.py [--base <夹具根>] [--work <落盘目录>] [--plan p] [--media d]
默认 --base = <自测根>/style-bridge-run/test-run（自动发现 plan-*/render-* 配对；夹具根用 STYLE_BRIDGE_ROOT 指定，只读），
默认 --work = 同目录 qa-run；所有负例只写进其下随机子目录，不删除任何已有目录。
先跑 test_style_exec.py 生成 I/test-run 的 plan/render，再跑本测试。
夹具全缺且未显式给 --plan/--media 时退出 2，不假装跑过。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = str(ROOT / "工具" / "风格验收.py")
PY = "/usr/bin/python3"
FAILS = []
SKIPS = []


def check(cond, label, detail=""):
    if cond:
        print("PASS %s" % label)
    else:
        print("FAIL %s %s" % (label, detail))
        FAILS.append(label)
    return bool(cond)


def skip(label, why):
    print("SKIP %s：%s" % (label, why))
    SKIPS.append(label)


def run(args, timeout=240):
    p = subprocess.run([PY, "-B", CLI] + [str(a) for a in args],
                       capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def qa(plan, media, out, stage, timeout=240):
    rc, log = run(["--plan", plan, "--media-dir", media, "--out", out, "--stage", stage], timeout)
    js = Path(out) / (("风格实现验收.json") if stage == "pilot" else ("成片风格验收.json"))
    data = None
    if js.is_file():
        data = json.loads(js.read_text(encoding="utf-8"))
    return rc, log, data


def gate_payload(log):
    """门禁拒绝时只打印 JSON 到 stdout（不写报告），从日志里取回结构。"""
    i = log.find("{")
    if i < 0:
        return None
    try:
        return json.loads(log[i:])
    except ValueError:
        return None


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def dump(obj, p):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def discover(base):
    """在夹具根（及其一级子目录）里找 plan-*/render-* 配对，按同名后缀配对。"""
    found = {}
    if not base or not Path(base).is_dir():
        return found
    roots = [Path(base)] + [d for d in sorted(Path(base).iterdir()) if d.is_dir()]
    for root in roots:
        plans = {}
        for d in sorted(root.iterdir()):
            if d.is_dir() and d.name.startswith("plan-") and (d / "plan.json").is_file():
                plans[d.name[len("plan-"):]] = d / "plan.json"
        for suf, plan in plans.items():
            media = root / ("render-" + suf)
            if media.is_dir() and (media / "horizontal.mp4").is_file() and (media / "vertical.mp4").is_file():
                found.setdefault(suf, {"plan": plan, "media": media, "note": None})
    return found


def build_tampered(src_plan, out):
    p = load(src_plan)
    p.setdefault("style", {})
    p["style"]["mode"] = "production"
    p["style"]["production_allowed"] = True
    p["style"].setdefault("evidence", {})["production_allowed"] = True
    dump(p, out)
    return out


def build_noref(src_plan, work):
    p = load(src_plan)
    sdir = Path(p["style"]["dir"])
    sub = Path(tempfile.mkdtemp(prefix="noref-", dir=str(work)))
    dst = sub / "style"
    shutil.copytree(str(sdir), str(dst))
    man = dst / "examples" / "manifest.json"
    if man.is_file():
        man.unlink()
    p["style"]["dir"] = str(dst)
    out = sub / "plan.json"
    dump(p, out)
    return out


def build_boxes_shift(media, work):
    src = Path(media)
    sub = Path(tempfile.mkdtemp(prefix="boxes-", dir=str(work)))
    dst = sub / "media"
    dst.mkdir()
    for name in ("horizontal.mp4", "vertical.mp4"):
        d = dst / name
        if not d.exists():
            try:
                os.link(str(src / name), str(d))
            except OSError:
                shutil.copyfile(str(src / name), str(d))
    shifted = 0
    for name in ("horizontal.jsonl", "vertical.jsonl"):
        s = src / name
        if not s.is_file():
            continue
        lines = []
        for line in s.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            for b in rec.get("boxes") or []:
                if b.get("role") in ("text", "subtitle"):
                    r = b.get("rect") or [0, 0, 0, 0]
                    b["rect"] = [int(r[0]) + 420, int(r[1]), int(r[2]) + 420, int(r[3])]
                    shifted += 1
            lines.append(json.dumps(rec, ensure_ascii=False))
        (dst / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return (dst if shifted else None), shifted


def build_black(media, work):
    ff = shutil.which("ffmpeg")
    if not ff:
        return None, "本机无 ffmpeg"
    sub = Path(tempfile.mkdtemp(prefix="black-", dir=str(work)))
    dst = sub / "media"
    dst.mkdir()
    for name, size in (("horizontal.mp4", "1920x1080"), ("vertical.mp4", "1080x1920")):
        out = dst / name
        if not out.is_file():
            subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i",
                            "color=c=black:s=%s:d=6" % size, "-pix_fmt", "yuv420p",
                            "-r", "30", str(out)], check=True, timeout=170)
    for name in ("horizontal.jsonl", "vertical.jsonl"):
        s = Path(media) / name
        if s.is_file():
            shutil.copyfile(str(s), str(dst / name))
    return dst, ""


def build_stale(src_plan, work):
    p = load(src_plan)
    deps = p.get("cache_deps") or []
    if not deps:
        return None
    deps[0]["sha256"] = "0" * 64
    sub = Path(tempfile.mkdtemp(prefix="stale-", dir=str(work)))
    out = sub / "plan.json"
    dump(p, out)
    return out


def main(argv):
    run = ROOT.parent.parent / "remake" / "_selftest" / "style-bridge-run"
    base = run / "test-run"
    work = run / "qa-run"
    plan_opt = None
    media_opt = None
    i = 1
    while i < len(argv):
        if argv[i] == "--base":
            base = Path(argv[i + 1]); i += 2
        elif argv[i] == "--work":
            work = Path(argv[i + 1]); i += 2
        elif argv[i] == "--plan":
            plan_opt = Path(argv[i + 1]); i += 2
        elif argv[i] == "--media":
            media_opt = Path(argv[i + 1]); i += 2
        else:
            print("未知参数：%s" % argv[i])
            return 2
    work.mkdir(parents=True, exist_ok=True)

    fx = discover(base)
    if plan_opt and media_opt:
        fx.setdefault("explicit", {"plan": plan_opt, "media": media_opt, "note": None})
    if not fx:
        found_plans = [str(p) for p in Path(base).rglob("plan.json")] if Path(base).is_dir() else []
        print("缺夹具：%s 下没有 plan-*/render-* 配对，也没给 --plan/--media" % base)
        if found_plans:
            print("  找到这些 plan.json（自行配对 render-* 后可用 --plan/--media 指定）：%s" % found_plans)
        return 2
    print("夹具根：%s" % base)
    for k in sorted(fx):
        print("  %-8s plan=%s media=%s" % (k, fx[k]["plan"], fx[k]["media"] or ("（%s）" % fx[k]["note"])))

    style_a = fx.get("style-a")
    style_b = fx.get("style-b")
    fixture = fx.get("fixture") or fx.get("explicit") or style_a

    if style_a and style_a["media"]:
        rc, log, d = qa(style_a["plan"], style_a["media"], work / "pilot-a", "pilot")
        check(rc == 0, "候选试片退出码 0", "rc=%d %s" % (rc, log[-300:]))
        check(bool(d) and d.get("refs_pending") is True, "试片标记「无参考待建立」", str((d or {}).get("refs_pending")))
        md = work / "pilot-a" / "风格实现验收报告.md"
        check(md.is_file() and "无参考待建立" in md.read_text(encoding="utf-8"),
              "试片报告写明无参考待建立", str(md))
        check(bool(d) and not (d.get("verify") or {}).get("problems"), "候选试片未撞依赖/收据问题",
              str((d or {}).get("verify"))[:200])
        check(bool(d) and d.get("gate", {}).get("ok") is True,
              "候选在试片口径门禁放行（reasons 仅提示）",
              str((d or {}).get("gate", {}).get("reasons"))[:200])
        if style_a["plan"].is_file():
            rc2, log2, d2 = qa(style_a["plan"], style_a["media"], work / "final-a", "final")
            check(rc2 == 3, "候选进成片被拒退出码 3", "rc=%d" % rc2)
            check("rehearsal" in log2 and "production_allowed" in log2,
                  "候选拒绝说明 mode/allowed 原因", log2[:300])
            check(not (work / "final-a" / "成片风格验收报告.md").is_file(),
                  "候选被拒时不写正式报告")
    else:
        skip("候选试片（无参考）", (style_a or {}).get("note") or "缺 plan-style-a")

    if fixture and fixture["media"]:
        rc, log, d = qa(fixture["plan"], fixture["media"], work / "final-fixture", "final")
        check(rc == 0, "成片口径退出码 0", "rc=%d %s" % (rc, log[-400:]))
        n = (d or {}).get("refs_declared") or 0
        check(bool(d) and n >= 4 and d.get("refs_pending") is False,
              "成片参考清单非空（%s 项）" % n, str((d or {}).get("refs_pending")))
        items = ((d or {}).get("refs") or {})
        rows = list(items.get("landscape") or []) + list(items.get("portrait") or [])
        vids = [r for r in rows if "视频" in str(r.get("ref_note") or "")]
        check(bool(vids), "视频参考按真实解码帧取材", str((vids[0].get("ref_note") if vids else "无")))
        pics = [r for r in rows if r.get("compare") and (work / "final-fixture" / r["compare"]).is_file()]
        check(len(pics) == len(rows) and len(rows) > 0, "参考对照图全部落盘", "%d/%d" % (len(pics), len(rows)))
        dims = sorted({c["dim"] for c in (((d or {}).get("sides") or {}).get("landscape") or {}).get("checks", [])})
        check(len(dims) == 9, "分维 9 项齐", str(dims))
        check(bool(d) and (d.get("refs_note") or d), "成片报告可读", "")
    else:
        skip("成片 fixture 口径", (fixture or {}).get("note") or "缺 plan-fixture/render-fixture")

    if style_a and style_a["media"] and style_b and style_b["media"]:
        rc, log, d = qa(style_a["plan"], style_b["media"], work / "swap-video", "pilot")
        e = (d or {}).get("verdict", {}).get("errors", [])
        check(rc == 1, "错风格换片退出码 1", "rc=%d" % rc)
        check(any("token page" in x for x in e), "错风格报 token page 占比不足", str(e)[:200])
        check(any("token surface" in x for x in e), "错风格报 token surface 占比不足")
        check(any("卡面主色" in x for x in e), "错风格报卡面主色偏离")
    else:
        skip("错风格换片", "缺 style-b 夹具")

    cand = list(Path(base).rglob("neg/stale-plan.json")) if Path(base).is_dir() else []
    neg = cand[0] if cand else (build_stale(fixture["plan"], work) if fixture else None)
    if neg and Path(neg).is_file() and fixture and fixture["media"]:
        rc, log, _d = qa(neg, fixture["media"], work / "stale-final", "final")
        pay = gate_payload(log) or {}
        check(rc == 3, "旧计划漂移退出码 3", "rc=%d" % rc)
        check("依赖文件已变更" in log, "漂移点名依赖文件", log[:300])
        check(bool((pay.get("gate") or {}).get("drift")), "gate 记录漂移清单",
              str((pay.get("gate") or {}).get("drift"))[:200])
        print("      （stale plan 取自 %s）" % neg)
    else:
        skip("旧计划漂移", "缺 neg/stale-plan.json")

    if style_a and style_a["media"]:
        tp = build_tampered(style_a["plan"], work / "tampered-plan.json")
        rc, log, _d = qa(tp, style_a["media"], work / "tampered-final", "final")
        pay = gate_payload(log) or {}
        probs = (pay.get("verify") or {}).get("problems") or []
        check(rc == 3, "篡改 mode 冒充正式退出码 3", "rc=%d" % rc)
        check(bool(probs), "篡改靠复用 风格执行.py 校验被看穿", str(probs)[:240])
        check(all(x in json.dumps(pay, ensure_ascii=False) for x in ("production_allowed", "mode")),
              "门禁 payload 仍回显被篡改字段与校验结论")
    else:
        skip("篡改 mode 冒充正式", "缺 style-a 夹具")

    if fixture and fixture["media"]:
        norp = build_noref(fixture["plan"], work)
        rc, log, _d = qa(norp, fixture["media"], work / "noref-final", "final")
        pay2 = gate_payload(log) or {}
        probs2 = (pay2.get("verify") or {}).get("problems") or []
        check(rc == 3, "正式风格缺参考进成片被拒退出码 3", "rc=%d" % rc)
        check(any("manifest.json" in x or "参考" in x for x in probs2),
              "缺参考被点名（参考清单/风格包文件）", str(probs2)[:240])
        rc, log, d = qa(norp, fixture["media"], work / "noref-pilot", "pilot")
        check(bool(d) and d.get("refs_pending") is True and rc == 0,
              "缺参考试片仍放行并标待建立", "rc=%d pending=%s" % (rc, (d or {}).get("refs_pending")))
    else:
        skip("缺参考进成片", "缺 fixture 夹具")

    if style_a and style_a["media"]:
        bm, cnt = build_boxes_shift(style_a["media"], work)
        if bm:
            rc, log, d = qa(style_a["plan"], bm, work / "boxes-shift", "pilot")
            e = (d or {}).get("verdict", {}).get("errors", [])
            check(rc == 1, "boxes 与成片不同版退出码 1", "rc=%d" % rc)
            check(any("文字区无内容像素" in x for x in e),
                  "boxes 错位报文字区无内容像素（%d 个框移位）" % cnt, str(e)[:260])
        else:
            skip("boxes 错位", "缺 boxes jsonl 或没有文字框")
        blk, why = build_black(style_a["media"], work)
        if blk:
            rc, log, d = qa(style_a["plan"], blk, work / "black", "pilot")
            e = (d or {}).get("verdict", {}).get("errors", [])
            check(rc == 1, "黑视频退出码 1", "rc=%d" % rc)
            check(any("内容像素" in x for x in e) or "黑场" in log,
                  "黑视频被判内容全空/黑场", str(e)[:200])
        else:
            skip("黑视频", why)
    else:
        skip("boxes 错位 / 黑视频", "缺 style-a 夹具")

    print("")
    if SKIPS:
        print("SKIP %d：%s" % (len(SKIPS), " / ".join(SKIPS)))
    if FAILS:
        print("FAILED %d：%s" % (len(FAILS), " / ".join(FAILS)))
        return 1
    print("ALL PASS")
    return 0


if sys.version_info < (3, 6):
    print("需要 python3")
    sys.exit(2)
sys.exit(main(sys.argv))
