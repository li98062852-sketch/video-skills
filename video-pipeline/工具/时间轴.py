#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""时间轴.py — 视频制作单源时间轴：生成与校验（纯 Python 标准库，不联网、不装依赖）。

单一事实源 = 一份 timeline.json（字段契约见 时间轴.md）：
  meta      标题/帧率/旁白来源(tts|self)/风格/横竖画幅/总时长
  sentences 已确认逐句稿 + 实测起止时间(tts)或自录估时(self)
  chapters  章节（first_sentence 引用句ID）
  shots     镜头：引用句ID、功能标签(≤12字)、画面描述、触发旁白动作结果、横竖布局
  terms     术语表：canonical + 禁用别名

 子命令：
   generate      timeline.json -> structure.md / storyboard.md / 口播稿.md / 字幕.srt / 发布章节.md
   plan          已确认内容单.md（或普通逐句稿）-> project.json：句ID+口播文字+章节+源哈希；
                 可选 --style 已选slug [--styles-root 库]：库校验通过才写 meta.style（不动逐句/章节/标题）
   styles        列出风格库可加载风格（内置六套 + styles/ 通过校验的增量目录）与拒绝原因
  merge         按相同句ID把实测时间 JSON 的 sentences 数组合并 -> timeline.json（文字/ID 不符即拒绝）
  check         校验源 JSON（+ --dir 交付核对；--approved 已确认内容单独立原文比对；--strict 正式清单）
  verify-docs   核对已有 口播稿.md 与 字幕.srt（只读；口播稿支持逐句行或 markdown 表格）
  check-product 只读扫描成品目录：有 timeline.json 走同源核对；否则口播稿×SRT 交叉核对。
                一对多拆字幕（一句拆多条 cue）按「规范空白后全文按序对齐」核对，并查时间合法性；
                缺件（口播稿/字幕只有其一）、没找到任何交付物都不返回 0。
                --strict 额外校验正式交付清单：双视频、双封面、README、元数据等。
  cache-key     输出每镜缓存键（增量重渲染用）
  affected      对比新旧两份 timeline.json，列出受影响镜头

 只做机械校验；可读性/构图/实际渲染字号等人工视觉审核不在其范围（见 时间轴.md）。
 plan --style 只做「风格库校验 + 绑定」，风格校验直接复用 组件库/comp_lib/theme.py，不复制第二套规则；
 内容单风格行若已明确多个风格、或是候选、或落在库外，一律报错，不静默替换。
generate 只写 --dir 指定目录；check / verify-docs / check-product 绝不写文件。
"""
import argparse, difflib, hashlib, importlib.util, json, re, sys
from pathlib import Path

TOL = 0.05          # 核对时间容差（秒）
CN = "零一二三四五六七八九"
IMG_EXTS = (".jpg", ".jpeg", ".png", ".webp")   # 封面认可格式


def cn_num(n):
    """0..9999 -> 中文数字；越界返回 None（数字漂移检测用）。"""
    if not isinstance(n, int) or n < 0 or n > 9999:
        return None
    names = ["", "十", "百", "千"]
    d = [int(c) for c in str(n)]
    L = len(d)
    out = ""
    for i, dg in enumerate(d):
        unit = names[L - 1 - i]
        if dg == 0:
            if out and not out.endswith("零"):
                out += "零"
            continue
        out += unit if (dg == 1 and unit == "十" and i == 0) else CN[dg] + unit
    return out.rstrip("零") or "零"


def fmt_srt(t):
    t = max(0.0, t)
    s = int(t)
    ms = int(round((t - s) * 1000))
    if ms == 1000:
        s, ms = s + 1, 0
    return "%02d:%02d:%02d,%03d" % (s // 3600, s % 3600 // 60, s % 60, ms)


def fmt_mmss(t):
    return "%02d:%05.2f" % (int(t // 60), t - int(t // 60) * 60)


def parse_mmss(s):
    m = re.match(r"(\d+):(\d+)\.(\d+)$", s)
    if not m:
        return None
    return int(m.group(1)) * 60 + int(m.group(2)) + int(m.group(3)) / (10 ** len(m.group(3)))


def one(s):
    return (s or "").replace("\n", "；").replace("|", "／")


def norm(s):
    """规范空白：去掉全部空白字符后比较。"""
    return re.sub(r"\s+", "", s or "")


def load(p):
    try:
        data = json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception as e:
        print(f"错误: 读取失败 {p}: {e}")
        sys.exit(2)
    if not isinstance(data, dict):
        print("错误: 根节点必须是 JSON 对象")
        sys.exit(2)
    return data


def parse_srt(text):
    """标准 SRT -> [(start, end, text)]，按出现顺序。"""
    cues = []
    for b in re.split(r"\n\s*\n", text.replace("\r", "")):
        lines = [l for l in b.strip().splitlines() if l.strip()]
        if len(lines) < 2:
            continue
        m = re.match(r"(\d\d):(\d\d):(\d\d),(\d\d\d)\s*-->\s*(\d\d):(\d\d):(\d\d),(\d\d\d)", lines[1])
        if not m:
            continue
        st = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + int(m.group(4)) / 1000
        en = int(m.group(5)) * 3600 + int(m.group(6)) * 60 + int(m.group(7)) + int(m.group(8)) / 1000
        cues.append((st, en, "".join(lines[2:])))
    return cues


def parse_script(text):
    """口播稿 -> (mode, rows)。
    mode="line": rows=[(句ID, start或None, end或None, 文本)]（逐句行格式）。
    mode="table": rows=[(序号, 文本)]（markdown 表格 | # | 文本 |，无逐句时间）。
    """
    lines = []
    for ln in text.replace("\r", "").splitlines():
        m = re.match(r"^(\S+)\s+(\d{2}:\d{2}\.\d{2})-(\d{2}:\d{2}\.\d{2})\s+(.+)$", ln.strip())
        if m:
            lines.append((m.group(1), parse_mmss(m.group(2)), parse_mmss(m.group(3)), m.group(4).strip()))
    if lines:
        return "line", lines
    table = []
    for ln in text.replace("\r", "").splitlines():
        m = re.match(r"^\s*\|\s*\d+\s*\|\s*(.+?)\s*\|\s*$", ln)
        if m:
            table.append(m.group(1))
    if table:
        return "table", table
    return None, []


def check_cue_times(cues):
    """SRT 时间合法性：0≤start<end、时间升序、相邻不重叠（容差 TOL）。"""
    errs = []
    prev = None
    for i, c in enumerate(cues, 1):
        st, en, _ = c
        if st < 0:
            errs.append(f"SRT 第{i}条 start<0（越界）")
        if en <= st:
            errs.append(f"SRT 第{i}条 end<=start（越界）")
        if prev is not None:
            if st < prev[0] - 1e-9:
                errs.append(f"SRT 第{i}条 start 早于上一条 start（错序）")
            if st < prev[1] - TOL:
                errs.append(f"SRT 第{i}条与上一条时间重叠（start={st:.3f} < 上条 end={prev[1]:.3f}）")
        prev = c
    return errs


def align_cues(sents, cues):
    """一对多对齐：按序消费 cue，规范空白后累计文本等于下一句全文即完成一句。
    返回 (errors, spans)；spans[i] = 该句占用的 (首cue号, 末cue号)。"""
    errs, spans = [], []
    ci = 0
    for k, want in enumerate(sents, 1):
        goal = norm(want)
        buf, first = "", ci
        while ci < len(cues) and len(buf) < len(goal):
            buf += norm(cues[ci][2])
            ci += 1
        if buf != goal:
            got = buf[:24] or "（SRT 已用尽）"
            errs.append(f"第{k}句文字漂移/错位：口播稿「{goal[:24]}」vs SRT 累计「{got}」")
            if ci >= len(cues):
                errs.append(f"第{k}句起 SRT 条目不足（漏句）")
                break
        spans.append((first + 1, ci))
    if ci < len(cues):
        errs.append(f"SRT 末尾多出 {len(cues) - ci} 条未与口播稿对上（多句）")
    return errs, spans


def cross_check(script_text, srt_text):
    """无源核对：口播稿×字幕.srt 全文按序 + 时间合法性。返回错误列表。"""
    errs = []
    mode, rows = parse_script(script_text)
    if not rows:
        errs.append("口播稿.md 无法解析：需为「句ID MM:SS.ss-MM:SS.ss 文本」行或 markdown 表格「| # | 文本 |」")
    cues = parse_srt(srt_text)
    if not cues:
        errs.append("字幕.srt 无法解析")
    if errs:
        return errs
    errs += check_cue_times(cues)
    if mode == "table":
        e, _ = align_cues(rows, cues)
        errs += e
    else:  # line 格式：逐句带时间，先文本对齐（同样允许一对多），再逐句时间比对
        e, spans = align_cues([r[3] for r in rows], cues)
        errs += e
        for i, r in enumerate(rows):
            if i >= len(spans) or r[1] is None:
                continue
            st, en, _ = cues[spans[i][0] - 1]
            en2 = cues[spans[i][1] - 1][1]
            if abs(st - r[1]) > TOL or abs(en2 - r[2]) > TOL:
                errs.append(f"{r[0]} 时间漂移：稿{fmt_srt(r[1])}-{fmt_srt(r[2])} srt{fmt_srt(st)}-{fmt_srt(en2)}")
    return errs


NARR_RE = re.compile(r"口播|章节过渡")


def extract_narration(text):
    """内容单 -> (口播句列表, 章节标题列表)。
    只采集「### 口播文案」「**口播**」「### 章节过渡」之下的 > 引用行；
    画面示例、概述复述、代码块、表格一律不收。
    章节 = ## 标题（取「｜」后段），只保留含口播句的章节，按出现顺序。"""
    texts, chapters = [], []
    cur, on, in_code = None, False, False   # cur = [章节标题, 首句下标或 None]
    for raw in text.replace("\r", "").split("\n"):
        line = raw.strip()
        if line.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        m = re.match(r"^(#{1,6})\s*(.+)$", line)
        if m:
            on = bool(NARR_RE.search(m.group(2)))
            if m.group(1) == "##":
                if cur is not None:
                    chapters.append(cur)
                t = m.group(2).strip()
                cur = [t.split("｜", 1)[1].strip() if "｜" in t else t, None]
            continue
        bm = re.match(r"^\*\*([^*]+)\*\*:?\s*$", line)
        if bm:
            on = bool(NARR_RE.search(bm.group(1)))
            continue
        if line.startswith(">"):
            q = line.lstrip(">").strip()
            if q and on:
                if cur is not None and cur[1] is None:
                    cur[1] = len(texts)
                texts.append(q)
    if cur is not None:
        chapters.append(cur)
    return texts, [(t, i) for t, i in chapters if i is not None]


