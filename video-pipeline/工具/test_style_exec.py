#!/usr/bin/python3 -B
"""制作端风格执行链路自测（隔离样本根，不联网、不装依赖、只读受信任组件库）。

覆盖：D 首轮 preview 只走 --rehearsal plan / --pilot render + pilot QA、新正式包 plan/
真实双版 render/final QA、内置六套逐一 plan、旧五件包兼容、缺件/改包拒绝、rehearsal 演练、
参数真驱动画面、节奏/未知组件报错、字幕 box 恒定、推近窗口、缓存依赖含风格/组件代码、
render 前现盘复核、D 旧计划兼容、旧 8 组件回归。

用法：/usr/bin/python3 -B 工具/test_style_exec.py [--base DIR]
--base 是隔离基目录，测试只重建其下由哨兵标记的本测试子目录 test-run；
默认 <自测根>/style-bridge-run；可用 STYLE_BRIDGE_ROOT 指定只读夹具根（D 输入 / L 参考），写入只落 --base。
"""
import copy
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMP = ROOT / "组件库"
sys.path.insert(0, str(COMP))
sys.path.insert(0, str(ROOT / "工具"))

from comp_lib.canvas import Geo
from comp_lib.drawing import Ctx
from comp_lib.registry_ext import ensure_registered, load_registry
from comp_lib.style import load_style
from comp_lib.theme import Theme, list_styles, scan_styles

PY = "/usr/bin/python3"
CLI = str(ROOT / "工具" / "风格执行.py")
BRIDGE = Path(os.environ.get("STYLE_BRIDGE_ROOT") or (ROOT.parent.parent / "remake" / "_selftest" / "style-bridge")).resolve()
D = BRIDGE / "D"
D_PLAN = D / "plan-fixture" / "plan.json"
D_TIMELINE = D / "timeline-fixture.json"
D_STYLE = D / "official-styles" / "fixture-style"
D_PREVIEW = D / "test-styles"
L_VERIFY = BRIDGE / "L" / "verify-d"
D_TIMELINE_A = D / "timeline-style-a.json"
D_TIMELINE_B = D / "timeline-style-b.json"
QA = str(ROOT / "工具" / "风格验收.py")
DEFAULT_BASE = ROOT.parent.parent / "remake" / "_selftest" / "style-bridge-run"
RUN_MARKER = ".style-exec-run"
FAILS = []
BUILTINS = ["a-black-boldcut", "b-cream-cards", "evidence-card-flow",
            "grid-black-ai", "yeli-ink-dark", "yeli-ink-paper"]


def check(cond, label, detail=""):
    if cond:
        print("PASS %s" % label)
    else:
        print("FAIL %s %s" % (label, detail))
        FAILS.append(label)
    return bool(cond)