def extract_plain(text):
    """普通逐句稿：每个非空行一句，去掉行首编号 / 列表标记 / 句ID 前缀。"""
    out = []
    for raw in text.replace("\r", "").split("\n"):
        line = raw.strip()
        if not line or line.startswith(("#", ">", "|", "```")):
            continue
        line = re.sub(r"^(?:\d+[.、)）]\s*|[-*]\s+|s\d+\s+)+", "", line).strip()
        if line:
            out.append(line)
    return out


def extract_title(text):
    """标题：优先「| 视频标题 |」表行，否则首个一级标题；都没找到返回 None。"""
    title, h1 = None, None
    for raw in text.replace("\r", "").split("\n"):
        line = raw.strip()
        if title is None and line.startswith("|") and line.endswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) >= 2 and cells[0] == "视频标题":
                title = cells[1]
        if h1 is None and line.startswith("# ") and not line.startswith("##"):
            h1 = line[2:].strip()
    return title or h1


# ---------- 风格库对接（复用 组件库/comp_lib 的 theme + style.load_style，不另写一套校验） ----------
_STYLE_LIB = Path(__file__).resolve().parent.parent / "组件库" / "comp_lib" / "theme.py"
_style_lib_mod = None
_style_exec_mod = None

STYLE_DISPLAY = {
    "a-black-boldcut": "A · 黑底大字快剪型",
    "b-cream-cards": "B · 奶油卡片动效型",
    "grid-black-ai": "黑网格 · AI工具教程",
    "yeli-ink-paper": "纸墨",
    "yeli-ink-dark": "炭黑",
    "evidence-card-flow": "证据卡片流",
}

# 旧名（归一化后）-> slug：兼容 A/B 前缀、· 间隔、「型／动效」后缀，以及旧英文文件名 ink-paper / ink-dark
STYLE_ALIASES = {
    "黑底大字快剪": "a-black-boldcut",
    "奶油卡片": "b-cream-cards",
    "黑网格": "grid-black-ai",
    "黑网格ai工具教程": "grid-black-ai",
    "纸墨": "yeli-ink-paper",
    "ink-paper": "yeli-ink-paper",
    "炭黑": "yeli-ink-dark",
    "ink-dark": "yeli-ink-dark",
    "证据卡片流": "evidence-card-flow",
}


def style_lib():
    """按文件路径加载 comp_lib/theme.py（只用标准库，不执行外部代码）。缺失即抛 RuntimeError。"""
    global _style_lib_mod
    if _style_lib_mod is not None:
        return _style_lib_mod
    if not _STYLE_LIB.is_file():
        raise RuntimeError(f"找不到风格库校验模块：{_STYLE_LIB}")
    spec = importlib.util.spec_from_file_location("comp_lib_theme_for_timeline", str(_STYLE_LIB))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _style_lib_mod = mod
    return mod


def style_exec_lib():
    """按包导入制作端 comp_lib.style：增量风格的新版完整包校验与制作端共用同一份 load_style。"""
    global _style_exec_mod
    if _style_exec_mod is not None:
        return _style_exec_mod
    if not _STYLE_LIB.is_file():
        raise RuntimeError(f"找不到风格库校验模块：{_STYLE_LIB}")
    lib_dir = str(_STYLE_LIB.parent.parent)
    if lib_dir not in sys.path:
        sys.path.insert(0, lib_dir)
    from comp_lib import style as mod
    _style_exec_mod = mod
    return mod


def style_names(root=None):
    """-> (可加载 slug 列表, 未通过校验的 slug -> 原因列表)。
    内置六套恒可用；增量目录先过 theme 五件/收据，再过 load_style 新版完整包校验（不降级 legacy）。"""
    mod = style_lib()
    presets = set(getattr(mod, "PRESETS", {}))
    names, bad = [], {s: list(r) for s, r in mod.scan_styles(root).items() if r}
    for slug in mod.list_styles(root):
        if slug in presets:
            names.append(slug)
            continue
        try:
            spec = style_exec_lib().load_style(slug, str(root) if root else None)
        except (ValueError, RuntimeError, OSError) as e:
            bad[slug] = [str(e)]
            continue
        if not spec.production_allowed:
            bad[slug] = ["未正式批准，仅演练可用：%s" % "；".join(spec.gaps[:4])]
            continue
        names.append(slug)
    return names, bad


def norm_style(s):
    """风格名归一：去空白/间隔号/全角符号，去 A/B 名前缀与「型／动效」后缀。"""
    s = re.sub(r"[·•・.\s　]", "", (s or "").strip().lower())
    s = s.replace("stylesystem", "")
    s = re.sub(r"^v1", "", s)
    s = re.sub(r"^[ab](?=[黑奶证纸炭])", "", s)
    for suf in ("型", "动效", "风格"):
        if s.endswith(suf) and len(s) > len(suf):
            s = s[:-len(suf)]
    return s


def resolve_style(token, root=None, names=None):
    """风格名 -> 库内 slug：只认库内 slug、旧中文名（归一后精确命中）或展示名精确归一，未入库返回 None。
    不做子串猜测，避免「不要奶油卡片」这类整句被硬套成某个现有风格。"""
    raw = (token or "").strip().strip("【】「」“”").strip()
    if not raw:
        return None
    if names is None:
        names, _bad = style_names(root)
    if raw in names:
        return raw
    n = norm_style(raw)
    if not n:
        return None
    slug = STYLE_ALIASES.get(n)
    if slug in names:
        return slug
    for s in names:
        if norm_style(STYLE_DISPLAY.get(s, "")) == n:
            return s
    return None


_STYLE_CELL_RE = re.compile(r"^\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|$")
_MODULE1_RE = re.compile(r"^(##+|###)\s*(?:0?1|一)[、.．·｜|\s]*(?:视频基本信息|交付定义)")


def parse_style_cell(raw, root=None):
    """解析内容单 **01 视频基本信息** 模块的风格行（不碰「字幕风格」等其它模块表行）。
    state：absent/undecided/candidates/single/conflict/invalid；候选与待确认是合法起草状态。"""
    lines = raw.replace("\r", "").split("\n")
    start = next((i for i, l in enumerate(lines) if _MODULE1_RE.match(l.strip())), None)
    if start is None:
        return {"state": "absent", "note": "未找到 01 视频基本信息模块"}
    level = len(_MODULE1_RE.match(lines[start].strip()).group(1))
    val = None
    for line in lines[start + 1:]:
        s = line.strip()
        m = re.match(r"^(#+)\s", s)
        if m and len(m.group(1)) <= level:
            break
        m = _STYLE_CELL_RE.match(s)
        if m and "风格" in m.group(1) and "字幕" not in m.group(1):
            val = m.group(2).strip().strip("【】").strip()
            break
    if val is None:
        return {"state": "absent"}
    if not val:
        return {"state": "undecided", "value": ""}
    if re.search(r"待确认|待定|待制片确认", val):
        return {"state": "undecided", "value": val}
    if re.search(r"已审核入库|六选一|或\s*styles", val):
        return {"state": "undecided", "value": val, "note": "模板菜单未替换"}
    cand = "候选" in val
    slugs, unknown = [], []
    for part in re.split(r"[/／｜|、；;，,]+|或者|或", val):
        part = re.sub(r"^候选[:：]?\s*", "", part.strip()).strip().strip("【】").strip()
        if not part or part == "等":
            continue
        slug = resolve_style(part, root)
        if slug:
            if slug not in slugs:
                slugs.append(slug)
        elif len(part) >= 2:
            unknown.append(part)
    if unknown:
        return {"state": "invalid", "value": val, "detail": "、".join(unknown)}
    if cand:
        return {"state": "candidates", "value": val, "slugs": slugs}
    if len(slugs) > 1:
        return {"state": "conflict", "value": val, "slugs": slugs}
    if len(slugs) == 1:
        return {"state": "single", "value": val, "slug": slugs[0]}
    return {"state": "undecided", "value": val}


def plan_style_binding(raw, args):
    """核验内容单 01 风格行与 --style/--styles-root；返回 (slug 或 None, errs, notes)。
    旧用法（不给 --style）原样放行、不因风格行报错；给了 --style 才核验，冲突/候选/库外一律报错。"""
    errs, notes = [], []
    if not (args.style or "").strip():
        return None, errs, notes
    root = None
    if args.styles_root:
        root = Path(args.styles_root).resolve()
        if not root.is_dir():
            errs.append(f"风格库根不存在或不是目录：{root}")
            return None, errs, notes
    slug = resolve_style(args.style, root)
    if not slug:
        _names, bad = style_names(root)
        reasons = bad.get(args.style.strip()) or []
        msg = f"风格未入库或无法识别：「{args.style}」既不是内置六套，也不是 styles/ 下通过校验的增量风格"
        errs.append(msg + ("（原因：%s）" % "；".join(reasons) if reasons
                           else "（只接受库内 slug 或旧中文名精确写法，不做模糊匹配）"))
        return None, errs, notes
    cell = parse_style_cell(raw, root)
    st = cell["state"]
    if st == "conflict":
        errs.append("内容单 01 风格行写了多个风格（%s），未确认单一风格：先由用户拍板只留一个，不静默替换"
                    % "、".join(cell["slugs"]))
    elif st == "invalid":
        errs.append("内容单 01 风格行含库外或无法识别的风格「%s」：只接受内置六套或 styles/ 已审核入库的 slug"
                    % cell["detail"])
    if st == "candidates":
        errs.append("内容单 01 风格行仍是候选（%s），未拍板：候选不能静默绑定，先确认单一风格再绑定"
                    % "、".join(cell["slugs"]))
    elif st == "single" and cell["slug"] != slug:
        errs.append(f"风格冲突：内容单 01 已明确「{cell['slug']}」，--style 为「{slug}」，拒绝静默替换")
    if errs:
        return None, errs, notes
    notes.append(f"风格绑定 {slug}（{STYLE_DISPLAY.get(slug, slug)}，库校验通过）")
    return slug, errs, notes