def run(args, timeout=170):
    p = subprocess.run([PY, "-B", CLI] + args, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def qa_cli(plan_path, media, out, stage, timeout=170):
    p = subprocess.run([PY, "-B", QA, "--plan", str(plan_path), "--media-dir", str(media),
                        "--out", str(out), "--stage", stage],
                       capture_output=True, text=True, timeout=timeout)
    name = "风格实现验收.json" if stage == "pilot" else "成片风格验收.json"
    js = Path(out) / name
    data = json.loads(js.read_text(encoding="utf-8")) if js.is_file() else None
    return p.returncode, (p.stdout or "") + (p.stderr or ""), data


def plan(root, timeline, out, extra=(), styles=None):
    args = ["plan", str(timeline), "--styles-root", str(styles or (root / "styles")),
            "--out", str(out)] + list(extra)
    rc, log = run(args)
    js = out / "plan.json"
    data = json.loads(js.read_text(encoding="utf-8")) if js.is_file() else None
    return rc, log, data


def read_jsonl(path):
    return [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


DATA = {
    "doc_split": {"title": "长文档", "chunks": [{"label": "块 1 · 概念", "text": "正文摘要"}, {"label": "块 2 · 方法", "text": "正文摘要"}]},
    "vector_search": {"query": "如何切分文档", "points": [{"label": "doc-1", "x": 0.2, "y": 0.3}, {"label": "doc-2", "x": 0.5, "y": 0.6}, {"label": "doc-3", "x": 0.8, "y": 0.4}], "hit": "doc-2"},
    "data_flow": {"nodes": [{"id": "in", "label": "输入", "x": 0.1, "y": 0.5}, {"id": "mid", "label": "处理", "x": 0.5, "y": 0.5}, {"id": "out", "label": "输出", "x": 0.9, "y": 0.5}], "edges": [["in", "mid"], ["mid", "out"]]},
    "compare_card": {"left": {"label": "旧流程", "points": ["手动切分", "返工多"]}, "right": {"label": "新流程", "points": ["自动切分", "零返工"]}, "highlight": "right"},
    "subtitle": {"sentences": ["三个数字说明新流程更省时间"], "index": 0},
    "title_card": {"title": "流程复用", "chapter": "01", "subtitle": "示例数据"},
    "keyword_highlight": {"text": "风格参数真正驱动画面与节奏", "keywords": ["风格参数", "节奏"]},
    "zoom_pan": {"elements": [{"label": "按钮", "x": 0.62, "y": 0.4}, {"label": "列表", "x": 0.3, "y": 0.6}], "focus": {"x": 0.62, "y": 0.4}, "zoom": 2.2},
    "stage_rail": {"title": "四步链路", "steps": [{"label": "读取风格包"}, {"label": "组件匹配"}, {"label": "双版渲染"}, {"label": "验收"}], "current": 3},
    "kpi_row": {"metrics": [{"label": "出片耗时", "value": "3 天"}, {"label": "返工次数", "value": "0 次"}, {"label": "复用组件", "value": "9 个"}], "highlight": 1, "note": "示例数据"},
}
PARAMS = {"cardRadius": 24.0, "cardPadding": 32.0, "cardGap": 24.0, "titleSize": 64.0,
          "bodySize": 40.0, "easing": "easeOutCubic", "staggerProgress": 0.12}


def setup(root):
    """root 由 prepare_run_dir 新建且为空；这里只往里写，不再删除任何目录。"""
    (root / "styles").mkdir(parents=True)
    (root / "inputs").mkdir(parents=True)
    fixture = root / "styles" / "fixture-style"
    shutil.copytree(D_STYLE, fixture)
    shutil.copy2(D_TIMELINE, root / "inputs" / "timeline-fixture.json")
    for slug in ("style-a", "style-b"):
        shutil.copytree(L_VERIFY / slug, root / "styles" / slug)
    shutil.copy2(D_TIMELINE_A, root / "inputs" / "timeline-style-a.json")
    shutil.copy2(D_TIMELINE_B, root / "inputs" / "timeline-style-b.json")
    # 旧五件包：删新三件，收据降为旧版同义正式格式
    old = root / "styles" / "legacy-flow"
    shutil.copytree(D_STYLE, old)
    for n in ("style.json", "技术实现规范.md"):
        (old / n).unlink()
    if (old / "examples").is_dir():
        shutil.rmtree(old / "examples")
    rec = json.loads((old / "_registration.json").read_text(encoding="utf-8"))
    rec["schema"] = "vsa-receipt-v0.3"; rec.pop("impl_schema", None); rec.pop("extras", None)
    rec["slug"] = "legacy-flow"; rec["style_name"] = "Legacy Flow"
    write_json(old / "_registration.json", rec)
    # 缺 style.json 的新版包：任一新版信号都必须拒绝，演练也不得降级
    bad = root / "styles" / "incomplete-flow"
    shutil.copytree(D_STYLE, bad)
    (bad / "style.json").unlink()
    rec = json.loads((bad / "_registration.json").read_text(encoding="utf-8"))
    rec["slug"] = "incomplete-flow"
    write_json(bad / "_registration.json", rec)
    # 旧收据配新文件：new_signal 成立但收据非 v0.4，必须拒绝
    mix = root / "styles" / "mixed-flow"
    shutil.copytree(D_STYLE, mix)
    rec = json.loads((mix / "_registration.json").read_text(encoding="utf-8"))
    rec["schema"] = "vsa-receipt-v0.3"; rec.pop("impl_schema", None); rec.pop("extras", None)
    rec["slug"] = "mixed-flow"
    write_json(mix / "_registration.json", rec)
    # 演练候选：无收据、完整 7 件 + _preview.json approved=false
    reh = root / "styles" / "rehearsal-flow"
    shutil.copytree(D_STYLE, reh)
    (reh / "_registration.json").unlink()
    spec = json.loads((reh / "style.json").read_text(encoding="utf-8"))
    spec["slug"] = "rehearsal-flow"
    write_json(reh / "style.json", spec)
    write_json(reh / "_preview.json", {"schema": "vsa-preview-v0.5", "approved": False})
    # 首轮 preview 缺技术规范：即使没有参考清单，也不能借放宽口子降级
    nonorm = root / "styles" / "preview-nonorm"
    shutil.copytree(D_PREVIEW / "style-a", nonorm)
    (nonorm / "技术实现规范.md").unlink()
    spec = json.loads((nonorm / "style.json").read_text(encoding="utf-8"))
    spec["slug"] = "preview-nonorm"
    write_json(nonorm / "style.json", spec)
    # 已登记包少一个参考文件：参考信号存在，必须严格报缺
    partial = root / "styles" / "partial-flow"
    shutil.copytree(D_STYLE, partial)
    man = json.loads((partial / "examples" / "manifest.json").read_text(encoding="utf-8"))
    gone = man["items"][-1]["file"]
    (partial / "examples" / gone).unlink()
    spec = json.loads((partial / "style.json").read_text(encoding="utf-8"))
    spec["slug"] = "partial-flow"
    write_json(partial / "style.json", spec)
    rec = json.loads((partial / "_registration.json").read_text(encoding="utf-8"))
    rec["slug"] = "partial-flow"
    write_json(partial / "_registration.json", rec)
    os.symlink(fixture, root / "styles" / "linked-flow")
    base = json.loads((D_TIMELINE).read_text(encoding="utf-8"))
    for slug in BUILTINS + ["legacy-flow", "incomplete-flow", "rehearsal-flow",
                            "preview-nonorm"]:
        d = copy.deepcopy(base)
        d["meta"]["style"] = slug
        write_json(root / "inputs" / ("timeline-" + slug + ".json"), d)
    return root


def prepare_run_dir(base):
    """只在 --base 下重建带哨兵的本测试目录，绝不删除用户给的 base 本身。"""
    base = Path(base).resolve()
    if base.exists() and not base.is_dir():
        raise RuntimeError("隔离基不是目录：%s" % base)
    base.mkdir(parents=True, exist_ok=True)
    run = base / "test-run"
    if run.is_symlink():
        raise RuntimeError("拒绝使用软链测试目录：%s" % run)
    if run.exists():
        marker = run / RUN_MARKER
        owned = marker.is_file() and marker.read_text(encoding="utf-8").strip() == "style-exec-test-run"
        if not owned:
            raise RuntimeError("拒绝删除不是本测试创建的目录（缺哨兵 %s）：%s" % (RUN_MARKER, run))
        shutil.rmtree(run)
    run.mkdir()
    (run / RUN_MARKER).write_text("style-exec-test-run\n", encoding="utf-8")
    return run


def test_strict_scan(root):
    names = list_styles(str(root / "styles"))
    check(names == sorted(BUILTINS + ["fixture-style", "legacy-flow"]), "坏包不进入可加载全集", str(names))
    scan = scan_styles(str(root / "styles"))
    check("linked-flow" in scan and any("软链" in s for s in scan["linked-flow"]), "软链目录拒绝")
    check("incomplete-flow" in scan and any("style.json" in s for s in scan["incomplete-flow"]), "缺 style.json 被扫描拒绝")
    check("mixed-flow" in scan and any("v0.4" in s for s in scan["mixed-flow"]), "旧收据配新文件被扫描拒绝")
    check("partial-flow" in scan and any("参考" in s for s in scan["partial-flow"]),
          "少一个参考文件的已登记包被扫描拒绝")
    try:
        load_style("mixed-flow", str(root / "styles"), rehearsal=True)
        check(False, "旧收据配新文件演练也拒绝")
    except ValueError as e:
        check("v0.4" in str(e), "旧收据配新文件演练也拒绝", str(e)[:120])
    for kw in ("../fixture-style", "Fixture-Style", "a" * 60):
        try:
            load_style(kw, str(root / "styles"), rehearsal=True)
            check(False, "slug 越界拒绝 %r" % kw)
        except ValueError as e:
            check(True, "slug 越界拒绝 %r" % kw, str(e)[:80])


def test_plan_new(root):
    rc, log, d = plan(root, root / "inputs" / "timeline-fixture.json", root / "out" / "plan-fixture")
    if not check(rc == 0 and d is not None, "新正式包 plan 退出码 0", log[-300:]):
        return None
    st = d["style"]
    check(st["mode"] == "production" and st["production_allowed"], "实际模式 production")
    check(st["params"]["layout"]["cardRadius"] == 20.0, "参数取自现盘 style.json", str(st["params"]["layout"]))
    ev = st["evidence"]
    check(ev.get("source") == "style-dir" and ev.get("dir"), "证据记真实目录来源")
    norms = ev.get("norms") or {}
    check(all(k in norms for k in ("技术实现规范.md", "规范简版.md", "规范完整.md", "组件动效清单.md")), "四份规范均有摘要", str(list(norms)))
    check(any(norms[k].get("rules") or norms[k].get("forbidden") for k in norms), "规范摘要有规则/禁用条目")
    refs = ev.get("references", {}).get("items") or []
    check(len(refs) == 8 and all(r.get("sha256") for r in refs), "8 项参考均有内容 hash")
    md = (root / "out" / "plan-fixture" / "风格执行方案.md").read_text(encoding="utf-8")
    check("参数执行映射" in md and "QA 证据字段" in md, "方案 md 含参数映射与 QA 字段")
    check("关键规则" in md or "禁用条目" in md, "方案 md 含关键规则/禁用条目")
    return d


def test_plan_preview(root, slug):
    tl = root / "inputs" / ("timeline-" + slug + ".json")
    out = root / "out" / ("plan-" + slug)
    rc, log, _ = plan(root, tl, out)
    check(rc != 0 and "rehearsal" in log, "首轮 %s 不加 --rehearsal 拒绝" % slug, log[-200:])
    rc, log, d = plan(root, tl, out, extra=("--rehearsal",))
    if not check(rc == 0 and d is not None, "首轮 %s --rehearsal plan 成功" % slug, log[-300:]):
        return None
    st = d["style"]
    want = json.loads((root / "styles" / slug / "style.json").read_text(encoding="utf-8"))
    check(st["mode"] == "rehearsal" and st["production_allowed"] is False,
          "首轮 %s 标 rehearsal 且不授予生产许可" % slug)
    check(st["params"]["typography"]["titleSize"] == want["typography"]["titleSize"],
          "首轮 %s 参数仍取自现盘 style.json" % slug, str(st["params"]["typography"]))
    check(len((st["evidence"].get("references") or {}).get("items") or []) == 0,
          "首轮 %s 无参考（只允许试片）" % slug)
    check(any("examples/manifest.json" in g for g in (st["evidence"].get("gaps") or [])),
          "首轮 %s 缺口显式写无参考清单" % slug)
    return d


def test_norm_rules(root, slug):
    """L 的 vsa preview 实际 plan：14 项逐条规则 + 动效表行必须可见。"""
    planp = root / "out" / ("plan-" + slug) / "plan.json"
    md = root / "out" / ("plan-" + slug) / "风格执行方案.md"
    if not check(planp.is_file() and md.is_file(), "%s 规范显示样本存在" % slug):
        return
    d = json.loads(planp.read_text(encoding="utf-8"))
    norms = (d.get("style") or {}).get("evidence", {}).get("norms") or {}
    full = norms.get("规范完整.md") or {}
    rules = [str(x) for x in (full.get("rules") or [])]
    sections = [x for x in rules
                if "适用条件：" in x and "横版布局：" in x and "竖版布局：" in x]
    motion = [x for x in rules if "触发：" in x and "入场：" in x]
    check(len(sections) == 14, "%s plan 规范完整 14 项逐条规则" % slug, str(len(sections)))
    check(len(motion) >= 1, "%s plan 含组件动效表行" % slug, str(motion[:1]))
    check(len(full.get("forbidden") or []) >= 14, "%s plan 含 14 项禁项" % slug,
          str(len(full.get("forbidden") or [])))
    text = md.read_text(encoding="utf-8")
    for token in ("执行规范（14 项，逐条）", "1. 定位", "14. 验收",
                  "适用条件：", "禁项：", "横版布局：", "竖版布局：",
                  "组件动效表行", "触发：出现", "入场：淡入", "出场：淡出"):
        check(token in text, "%s 方案 md 可见 %s" % (slug, token))


def test_render_preview(root, slug, d):
    if d is None:
        return check(False, "首轮 %s 双版 render（plan 缺失）" % slug)
    planp = root / "out" / ("plan-" + slug) / "plan.json"
    out = root / "out" / ("render-" + slug)
    rc, log = run(["render", str(planp), "--out", str(out), "--cache", str(root / "out" / ("cache-" + slug))])
    check(rc != 0 and "演练" in log, "首轮 %s 无 --pilot 拒绝渲染" % slug, log[-200:])
    rc, log = run(["render", str(planp), "--out", str(out), "--cache", str(root / "out" / ("cache-" + slug)),
                   "--pilot"])
    if not check(rc == 0, "首轮 %s --pilot 双版 render" % slug, log[-300:]):
        return
    res = json.loads((planp.parent / "render-result.json").read_text(encoding="utf-8"))
    check(res.get("ok") is True and not res.get("problems"), "首轮 %s render-result ok" % slug,
          str(res.get("problems")))
    check(res["videos"]["landscape"]["ffprobe"]["width"] == 1920
          and res["videos"]["portrait"]["ffprobe"]["height"] == 1920,
          "首轮 %s 双版尺寸正确" % slug)
    test_boxes(out, d["total_frames"])


def test_qa_preview(root, slug):
    planp = root / "out" / ("plan-" + slug) / "plan.json"
    media = root / "out" / ("render-" + slug)
    out = root / "out" / ("qa-pilot-" + slug)
    rc, log, d = qa_cli(planp, media, out, "pilot")
    check(rc == 0, "首轮 %s pilot QA 退出码 0" % slug, "rc=%d %s" % (rc, log[-300:]))
    check(bool(d) and d.get("refs_pending") is True,
          "首轮 %s pilot QA 标无参考待建立" % slug)
    check(bool(d) and (d.get("gate") or {}).get("ok") is True,
          "首轮 %s pilot 门禁放行" % slug, str((d or {}).get("gate")))
    check(bool(d) and not (d.get("verify") or {}).get("problems"),
          "首轮 %s pilot QA 现盘校验无问题" % slug, str((d or {}).get("verify"))[:200])
    md = out / "风格实现验收报告.md"
    check(md.is_file() and "无参考待建立" in md.read_text(encoding="utf-8"),
          "首轮 %s pilot 报告写明无参考待建立" % slug)


def test_qa_final(root):
    planp = root / "out" / "plan-fixture" / "plan.json"
    media = root / "out" / "render-fixture"
    out = root / "out" / "qa-final-fixture"
    rc, log, d = qa_cli(planp, media, out, "final")
    check(rc == 0, "fixture 重新 render 后 final QA 退出码 0", "rc=%d %s" % (rc, log[-300:]))
    check(bool(d) and d.get("refs_pending") is False and (d.get("refs_declared") or 0) >= 8,
          "fixture final QA 参考清单 8 项齐", str((d or {}).get("refs_declared")))
    check(bool(d) and (d.get("gate") or {}).get("ok") is True,
          "fixture final 门禁放行")
    check(bool(d) and not (d.get("verify") or {}).get("problems"),
          "fixture final QA 现盘校验无问题", str((d or {}).get("verify"))[:200])
    check((out / "成片风格验收报告.md").is_file(), "fixture final QA 报告落盘")


def test_plan_builtins(root):
    plans = {}
    for slug in BUILTINS:
        rc, log, d = plan(root, root / "inputs" / ("timeline-" + slug + ".json"),
                          root / "out" / ("plan-builtin-" + slug))
        ok = check(rc == 0 and d is not None, "内置 %s plan 成功" % slug, log[-180:])
        if ok:
            plans[slug] = d
            ev = d["style"]["evidence"]
            check(d["style"]["mode"] == "legacy", "内置 %s 标 legacy" % slug)
            check(ev.get("source") == "builtin" and ev.get("dir") is None, "内置 %s 无目录不拼 Path(None)" % slug)
            nm = ev.get("norms", {}).get("内置扁平规范") or {}
            check(nm.get("exists") and nm.get("headings"), "内置 %s 读扁平规范" % slug)
            check(d["style"]["params"] == {} and ev.get("gaps"), "内置 %s 显式缺口不装新参数" % slug)
    return plans


def test_plan_legacy(root):
    rc, log, d = plan(root, root / "inputs" / "timeline-legacy-flow.json", root / "out" / "plan-legacy")
    if not check(rc == 0 and d is not None, "旧五件包 plan 成功", log[-300:]):
        return None
    check(d["style"]["mode"] == "legacy" and d["style"]["params"] == {}, "旧五件标 legacy 且无新参数")
    gaps = d["style"]["evidence"].get("gaps") or []
    check(any("style.json" in g for g in gaps), "旧包缺口写明无 style.json", str(gaps[:3]))
    return d


def test_bad_packages(root):
    rc, log, _ = plan(root, root / "inputs" / "timeline-incomplete-flow.json", root / "out" / "plan-incomplete")
    check(rc != 0 and ("style.json" in log or "新版包不完整" in log), "缺件新版包 plan 拒绝", log[-240:])
    rc, log, _ = plan(root, root / "inputs" / "timeline-incomplete-flow.json", root / "out" / "plan-incomplete-reh",
                      extra=("--rehearsal",))
    check(rc != 0 and "新版包不完整" in log, "缺件新版包即使 --rehearsal 也拒绝", log[-240:])
    rc, log, d = plan(root, root / "inputs" / "timeline-rehearsal-flow.json", root / "out" / "plan-rehearsal",
                      extra=("--rehearsal",))
    check(rc == 0 and d is not None and d["style"]["mode"] == "rehearsal", "完整候选显式 rehearsal 可试片", log[-200:])
    if d:
        check(d["style"]["production_allowed"] is False, "rehearsal 不授予生产许可")
    rc, log, _ = plan(root, root / "inputs" / "timeline-rehearsal-flow.json", root / "out" / "plan-rehearsal-bad")
    check(rc != 0, "未登记候选不加 --rehearsal 拒绝", log[-200:])
    rc, log, _ = plan(root, root / "inputs" / "timeline-preview-nonorm.json", root / "out" / "plan-nonorm",
                      extra=("--rehearsal",))
    check(rc != 0 and "新版包不完整" in log and "技术实现规范" in log,
          "首轮 preview 缺技术规范即使 --rehearsal 也拒绝", log[-240:])
    try:
        load_style("partial-flow", str(root / "styles"), rehearsal=True)
        check(False, "已登记包少一个参考文件被加载拒绝")
    except ValueError as e:
        check("参考" in str(e), "已登记包少一个参考文件被加载拒绝", str(e)[:160])


def test_binding(root):
    base = json.loads((root / "inputs" / "timeline-fixture.json").read_text(encoding="utf-8"))
    sh = base["shots"][0]
    sh.pop("component", None)
    sh["function"] = "对比差异"
    sh["data"] = DATA["compare_card"]
    tl = root / "inputs" / "binding.json"
    write_json(tl, base)
    rc, log, d = plan(root, tl, root / "out" / "plan-binding")
    if not check(rc == 0 and d is not None, "bindings 功能词 plan 成功", log[-200:]):
        return
    s = d["shots"][0]
    check(s.get("component") == "compare_card", "功能词「对比」映射 compare_card")
    check((s.get("match") or {}).get("type") == "binding", "匹配来源记 binding", str(s.get("match")))


def test_params_drive_drawing():
    from comp_lib.components import get_component
    ensure_registered(["kpi_row"])
    comp = get_component("kpi_row")
    def max_text_h(params):
        geo = Geo("h", "1080p")
        from PIL import Image
        img = Image.new("RGBA", (geo.width, geo.height), Theme().c("page"))
        ctx = Ctx(img, geo, Theme(), params)
        comp.draw(ctx, DATA["kpi_row"], 0.9)
        hs = [b[1][3] - b[1][1] for b in ctx.bounds if b[0] == "text"]
        return max(hs) if hs else 0
    small = max_text_h(dict(PARAMS, titleSize=40.0, bodySize=28.0))
    large = max_text_h(dict(PARAMS, titleSize=96.0, bodySize=48.0))
    check(large > small * 1.3, "typography 真驱动字号", "small=%s large=%s" % (small, large))


def test_rhythm_error(root):
    base = json.loads((root / "inputs" / "timeline-fixture.json").read_text(encoding="utf-8"))
    last = base["sentences"][-1]
    last["end"] = 13.0
    base["meta"]["total_seconds"] = 13.0
    tl = root / "inputs" / "rhythm.json"
    write_json(tl, base)
    rc, log, d = plan(root, tl, root / "out" / "plan-rhythm")
    check(rc == 1, "超长镜头 plan 退出码 1", log[-200:])
    check(d is not None and d["checks"]["errors"], "节奏违规写入 errors", str(d and d["checks"]["errors"])[:250])


def test_unknown_component(root):
    base = json.loads((root / "inputs" / "timeline-fixture.json").read_text(encoding="utf-8"))
    base["shots"][0]["component"] = "no_such_comp"
    tl = root / "inputs" / "unknown.json"
    write_json(tl, base)
    rc, log, d = plan(root, tl, root / "out" / "plan-unknown")
    check(rc == 1, "未登记组件 plan 退出码 1", log[-200:])
    check(d is not None and any("no_such_comp" in str(x) for x in (d["checks"]["errors"] + [s.get("component") for s in d["shots"]])), "未登记组件不被静默替换")


def test_camera(d):
    if d is None:
        return check(False, "推近窗口（plan 缺失）")
    shots = {s["id"]: s for s in d["shots"]}
    s3 = shots.get("p2s3") or {}
    cam = s3.get("camera") or {}
    win = cam.get("window") or {}
    check(cam.get("enabled") is True, "p2s3 按镜头推近启用")
    check(win.get("startFrame", -1) >= s3.get("frames", [0, 0])[0] and win.get("endFrame", 10 ** 9) <= s3.get("frames", [0, 0])[1], "推近窗口落在镜头内", str(win))
    check(cam.get("zoomScale") == d["style"]["params"]["camera"]["zoomScale"], "推近倍率来自 style.json", str(cam.get("zoomScale")))
    check((shots.get("p2s1", {}).get("camera") or {}).get("enabled") is False, "未声明 camera 的镜头不推近")


def test_audit(root, d):
    from 风格执行 import audit_render_inputs
    if d is None:
        return check(False, "render 前复核（plan 缺失）")
    bad, actual = audit_render_inputs(d)
    check(not bad and actual is not None and actual.mode == "production", "现盘复核通过且模式一致", str(bad))
    cases = [
        ("mode", lambda x: x["style"].__setitem__("mode", "legacy")),
        ("params", lambda x: x["style"]["params"]["layout"].__setitem__("cardRadius", 99.0)),
        ("tokens", lambda x: x["style"]["tokens"].__setitem__("page", "#000000")),
        ("收据", lambda x: x["style"]["evidence"]["registration"].__setitem__("approved", False)),
        ("参考 hash", lambda x: x["style"]["evidence"]["references"]["items"][0].__setitem__("sha256", "0" * 64)),
    ]
    for label, mutate in cases:
        m = copy.deepcopy(d)
        mutate(m)
        bad, _ = audit_render_inputs(m)
        check(bool(bad), "篡改 %s 被复核拦下" % label, str(bad)[:160])
    if D_PLAN.is_file():
        old = json.loads(D_PLAN.read_text(encoding="utf-8"))
        bad, actual = audit_render_inputs(old)
        check(not bad and actual is not None, "D 旧计划（无 norms 字段）仍兼容", str(bad))


def test_boxes(path, total):
    for side in ("horizontal", "vertical"):
        frames = read_jsonl(path / (side + ".jsonl"))
        per, bad, missing = {}, 0, 0
        for f in frames:
            subs = [b for b in f.get("boxes", []) if b.get("role") == "subtitle"]
            if not subs:
                missing += 1
            for s in subs:
                key = s.get("id")
                if key in per and per[key] != s.get("rect"):
                    bad += 1
                per[key] = s.get("rect")
        check(len(frames) == total, "%s boxes 行数=总帧数" % side, "%d vs %s" % (len(frames), total))
        check(missing == 0, "%s 每帧都有字幕 box" % side, "missing=%s" % missing)
        check(bad == 0, "%s 同句字幕 rect 恒定" % side, "bad=%s" % bad)


def test_render_new(root, d):
    if d is None:
        return check(False, "真实双版 render（plan 缺失）")
    out = root / "out" / "render-fixture"
    rc, log = run(["render", str(root / "out" / "plan-fixture" / "plan.json"),
                   "--out", str(out), "--cache", str(root / "out" / "cache-fixture")])
    if not check(rc == 0, "真实新正式路径 render 退出码 0", log[-300:]):
        return
    res = json.loads((root / "out" / "plan-fixture" / "render-result.json").read_text(encoding="utf-8"))
    check(res.get("ok") is True and not res.get("problems"), "render-result ok", str(res.get("problems")))
    check(res["videos"]["landscape"]["ffprobe"]["width"] == 1920 and res["videos"]["portrait"]["ffprobe"]["height"] == 1920, "双版尺寸正确")
    test_boxes(out, d["total_frames"])


def test_render_builtin(root):
    out = root / "out" / "render-builtin"
    rc, log = run(["render", str(root / "out" / "plan-builtin-b-cream-cards" / "plan.json"),
                   "--out", str(out), "--cache", str(root / "out" / "cache-builtin")])
    check(rc == 0, "内置 b-cream-cards 真实双版 render", log[-300:])


def test_old_components(root):
    names = list(load_registry())
    ensure_registered(names)
    check(len(names) >= 10 and "kpi_row" in names and "stage_rail" in names, "注册表含 8 旧组件 + 2 新组件", str(names))
    out = root / "out" / "regress"
    out.mkdir(parents=True, exist_ok=True)
    from comp_lib.render import render_frame
    for n in names:
        for aspect in ("h", "v"):
            try:
                res = render_frame(n, DATA[n], aspect=aspect, progress=0.9, cache_dir=out / "cache")
            except Exception as e:
                check(False, "回归 %s/%s" % (n, aspect), repr(e))
                continue
            check(Path(res).is_file() and Path(res).stat().st_size > 0, "回归 %s/%s" % (n, aspect))


def test_cache_deps(d):
    if d is None:
        return check(False, "缓存依赖（plan 缺失）")
    files = [c["file"] for c in d["cache_deps"]]
    check(any("style.json" in f for f in files), "缓存依赖含 style.json")
    check(any("examples" in f for f in files), "缓存依赖含参考文件")
    check(any("components/" in f and f.endswith(".py") for f in files), "缓存依赖含组件代码")
    check(all(c.get("sha256") for c in d["cache_deps"]), "缓存依赖逐项有 sha256")


def main():
    base = DEFAULT_BASE
    argv = sys.argv[1:]
    if len(argv) >= 2 and argv[0] == "--base":
        base = Path(argv[1]).resolve()
    if not D_STYLE.is_dir() or not D_TIMELINE.is_file():
        print("缺少只读 D 输入：%s" % D)
        return 2
    if not L_VERIFY.is_dir():
        print("缺少 L 最新 preview 根：%s" % L_VERIFY)
        return 2
    print("base=%s" % base)
    run_dir = prepare_run_dir(base)
    print("run=%s" % run_dir)
    setup(run_dir)
    test_strict_scan(run_dir)
    d = test_plan_new(run_dir)
    test_render_new(run_dir, d)
    test_qa_final(run_dir)
    for slug in ("style-a", "style-b"):
        pd = test_plan_preview(run_dir, slug)
        test_norm_rules(run_dir, slug)
        test_render_preview(run_dir, slug, pd)
        test_qa_preview(run_dir, slug)
    test_plan_builtins(run_dir)
    test_plan_legacy(run_dir)
    test_bad_packages(run_dir)
    test_binding(run_dir)
    test_params_drive_drawing()
    test_rhythm_error(run_dir)
    test_unknown_component(run_dir)
    test_camera(d)
    test_audit(run_dir, d)
    test_render_builtin(run_dir)
    test_old_components(run_dir)
    test_cache_deps(d)
    print("")
    if FAILS:
        print("失败 %d 项：%s" % (len(FAILS), ", ".join(FAILS)))
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