def approved_drift_check(ctx, approved):
    """独立原文比对：重新从已确认内容单提取口播（不依赖 plan 存的哈希），
    与源 sentences 按序比对，拦截漏句、增句、改数字、错序、CTA。返回错误列表。"""
    p = Path(approved)
    if not p.is_file():
        return [f"已确认内容单不存在：{p}"]
    raw = p.read_text(encoding="utf-8")
    texts, _ = extract_narration(raw)
    if not texts:
        texts = extract_plain(raw)
    if not texts:
        return [f"已确认内容单未提取到任何口播句：{p}"]
    errs = []
    src_raw = [ctx["by_id"][i].get("text") or "" for i in ctx["order"]]
    ap_raw = texts
    src = [norm(t) for t in src_raw]
    ap = [norm(t) for t in ap_raw]
    if src != ap and len(src) == len(ap) and sorted(src) == sorted(ap):
        errs.append("错序：timeline 句子顺序与已确认内容单不一致")
        if src[-1] != ap[-1]:
            errs.append(f"CTA 不符：末句 timeline「{src_raw[-1][:24]}」 vs 内容单「{ap_raw[-1][:24]}」")
        return errs
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, src, ap, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        if tag == "delete":
            for k in range(i1, i2):
                errs.append(f"增句：timeline「{src_raw[k][:24]}」不在已确认内容单中")
        elif tag == "insert":
            for k in range(j1, j2):
                errs.append(f"漏句：已确认内容单「{ap_raw[k][:24]}」在 timeline 缺失")
        else:  # replace
            if sorted(src[i1:i2]) == sorted(ap[j1:j2]):
                errs.append(f"错序：timeline 顺序与已确认内容单不一致（{src_raw[i1][:16]}… ↔ {ap_raw[j1][:16]}…）")
                continue
            n = min(i2 - i1, j2 - j1)
            for k in range(n):
                a, b = src[i1 + k], ap[j1 + k]
                if a == b:
                    continue
                if re.sub(r"\d", "", a) == re.sub(r"\d", "", b):
                    errs.append(f"改数字：「{src_raw[i1 + k][:20]}」与已确认内容单数字不一致")
                else:
                    errs.append(f"文字改动：「{src_raw[i1 + k][:20]}」timeline vs 内容单「{ap_raw[j1 + k][:20]}」")
            for k in range(i1 + n, i2):
                errs.append(f"增句：timeline「{src_raw[k][:24]}」不在已确认内容单中")
            for k in range(j1 + n, j2):
                errs.append(f"漏句：已确认内容单「{ap_raw[k][:24]}」在 timeline 缺失")
    if src and ap and src[-1] != ap[-1]:
        errs.append(f"CTA 不符：末句 timeline「{src_raw[-1][:24]}」 vs 内容单「{ap_raw[-1][:24]}」")
    return errs


def validate(data):
    """校验源 JSON，返回 (errors, warnings, ctx)。ctx 为 None 表示无法继续。"""
    errs, warns = [], []

    def err(m):
        errs.append(m)

    def warn(m):
        warns.append(m)

    meta = data.get("meta") or {}
    for k in ("title", "fps", "narration", "style", "landscape", "portrait"):
        if k not in meta:
            err(f"meta 缺字段 {k}")
    if errs:
        return errs, warns, None
    fps = meta["fps"]
    if not isinstance(fps, (int, float)) or fps <= 0:
        err("meta.fps 必须>0")
    if meta["narration"] not in ("tts", "self"):
        err("meta.narration 必须是 tts 或 self")
    for side in ("landscape", "portrait"):
        wh = meta[side]
        if not (isinstance(wh, dict) and isinstance(wh.get("width"), (int, float))
                and isinstance(wh.get("height"), (int, float)) and wh["width"] > 0 and wh["height"] > 0):
            err(f"meta.{side} 需含正数 width/height")
    if errs:
        return errs, warns, None

    total = meta.get("total_seconds")
    if total is not None and (not isinstance(total, (int, float)) or total <= 0):
        err("meta.total_seconds 必须是正数")
        return errs, warns, None

    # ---- 逐句稿 ----
    sents = data.get("sentences") or []
    if not sents:
        err("sentences 不能为空")
        return errs, warns, None
    by_id, order = {}, []
    prev_en = None
    for s in sents:
        sid = s.get("id")
        if not sid:
            err(f"句子缺 id: {s}")
            continue
        if sid in by_id:
            err(f"句子 id 重复: {sid}")
        by_id[sid] = s
        order.append(sid)
        if not (s.get("text") or "").strip():
            err(f"{sid} text 为空")
        st, en = s.get("start"), s.get("end")
        if not (isinstance(st, (int, float)) and isinstance(en, (int, float))):
            err(f"{sid} start/end 必须是数字")
            prev_en = None
            continue
        if st < 0:
            err(f"{sid} start={st}<0（越界）")
        if en <= st:
            err(f"{sid} end<=start")
        if prev_en is not None and st < prev_en - 1e-9:
            err(f"{sid} start={st} 早于上一句 end={prev_en}：时间重叠或错序")
        if total is not None and en > total + 1e-9:
            err(f"{sid} end={en} 超出 total_seconds={total}（越界）")
        src = s.get("source")
        if src not in ("measured", "estimated"):
            err(f"{sid} source 必须是 measured 或 estimated")
        elif meta["narration"] == "tts" and src == "estimated":
            err(f"{sid} tts 模式要求实测回填时间，但 source=estimated")
        prev_en = en

    # ---- 章节 ----
    chapters = data.get("chapters") or []
    ch_rows = []
    for c in chapters:
        t, f = c.get("title"), c.get("first_sentence")
        if not t or not f:
            err(f"章节缺 title/first_sentence: {c}")
            continue
        if f not in by_id:
            err(f"章节「{t}」引用不存在的句 {f}（漏句引用）")
        else:
            ch_rows.append((t, f, order.index(f)))
    pos = [r[2] for r in ch_rows]
    if pos != sorted(pos):
        err("章节顺序与句子顺序不一致（错序）")
    if len(pos) != len(set(pos)):
        err("章节 first_sentence 重复")

    # ---- 镜头 ----
    shots = data.get("shots") or []
    if not shots:
        err("shots 不能为空")
        return errs, warns, None
    covered, shot_rows = [], []
    hay = "".join(s.get("text") or "" for s in sents) + "".join(
        (sh.get("description") or "") + (sh.get("action_result") or "") for sh in shots)
    for t in (data.get("terms") or []):
        canon = t.get("canonical")
        if not canon:
            err("terms 项缺 canonical")
        for a in (t.get("aliases") or []):
            if a and a in hay:
                err(f"术语漂移：别名「{a}」出现（canonical=「{canon}」）")
    for i, sh in enumerate(shots):
        sid = sh.get("id") or f"shot#{i + 1}"
        fn = sh.get("function") or ""
        if not fn:
            err(f"{sid} 缺功能标签")
        elif len(fn) > 12:
            err(f"{sid} 功能标签超 12 字：「{fn}」（{len(fn)}字）")
        if not (sh.get("description") or "").strip():
            err(f"{sid} 缺具体画面描述")
        if not (sh.get("action_result") or "").strip():
            err(f"{sid} 缺触发旁白动作结果")
        lay = sh.get("layout") or {}
        for side, zh in (("landscape", "横"), ("portrait", "竖")):
            v = lay.get(side)
            if not v or (isinstance(v, str) and not v.strip()):
                err(f"{sid} 缺{zh}布局（横竖布局缺件）")
        refs = sh.get("sentences") or []
        if not refs:
            err(f"{sid} 未引用任何句（漏句）")
        spoken = "".join(by_id[r].get("text") or "" for r in refs if r in by_id)
        for num in re.findall(r"\d+", (sh.get("description") or "") + " " + (sh.get("action_result") or "")):
            cands = {num}
            c = cn_num(int(num))
            if c:
                cands.add(c)
            # ASCII 数字要求独立出现（前后不接数字）：画面「50」不得命中句中的「500」
            ok = any((re.search(rf"(?<!\d){re.escape(c)}(?!\d)", spoken) is not None if c == num else c in spoken)
                     for c in cands if c)
            if not ok:
                err(f"{sid} 数字漂移：「{num}」未出现在其覆盖句文本中")
        for r in refs:
            if r not in by_id:
                err(f"{sid} 引用不存在的句 {r}（漏句）")
            else:
                covered.append(r)
        shot_rows.append((sid, sh, refs))

    if covered != order:
        missing = [x for x in order if x not in covered]
        dup = sorted({x for x in covered if covered.count(x) > 1})
        pos2 = [order.index(x) for x in covered]
        bits = []
        if missing:
            bits.append("漏镜句:" + ",".join(missing))
        if dup:
            bits.append("重复引用:" + ",".join(dup))
        if pos2 != sorted(pos2):
            bits.append("镜头引用句错序/交叉")
        if not bits:
            bits.append("覆盖序列不一致")
        err("镜头未按序完整覆盖全部句子（" + "；".join(bits) + "）")

    # ---- 帧推导（双版同源、精确连续帧）----
    max_end = max((s["end"] for s in sents if isinstance(s.get("end"), (int, float))), default=0)
    if total is None:
        total = max_end
        warn(f"meta.total_seconds 未填，按最长句尾推断 {total:.2f}s")
    total_frames = int(round(total * fps))
    starts = []
    for sid, sh, refs in shot_rows:
        first = by_id.get(refs[0]) if refs else None
        starts.append(int(round(first["start"] * fps)) if first and isinstance(first.get("start"), (int, float)) else None)
    frames = None
    if all(b is not None for b in starts):
        bs = [0] + starts[1:] + [total_frames]
        frames = [[bs[i], bs[i + 1]] for i in range(len(shot_rows))]
        for i in range(len(bs) - 1):
            if bs[i + 1] < bs[i]:
                err(f"{shot_rows[i + 1][0]} 帧边界倒挂：{bs[i]}->{bs[i + 1]}（越界）")
        for i, (sid, sh, refs) in enumerate(shot_rows):
            lay = sh.get("layout") or {}
            for side in ("landscape", "portrait"):
                v = lay.get(side)
                if isinstance(v, dict):
                    if "start" in v and (not isinstance(v["start"], (int, float)) or abs(v["start"] - bs[i] / fps) > 1e-6):
                        err(f"{sid} {side}.start={v['start']} 与同源推导 {bs[i] / fps:.3f} 不一致（横竖时间不一）")
                    if "end" in v and (not isinstance(v["end"], (int, float)) or abs(v["end"] - bs[i + 1] / fps) > 1e-6):
                        err(f"{sid} {side}.end={v['end']} 与同源推导 {bs[i + 1] / fps:.3f} 不一致（横竖时间不一）")
                    if "frame_start" in v and (not isinstance(v["frame_start"], int) or v["frame_start"] != bs[i]):
                        err(f"{sid} {side}.frame_start 与同源推导 {bs[i]} 不一致（横竖时间不一）")
                    if "frame_end" in v and (not isinstance(v["frame_end"], int) or v["frame_end"] != bs[i + 1]):
                        err(f"{sid} {side}.frame_end 与同源推导 {bs[i + 1]} 不一致（横竖时间不一）")

    ctx = {"meta": meta, "fps": fps, "total": total, "total_frames": total_frames,
           "by_id": by_id, "order": order, "chapters": ch_rows, "shots": shot_rows, "frames": frames}
    return errs, warns, ctx


def shot_keys(ctx):
    """每镜缓存键（增量重渲染）：覆盖句文本/时间、功能、描述、动作结果、横竖布局、帧区间、风格。"""
    meta = ctx["meta"]
    base = {"fps": ctx["fps"], "narration": meta.get("narration"), "style": meta.get("style"),
            "landscape": meta.get("landscape"), "portrait": meta.get("portrait")}
    keys = {}
    for (sid, sh, refs), fr in zip(ctx["shots"], ctx["frames"] or [None] * len(ctx["shots"])):
        sents = [{k: s.get(k) for k in ("id", "text", "start", "end", "source")} for s in (ctx["by_id"][r] for r in refs)]
        payload = {"base": base, "frames": fr, "sentences": sents, "function": sh.get("function"),
                   "description": sh.get("description"), "action_result": sh.get("action_result"),
                   "layout": sh.get("layout")}
        keys[sid] = hashlib.sha1(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    film = hashlib.sha1(json.dumps({"base": base, "shots": [keys[s[0]] for s in ctx["shots"]]},
                                   ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    return keys, film


def source_drift_check(ctx, script_text, srt_text):
    """有源核对：口播稿与 SRT 都逐项对齐到源 sentences。返回错误列表。"""
    errs = []
    sents = [ctx["by_id"][i] for i in ctx["order"]]
    mode, rows = parse_script(script_text)
    if mode == "table":
        e, _ = align_cues(rows, [(0.0, 0.0, t) for t in _synth_cue_texts(srt_text)])
        errs += e
    elif mode == "line":
        if len(rows) != len(sents):
            errs.append(f"口播稿句数不符：稿{len(rows)} 源{len(sents)}（漏句或多句）")
        for i, g in enumerate(rows[:len(sents)]):
            s = sents[i]
            if g[0] != s["id"]:
                errs.append(f"口播稿第{i + 1}行句ID漂移：稿{g[0]} 源{s['id']}（错序）")
            if norm(g[3]) != norm(s.get("text")):
                errs.append(f"口播稿 {s['id']} 文字漂移：稿「{g[3]}」源「{s.get('text')}」")
            if g[1] is not None and (abs(g[1] - s["start"]) > TOL or abs(g[2] - s["end"]) > TOL):
                errs.append(f"口播稿 {s['id']} 时间漂移：稿{fmt_srt(g[1])}-{fmt_srt(g[2])} 源{s['start']:.2f}-{s['end']:.2f}")
    else:
        errs.append("口播稿.md 无法解析：需为「句ID MM:SS.ss-MM:SS.ss 文本」行或 markdown 表格")

    cues = parse_srt(srt_text)
    if not cues:
        errs.append("字幕.srt 无法解析")
    else:
        errs += check_cue_times(cues)
        want = [s.get("text") or "" for s in sents]
        e, spans = align_cues(want, cues)
        errs += e
        for i, s in enumerate(sents):
            if i < len(spans):
                st = cues[spans[i][0] - 1][0]
                en = cues[spans[i][1] - 1][1]
                if abs(st - s["start"]) > TOL or abs(en - s["end"]) > TOL:
                    errs.append(f"SRT {s['id']} 时间漂移：srt{fmt_srt(st)}-{fmt_srt(en)} 源{s['start']:.2f}-{s['end']:.2f}")
    return errs


def _synth_cue_texts(srt_text):
    return [c[2] for c in parse_srt(srt_text)]


def _pair_check(d, exts, zh):
    """横/竖命名配对（防缺件）：按文件名含「横」「竖」各≥1 且横竖数量一致，
    两个列表各自按文件名排序后按序逐个配对；全部非空。
    兼容官方规范命名 成片-横版-B站-1920x1080.mp4 ↔ 成片-竖版-抖音-1080x1920.mp4、
    封面-横版-1920x1080.png ↔ 封面-竖版-1080x1920.png（其余字段不同也能配对）、4K 同理，
    也兼容旧式「示例片_横版.mp4 ↔ 示例片_竖版.mp4」这类命名。"""
    errs = []
    files = [p for p in d.iterdir() if p.is_file() and p.suffix.lower() in exts and ("横" in p.stem or "竖" in p.stem)]
    hs = sorted(p.name for p in files if "横" in p.stem)
    vs = sorted(p.name for p in files if "竖" in p.stem)
    if not hs or not vs:
        errs.append(f"正式交付缺件：{zh}需按文件名含「横」「竖」各≥1，当前横 {len(hs)} 个 / 竖 {len(vs)} 个")
        return errs
    if len(hs) != len(vs):
        errs.append(f"正式交付缺件：{zh}横竖数量不一（横 {len(hs)} 个 / 竖 {len(vs)} 个），无法逐个配对")
        return errs
    for n in hs + vs:
        if (d / n).stat().st_size == 0:
            errs.append(f"正式交付缺件：{zh}「{n}」是空文件")
    return errs


def strict_deliverables(d):
    """正式交付清单校验（--strict），返回错误列表。清单内文件必须非空。"""
    errs = []
    for label in ("口播稿.md", "字幕.srt", "README.md", "素材登记表.md", "bgm-清单.md"):
        p = d / label
        if not p.is_file():
            errs.append(f"正式交付缺件：{p}")
        elif p.stat().st_size == 0:
            errs.append(f"正式交付缺件：「{label}」是空文件（{p}）")
    dan = list(d.glob("*内容单.md"))
    if not dan:
        errs.append(f"正式交付缺件：*内容单.md（{d}）")
    elif any(p.stat().st_size == 0 for p in dan):
        errs.append(f"正式交付缺件：内容单有空文件（{d}）")
    meta_any = [n for n in ("metadata.md", "发布元数据.md") if (d / n).is_file()]
    if not meta_any:
        errs.append(f"正式交付缺件：metadata.md 或 发布元数据.md（{d}）")
    elif any((d / n).stat().st_size == 0 for n in meta_any):
        errs.append(f"正式交付缺件：元数据有空文件（{d}）")
    errs += _pair_check(d, {".mp4"}, "双视频")
    errs += _pair_check(d, IMG_EXTS, "双封面")
    return errs


def report(errs, warns, ok=None):
    for w in warns:
        print(f"警告: {w}")
    for e in errs:
        print(f"错误: {e}")
    if errs:
        print(f"FAIL：{len(errs)} 项错误")
        return 1
    if ok:
        print("OK " + ok)
    return 0


DELIVERABLES = ("structure.md", "storyboard.md", "口播稿.md", "字幕.srt", "发布章节.md")


def build_structure(ctx):
    """structure.md 源输出（generate 与 check --dir 共用，漂移比对基准）。"""
    meta, fps, total = ctx["meta"], ctx["fps"], ctx["total"]
    lw, lh = meta["landscape"]["width"], meta["landscape"]["height"]
    pw, ph = meta["portrait"]["width"], meta["portrait"]["height"]
    lines = [f"# structure — {meta['title']}", "",
             f"- fps {fps}｜时长 {total:.2f}s / {ctx['total_frames']} 帧｜旁白 {meta['narration']}｜风格 {meta['style']}",
             f"- 画幅：横 {lw}×{lh} ／ 竖 {pw}×{ph}（双版同源帧）"]
    if meta.get("form"):
        lines.append(f"- 片形：{meta['form']}")
    lines += ["", "## 章节", "", "| 章节 | 起句 | 时间 | 帧区间 |", "|---|---|---|---|"]
    for t, f, _ in ctx["chapters"]:
        s = ctx["by_id"][f]
        lines.append(f"| {t} | {f} | {fmt_mmss(s['start'])} | {int(round(s['start'] * fps))} |")
    lines += ["", "## 功能标签表", "", "| 镜号 | 功能标签 | 覆盖句 |", "|---|---|---|"]
    for sid, sh, refs in ctx["shots"]:
        lines.append(f"| {sid} | {one(sh['function'])} | {','.join(refs)} |")
    return "\n".join(lines) + "\n"


def build_storyboard(ctx):
    """storyboard.md 源输出。"""
    meta = ctx["meta"]
    lines = [f"# storyboard — {meta['title']}", "",
             "| 镜号 | 句ID | 帧区间 | 功能标签 | 画面描述 | 触发旁白动作结果 |",
             "|---|---|---|---|---|---|"]
    for (sid, sh, refs), fr in zip(ctx["shots"], ctx["frames"]):
        lines.append(f"| {sid} | {','.join(refs)} | {fr[0]}–{fr[1]} | {one(sh['function'])} | {one(sh['description'])} | {one(sh['action_result'])} |")
    lines += ["", "## 横竖布局", ""]
    for sid, sh, _ in ctx["shots"]:
        lay = sh.get("layout") or {}
        lines.append(f"- **{sid}** 横：{one(lay.get('landscape', '') if isinstance(lay.get('landscape'), str) else one(json.dumps(lay.get('landscape', ''), ensure_ascii=False)))}｜竖：{one(lay.get('portrait', '') if isinstance(lay.get('portrait'), str) else one(json.dumps(lay.get('portrait', ''), ensure_ascii=False)))}")
    return "\n".join(lines) + "\n"


def build_script(ctx):
    """口播稿.md 源输出。"""
    lines = [f"# 口播稿 — {ctx['meta']['title']}", ""]
    for i in ctx["order"]:
        s = ctx["by_id"][i]
        lines.append(f"{s['id']} {fmt_mmss(s['start'])}-{fmt_mmss(s['end'])} {s['text']}")
    return "\n".join(lines) + "\n"


def build_srt(ctx):
    """字幕.srt 源输出。"""
    cues = []
    for n, i in enumerate(ctx["order"], 1):
        s = ctx["by_id"][i]
        cues += [str(n), f"{fmt_srt(s['start'])} --> {fmt_srt(s['end'])}", s["text"], ""]
    return "\n".join(cues)


def build_chapters(ctx):
    """发布章节.md 源输出。"""
    lines = [f"# 发布章节 — {ctx['meta']['title']}", ""]
    if ctx["chapters"]:
        for t, f, _ in ctx["chapters"]:
            lines.append(f"{fmt_mmss(ctx['by_id'][f]['start'])} {t}")
    else:
        lines.append("（源 JSON 未定义章节）")
    return "\n".join(lines) + "\n"


def cmd_generate(args):
    data = load(args.timeline)
    errs, warns, ctx = validate(data)
    if errs:
        return report(errs, warns)
    d = Path(args.dir)
    d.mkdir(parents=True, exist_ok=True)
    for name, text in (("structure.md", build_structure(ctx)), ("storyboard.md", build_storyboard(ctx)),
                       ("口播稿.md", build_script(ctx)), ("字幕.srt", build_srt(ctx)),
                       ("发布章节.md", build_chapters(ctx))):
        (d / name).write_text(text, encoding="utf-8")
        print(f"写入 {d / name}")
    return report(errs, warns, ok=f"{len(ctx['order'])}句 {len(ctx['shots'])}镜 帧0–{ctx['total_frames']} 双版同源连续")


def canon_text(t):
    """行尾空白与末尾空行归一后的文本（漂移比对用）。"""
    return "\n".join(l.rstrip() for l in t.replace("\r", "").split("\n")).strip("\n")


def cmd_check(args):
    if args.strict and not args.dir:
        print("错误: check --strict 需要 --dir 指定交付目录")
        return 2
    data = load(args.timeline)
    errs, warns, ctx = validate(data)
    if args.approved and ctx:
        errs += approved_drift_check(ctx, args.approved)
    if args.dir:
        d = Path(args.dir)
        for name in DELIVERABLES:
            if not (d / name).is_file():
                errs.append(f"交付缺件：{d / name}")
        if ctx:
            script, srt = d / "口播稿.md", d / "字幕.srt"
            if script.is_file() and srt.is_file():
                errs += source_drift_check(ctx, script.read_text(encoding="utf-8"), srt.read_text(encoding="utf-8"))
            # 结构/分镜/章节：与源输出逐字比对（手改未同步 = 漂移）
            for name, build, tag in (("structure.md", build_structure, "结构漂移"),
                                     ("storyboard.md", build_storyboard, "分镜漂移"),
                                     ("发布章节.md", build_chapters, "章节漂移")):
                f = d / name
                if f.is_file() and canon_text(f.read_text(encoding="utf-8")) != canon_text(build(ctx)):
                    errs.append(f"{tag}：{d / name} 与源输出不一致（手改未同步）")
        if args.strict:
            errs += strict_deliverables(d)
    if errs:
        return report(errs, warns)
    return report(errs, warns, ok=f"{len(ctx['order'])}句 {len(ctx['shots'])}镜 帧0–{ctx['total_frames']} 双版同源连续")


def cmd_plan(args):
    out = Path(args.out)
    if out.exists():
        print(f"错误: 输出已存在，拒绝覆盖（换 --out 或先删除）：{out}")
        return 2
    p = Path(args.source)
    if not p.is_file():
        print(f"错误: 文件不存在：{p}")
        return 2
    raw = p.read_text(encoding="utf-8")
    title = extract_title(raw)
    texts, chapters = extract_narration(raw)
    mode = "content-list"
    if not texts:
        texts = extract_plain(raw)
        mode = "plain"
    errs, warns = [], []
    if not texts:
        errs.append("未能提取到任何口播句（既无口播区块也无逐句行）")
    if any(not norm(t) for t in texts):
        errs.append("存在空白句")
    # 风格只做「库校验 + 绑定」：旧无 --style 用法保持原输出，不给 meta 加 style
    try:
        style_slug, style_errs, style_notes = plan_style_binding(raw, args)
    except RuntimeError as e:
        style_slug, style_errs, style_notes = None, [str(e)], []
    errs += style_errs
    if errs:
        return report(errs, warns)
    sents = [{"id": f"s{i:02d}", "text": t} for i, t in enumerate(texts, 1)]
    chs = [{"title": t, "first_sentence": f"s{i + 1:02d}"} for t, i in chapters]
    if not title:
        warns.append("未找到标题（内容单既无「| 视频标题 |」表行也无一级标题），meta.title 留空")
    meta = {"title": title} if title else {}
    if style_slug:
        meta["style"] = style_slug
    proj = {"source": {"file": str(p), "mode": mode,
                       "sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest()},
            "meta": meta,
            "sentences": sents, "chapters": chs}
    # 原稿不变由 check --approved 与回归测试的哈希/逐句/章节断言独立保证；
    # 这里不再用同一份刚提取的字符串自比自算（那只是重算同一变量，不构成独立校验）。
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(proj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for n in style_notes:
        print(n)
    print(f"写入 {out}")
    ok = f"{len(sents)}句 {len(chs)}章节 来源={mode} sha256={proj['source']['sha256'][:16]}…"
    if style_slug:
        ok += f" 风格={style_slug}"
    return report([], warns, ok=ok)


def cmd_styles(args):
    root = Path(args.styles_root).resolve() if args.styles_root else None
    if root is not None and not root.is_dir():
        print(f"错误: 风格库根不存在或不是目录：{root}")
        return 2
    try:
        names, bad = style_names(root)
    except RuntimeError as e:
        print(f"错误: {e}")
        return 2
    defaults = getattr(style_lib(), "PRESETS", {})
    print(f"可加载风格（{len(names)}）：")
    for slug in names:
        kind = "内置" if slug in defaults else "增量"
        print(f"  [{kind}] {slug}  {STYLE_DISPLAY.get(slug, slug)}")
    if bad:
        print("未通过校验（不参与选择）：")
        for slug in sorted(bad):
            print(f"  {slug}：{'；'.join(bad[slug])}")
    return 0


def cmd_merge(args):
    proj = load(args.project)
    meas = load(args.measured)
    errs, warns = [], []
    sents = proj.get("sentences") or []
    mlist = (meas.get("sentences") if isinstance(meas, dict) else None) or []
    if not sents:
        errs.append("project.json 缺 sentences")
    if not mlist:
        errs.append("实测 JSON 缺 sentences 数组")
    if errs:
        return report(errs, warns)
    mby, by_id = {}, {}
    for m in mlist:
        mid = m.get("id")
        if not mid:
            errs.append(f"实测项缺 id: {m}")
            continue
        if mid in mby:
            errs.append(f"实测 id 重复: {mid}")
        mby[mid] = m
    for s in sents:
        sid = s.get("id")
        if not sid:
            errs.append(f"项目句缺 id: {s}")
            continue
        by_id[sid] = s
    miss = [i for i in by_id if i not in mby]
    extra = [i for i in mby if i not in by_id]
    if miss:
        errs.append("实测缺句ID: " + ",".join(miss))
    if extra:
        errs.append("实测多出ID: " + ",".join(extra))
    for sid, s in sorted(by_id.items()):
        m = mby.get(sid)
        if not m:
            continue
        mt = m.get("text")
        if mt is not None and norm(mt) != norm(s.get("text")):
            errs.append(f"{sid} 文字不符：实测「{mt}」 vs 项目「{s.get('text')}")
        st, en = m.get("start"), m.get("end")
        if not (isinstance(st, (int, float)) and isinstance(en, (int, float))):
            errs.append(f"{sid} 实测 start/end 必须是数字")
    if errs:
        return report(errs, warns)
    merged = json.loads(json.dumps(proj, ensure_ascii=False))
    for s in merged["sentences"]:
        m = mby[s["id"]]
        s["start"], s["end"], s["source"] = m["start"], m["end"], "measured"
    e2, w2, _ = validate(merged)
    if e2:
        return report(e2, warns + w2)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"写入 {out}")
    return report([], warns + w2, ok=f"{len(merged['sentences'])}句 实测时间已合并")


def cmd_verify_docs(args):
    data = load(args.timeline)
    errs, warns, ctx = validate(data)
    if errs:
        return report(errs, warns)
    script, srt = Path(args.script), Path(args.srt)
    for f in (script, srt):
        if not f.is_file():
            errs.append(f"文件不存在：{f}")
    if errs:
        return report(errs, warns)
    errs += source_drift_check(ctx, script.read_text(encoding="utf-8"), srt.read_text(encoding="utf-8"))
    return report(errs, warns, ok=f"口播稿与 SRT 与源一致（容差 {TOL}s）")


def check_dir(d):
    """核对单个成品目录，返回错误列表。只读。"""
    errs, warns = [], []
    tl = d / "timeline.json"
    script, srt = d / "口播稿.md", d / "字幕.srt"
    if tl.is_file():
        errs2, warns2, ctx = validate(load(tl))
        errs += errs2
        warns += warns2
        if ctx and script.is_file() and srt.is_file():
            errs += source_drift_check(ctx, script.read_text(encoding="utf-8"), srt.read_text(encoding="utf-8"))
        elif ctx and not (script.is_file() and srt.is_file()):
            errs.append(f"交付缺件：{d} 有 timeline.json 但缺 口播稿.md 或 字幕.srt")
        return errs, warns
    # 无源：口播稿×SRT 交叉核对
    if script.is_file() and srt.is_file():
        errs += cross_check(script.read_text(encoding="utf-8"), srt.read_text(encoding="utf-8"))
    else:
        missing = [p.name for p in (script, srt) if not p.is_file()]
        errs.append(f"交付缺件：{d} 缺 {', '.join(missing)}（无 timeline.json 时口播稿与字幕必须成对）")
    return errs, warns


def cmd_check_product(args):
    root = Path(args.root)
    if not root.is_dir():
        print(f"错误: 目录不存在：{root}")
        return 1
    keys = ("timeline.json", "口播稿.md", "字幕.srt")
    dirs = sorted({p.parent for p in root.rglob("*") if p.name in keys and p.is_file()})
    if not dirs:
        print(f"FAIL：在 {root} 未找到任何交付物（timeline.json / 口播稿.md / 字幕.srt）")
        return 1
    bad = 0
    for d in dirs:
        print(f"== {d}")
        errs, warns = check_dir(d)
        if args.strict:
            errs += strict_deliverables(d)
        bad += report(errs, warns, ok="核对通过")
    print(f"共 {len(dirs)} 个目录，{'全部通过' if bad == 0 else str(bad) + ' 个有错'}")
    return 1 if bad else 0


def cmd_cache_key(args):
    data = load(args.timeline)
    errs, warns, ctx = validate(data)
    if errs:
        return report(errs, warns)
    keys, film = shot_keys(ctx)
    print(json.dumps({"film": film, "shots": keys}, ensure_ascii=False, indent=2))
    return 0


def cmd_affected(args):
    e1, w1, c1 = validate(load(args.old))
    e2, w2, c2 = validate(load(args.new))
    if e1 or e2:
        return report(e1 + e2, w1 + w2)
    k1, _ = shot_keys(c1)
    k2, _ = shot_keys(c2)
    old_ids = [s[0] for s in c1["shots"]]
    new_ids = [s[0] for s in c2["shots"]]
    affected = [s for s in new_ids if s in k1 and k1[s] != k2.get(s)]
    added = [s for s in new_ids if s not in k1]
    removed = [s for s in old_ids if s not in k2]
    print(json.dumps({"affected": affected, "added": added, "removed": removed}, ensure_ascii=False, indent=2))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="单源时间轴生成与校验")
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate", help="生成五件交付物")
    g.add_argument("timeline"); g.add_argument("--dir", required=True)
    c = sub.add_parser("check", help="校验源（可含交付目录）")
    c.add_argument("timeline"); c.add_argument("--dir"); c.add_argument("--strict", action="store_true")
    c.add_argument("--approved")
    pl = sub.add_parser("plan", help="内容单/逐句稿 -> project.json（句ID+章节+源哈希）")
    pl.add_argument("source"); pl.add_argument("--out", required=True)
    pl.add_argument("--style", help="已选风格 slug 或旧中文名（库校验通过才写 meta.style）")
    pl.add_argument("--styles-root", help="风格库根目录（默认 <技能根>/styles）")
    st = sub.add_parser("styles", help="列出风格库可加载风格与拒绝原因")
    st.add_argument("--styles-root", help="风格库根目录（默认 <技能根>/styles）")
    mg = sub.add_parser("merge", help="按句ID合并实测时间 -> timeline.json")
    mg.add_argument("project"); mg.add_argument("measured"); mg.add_argument("--out", required=True)
    v = sub.add_parser("verify-docs", help="核对已有口播稿与 SRT（只读）")
    v.add_argument("timeline"); v.add_argument("script"); v.add_argument("srt")
    cp = sub.add_parser("check-product", help="只读扫描成品目录并核对")
    cp.add_argument("root"); cp.add_argument("--strict", action="store_true")
    k = sub.add_parser("cache-key", help="每镜缓存键")
    k.add_argument("timeline")
    a = sub.add_parser("affected", help="新旧对比：受影响镜头")
    a.add_argument("old"); a.add_argument("new")
    args = p.parse_args(argv)
    return {"generate": cmd_generate, "plan": cmd_plan, "merge": cmd_merge, "check": cmd_check,
            "verify-docs": cmd_verify_docs, "check-product": cmd_check_product,
            "cache-key": cmd_cache_key, "affected": cmd_affected,
            "styles": cmd_styles}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
