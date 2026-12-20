"""风格参数执行层：制作端按名读取风格包，严格校验而不静默补默认值。

只读 JSON / 文本，不执行风格目录内任何代码。
"""
import hashlib
import json
import os
import re

from .theme import PRESETS, load_style_tokens

SPEC_SCHEMA = "video-style/1"
REF_SCHEMA = "style-references/1"
EASINGS = ("linear", "easeOutCubic", "easeInOutCubic")
REF_SIDES = ("landscape", "portrait")
REF_ROLES = ("opening", "key", "end", "motion")

_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,48}$")
_TOKEN_KEYS = ("page", "surface", "field", "text", "muted", "accent", "border")
_FORBID_WORDS = ("禁止", "不得", "不能", "不可", "禁用", "不允许", "避免", "不做")
_RULE_WORDS = ("必须", "应当", "需要", "只能", "仅", "保持", "上限", "下限",
               "不超过", "不得", "禁止", "≤", "≥", "别")

RANGES = {
    ("layout", "cardRadius"): (0, 400),
    ("layout", "cardPadding"): (0, 400),
    ("layout", "cardGap"): (0, 400),
    ("typography", "titleSize"): (8, 400),
    ("typography", "bodySize"): (8, 400),
    ("animation", "enterDuration"): (0, 5),
    ("animation", "exitDuration"): (0, 5),
    ("animation", "staggerDelay"): (0, 2),
    ("camera", "zoomScale"): (1, 1.3),
    ("camera", "zoomDuration"): (0.05, 5),
    ("rhythm", "minShotDuration"): (0.1, 120),
    ("rhythm", "maxShotDuration"): (0.2, 300),
    ("rhythm", "informationInterval"): (0.5, 60),
}


def _sha256_bytes(raw):
    return hashlib.sha256(raw).hexdigest()


def sha256_file(path):
    with open(path, "rb") as f:
        return _sha256_bytes(f.read())


def ease(name, t):
    """缓动：t∈[0,1] -> 进度，只允许 linear / easeOutCubic / easeInOutCubic。"""
    if name not in EASINGS:
        raise ValueError("未知缓动 %r，只允许 %s" % (name, "/".join(EASINGS)))
    t = 0.0 if t < 0 else (1.0 if t > 1 else float(t))
    if name == "linear":
        return t
    if name == "easeOutCubic":
        return 1.0 - (1.0 - t) ** 3
    if t < 0.5:
        return 4.0 * t ** 3
    return 1.0 - ((-2.0 * t + 2.0) ** 3) / 2.0


def _read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _read_json(path):
    """返回 (data, error)；顶层 null 视为坏数据（与 theme.py 一致）。"""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        return None, "不可读或非 JSON：%s" % e
    if data is None:
        return None, "顶层为 null（坏数据）"
    return data, None


def _num(obj, key):
    if isinstance(obj, bool):
        return None
    v = obj.get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v)


def validate_style_spec(spec, dirname):
    """校验 style.json，返回 (issues, warnings, params)；params 仅在无 error 时非 None。"""
    issues, warns = [], []
    if not isinstance(spec, dict):
        return (["style.json 不是 JSON 对象"], warns, None)
    if spec.get("schema") != SPEC_SCHEMA:
        issues.append("style.schema 必须是 %s（实际 %r）" % (SPEC_SCHEMA, spec.get("schema")))
    slug = spec.get("slug")
    if not isinstance(slug, str) or not slug.strip():
        issues.append("style.slug 缺失或为空")
    elif dirname is not None and slug != dirname:
        issues.append("style.slug=%r 与目录名 %r 不一致" % (slug, dirname))
    version = spec.get("version")
    if not isinstance(version, str) or not version.strip():
        issues.append("style.version 缺失或为空")

    params = {}
    sections = (("layout", ("cardRadius", "cardPadding", "cardGap")),
                ("typography", ("titleSize", "bodySize")),
                ("animation", ("enterDuration", "exitDuration", "staggerDelay")),
                ("camera", ("zoomScale", "zoomDuration")),
                ("rhythm", ("minShotDuration", "maxShotDuration", "informationInterval")))
    for section, keys in sections:
        raw = spec.get(section)
        if not isinstance(raw, dict):
            issues.append("style.%s 缺失或不是对象" % section)
            continue
        vals = {}
        for k in keys:
            v = _num(raw, k)
            if v is None:
                issues.append("style.%s.%s 必须是数字（不取布尔/null/字符串）" % (section, k))
                continue
            lo, hi = RANGES[(section, k)]
            if v < lo or v > hi:
                issues.append("style.%s.%s=%s 越界（允许 %s..%s）" % (section, k, v, lo, hi))
                continue
            vals[k] = v
        params[section] = vals
    easing = None
    if isinstance(spec.get("animation"), dict):
        easing = spec["animation"].get("easing")
        if easing not in EASINGS:
            issues.append("style.animation.easing=%r 非法（允许 %s）" % (easing, "/".join(EASINGS)))
        else:
            params["animation"]["easing"] = easing
    rhythm = params.get("rhythm") or {}
    if ("minShotDuration" in rhythm and "maxShotDuration" in rhythm
            and rhythm["minShotDuration"] > rhythm["maxShotDuration"]):
        issues.append("style.rhythm.minShotDuration=%s 大于 maxShotDuration=%s"
                      % (rhythm["minShotDuration"], rhythm["maxShotDuration"]))
    bindings = spec.get("bindings", {})
    params["bindings"] = {}
    if bindings is None:
        issues.append("style.bindings 不能为 null（可省略或空对象）")
    elif not isinstance(bindings, dict):
        issues.append("style.bindings 必须是对象（功能词 -> 组件名）")
    else:
        for k, v in bindings.items():
            if not isinstance(k, str) or not k.strip():
                issues.append("style.bindings 键必须是非空字符串（%r）" % (k,))
            elif not isinstance(v, str) or not v.strip():
                issues.append("style.bindings[%r] 值必须是非空字符串组件名（%r）" % (k, v))
            else:
                params["bindings"][k.strip()] = v.strip()
    known = ("schema", "slug", "version", "layout", "typography", "animation",
             "camera", "rhythm", "bindings")
    extra = sorted(set(spec) - set(known))
    if extra:
        warns.append("style.json 含未识别顶层键（保留但不驱动画面）：%s" % "/".join(extra))
    return issues, warns, (None if issues else params)


def _rule_items(text):
    """从规范正文抽出可核对的关键规则与禁用条目（带所属章节）。

    兼容两类文本：
    1. 旧规范：按关键词/禁用词扫描列表项；
    2. vsa 生成的「执行规范」：每个 ### 章节下的「规则/适用条件/禁项/
       横版布局/竖版布局」合并成一条可复核记录，并保留组件动效表的
       触发/时长/缓动/入场/出场列。结构化记录不截断为 12 条，旧格式
       仍按原上限；不执行正文中的任何内容。
    """
    rules, forbidden, seen_r, seen_f = [], [], set(), set()
    heading = ""
    section = None
    structured = False
    table_cols = []
    table_title = ""
    table_body = False
    field_re = re.compile(r"^(规则|适用条件|禁项|横版布局|竖版布局)[：:]\s*(.*)$")

    def add_rule(item):
        if item and item not in seen_r:
            seen_r.add(item)
            rules.append(item)

    def add_forbidden(item):
        if item and item not in seen_f:
            seen_f.add(item)
            forbidden.append(item)

    def flush_section():
        nonlocal section, structured
        sct = section
        section = None
        if not sct or not sct.get("规则"):
            return
        name = sct.get("title") or heading
        fields = [(k, sct.get(k, "")) for k in
                  ("规则", "适用条件", "禁项", "横版布局", "竖版布局")]
        add_rule(name + "：" + "；".join("%s：%s" % (k, v) for k, v in fields if v))
        if sct.get("禁项"):
            add_forbidden(name + "：" + sct["禁项"])
        structured = True

    for raw in text.splitlines():
        s = raw.strip()
        if not s:
            continue
        if s.startswith("#"):
            flush_section()
            heading = s.lstrip("# ").strip()
            table_cols, table_title, table_body = [], "", False
            continue
        if s.startswith("|"):
            cells = [c.strip() for c in s.strip().strip("|").split("|")]
            is_sep = bool(cells) and all(c and set(c) <= set("-: ") for c in cells)
            if not table_cols:
                table_cols, table_title, table_body = cells, heading, False
                continue
            if is_sep:
                table_body = True
                continue
            if table_body and table_cols and any(cells):
                is_motion = ("组件卡" in table_cols and
                             any(k in table_cols for k in ("触发", "入场", "出场")))
                if is_motion:
                    row = ["%s：%s" % (table_cols[i], cells[i])
                           for i in range(min(len(table_cols), len(cells))) if cells[i]]
                    add_rule((heading or table_title or "动效") + "：" + "｜".join(row))
            continue
        table_cols, table_title, table_body = [], "", False
        if not (s.startswith(("-", "*")) or re.match(r"^\d+[.、]", s)):
            continue
        body = s.lstrip("-* ").strip()
        m = field_re.match(body)
        if m:
            key, val = m.group(1), m.group(2).strip()
            if key == "规则" and section and section.get("规则"):
                flush_section()
            if section is None:
                section = {"title": heading}
            section[key] = val
            continue
        if not body or len(body) > 240:
            continue
        item = (heading + "：" + body) if heading else body
        if any(w in body for w in _FORBID_WORDS):
            add_forbidden(item)
        elif any(w in body for w in _RULE_WORDS):
            add_rule(item)
    flush_section()
    cap = 40 if structured else 12
    return rules[:cap], forbidden[:cap]


def parse_norm(text, path):
    """规范摘要：标题结构、条目数、不支持项、关键规则、禁用条目、sha256。"""
    lines = text.splitlines()
    headings = [ln.strip() for ln in lines if ln.lstrip().startswith("#")]
    bullets = [ln.strip() for ln in lines if ln.strip().startswith(("-", "*"))]
    unsupported = [b for b in bullets
                   if any(w in b for w in ("不支持", "未接入", "不驱动", "无法执行"))]
    rules, forbidden = _rule_items(text)
    return {"path": path, "sha256": _sha256_bytes(text.encode("utf-8")),
            "chars": len(text), "headings": headings, "bullets": len(bullets),
            "unsupported": unsupported, "rules": rules, "forbidden": forbidden}


def read_references(dirpath):
    """examples/manifest.json 读入 + 校验；items 补 exists/size/sha256。"""
    issues = []
    rel_manifest = os.path.join("examples", "manifest.json")
    mpath = os.path.join(dirpath, rel_manifest)
    if not os.path.isfile(mpath):
        return ({"path": rel_manifest, "exists": False, "items": [], "schema": None},
                ["缺少参考清单 examples/manifest.json"])
    data, why = _read_json(mpath)
    if why:
        return ({"path": rel_manifest, "exists": True, "items": [], "schema": None},
                ["examples/manifest.json " + why])
    good_schema = isinstance(data, dict) and data.get("schema") == REF_SCHEMA
    if not good_schema:
        issues.append("examples/manifest.json schema 必须是 %s" % REF_SCHEMA)
    items = data.get("items") if isinstance(data, dict) else None
    out = []
    if not isinstance(items, list) or not items:
        issues.append("examples/manifest.json items 必须是非空数组")
        return ({"path": rel_manifest, "exists": True, "items": [],
                 "schema": data.get("schema") if isinstance(data, dict) else None}, issues)
    exdir = os.path.join(dirpath, "examples")
    for i, it in enumerate(items):
        tag = "items[%d]" % i
        if not isinstance(it, dict):
            issues.append(tag + " 不是对象")
            continue
        side, role, name = it.get("side"), it.get("role"), it.get("file")
        if side not in REF_SIDES:
            issues.append(tag + ".side=%r 非法（允许 %s）" % (side, "/".join(REF_SIDES)))
        if role not in REF_ROLES:
            issues.append(tag + ".role=%r 非法（允许 %s）" % (role, "/".join(REF_ROLES)))
        if not isinstance(name, str) or not name.strip():
            issues.append(tag + ".file 缺失或为空")
            continue
        if os.path.isabs(name) or name.startswith("..") or ".." in name.split("/"):
            issues.append(tag + ".file 必须是 examples 内的相对文件名：%r" % name)
            continue
        fpath = os.path.join(exdir, name)
        if os.path.islink(fpath):
            issues.append(tag + ".file 是软链，拒绝：%r" % name)
            continue
        if not os.path.isfile(fpath):
            issues.append(tag + ".file 不存在：%r" % name)
            continue
        out.append({"side": side, "role": role, "file": name,
                    "path": os.path.join("examples", name),
                    "size": os.path.getsize(fpath), "sha256": sha256_file(fpath)})
    return ({"path": rel_manifest, "exists": True,
             "schema": data.get("schema") if isinstance(data, dict) else None,
             "items": out}, issues)


def reference_signal(dirpath):
    """是否已有任何参考信号：manifest 文件，或 examples 内已有非隐藏文件。

    首轮 vsa preview 只有 7 件、没有 examples；只有「完全没有参考信号」的未登记候选
    才能免掉 8 项清单。manifest 损坏/部分缺件/目录里已有文件都算信号，仍严格校验。
    """
    mpath = os.path.join(dirpath, "examples", "manifest.json")
    if os.path.lexists(mpath):
        return True
    exdir = os.path.join(dirpath, "examples")
    if not os.path.isdir(exdir) or os.path.islink(exdir):
        return False
    for name in os.listdir(exdir):
        if not name.startswith("."):
            return True
    return False


def _read_theme_json(dirpath):
    data, why = _read_json(os.path.join(dirpath, "theme.json"))
    if why or not isinstance(data, dict):
        return None, "theme.json " + (why or "不是对象")
    if set(data) != set(_TOKEN_KEYS):
        return None, "theme.json 必须恰为七色扁平键"
    bad = [k for k, v in data.items() if not (isinstance(v, str) and _HEX.match(v))]
    if bad:
        return None, "theme.json 色值非法：" + "/".join(bad)
    return {k: data[k] for k in _TOKEN_KEYS}, None


def _read_receipt(dirpath):
    data, why = _read_json(os.path.join(dirpath, "_registration.json"))
    if why or not isinstance(data, dict):
        return {"exists": data is not None, "error": why or "不是对象"}
    score = data.get("score")
    return {"exists": True, "approved": data.get("approved") is True,
            "rehearsal": bool(data.get("rehearsal")), "slug": data.get("slug"),
            "style_name": data.get("style_name"), "version": data.get("version"),
            "schema": data.get("schema"), "impl_schema": data.get("impl_schema"),
            "extras": data.get("extras") if isinstance(data.get("extras"), list) else [],
            "reviewed_by": data.get("reviewed_by"), "date": data.get("date"),
            "score": None if isinstance(score, bool) else score}


def default_gap_list(has_spec, has_norm, has_refs, registered):
    """缺项清单：明确「本风格缺什么」，绝不拿默认值冒充完整新风格。"""
    gaps = []
    if not has_spec:
        gaps.append("无 style.json：layout/typography/animation/camera/rhythm 参数不生效，按组件内置常量渲染（旧包兼容模式）")
    if not has_norm:
        gaps.append("无 技术实现规范.md：无法核对制作端约束来源")
    if not has_refs:
        gaps.append("无 examples/manifest.json：无横竖参考帧可对照")
    if not registered:
        gaps.append("无有效审核收据：不得用于正式制作（仅显式试片模式）")
    return gaps


PROD_FILES = ("theme.json", "规范简版.md", "规范完整.md", "组件动效清单.md",
              "_registration.json", "技术实现规范.md", "style.json")
PROD_SIDES = ("landscape", "portrait")
PROD_ROLES = ("opening", "key", "end", "motion")


def production_problems(dirpath, receipt, spec, spec_issues, params, norm, refs,
                        ref_issues, require_receipt=True, require_references=True):
    """新版完整包的完整性闸门：参数/规范/参考清单按需校验，收据按需校验。

    正式登记包（require_receipt=True）要求 vsa-receipt-v0.4 原收据、impl_schema 与
    extras；未登记候选（显式演练）只校验参数与素材，首轮无参考信号时免 8 项清单。
    """
    probs = []
    for name in PROD_FILES:
        if not require_receipt and name == "_registration.json":
            continue
        p = os.path.join(dirpath, name)
        if not os.path.isfile(p) or os.path.islink(p) or os.path.getsize(p) == 0:
            probs.append("缺少或为空: " + name)
    if require_receipt:
        if receipt.get("schema") != "vsa-receipt-v0.4":
            probs.append("收据 schema 非 vsa-receipt-v0.4: %r" % receipt.get("schema"))
        if receipt.get("impl_schema") != "video-style/1":
            probs.append("收据 impl_schema 非 video-style/1: %r" % receipt.get("impl_schema"))
        extras = receipt.get("extras") or []
        for name in ("style.json", "技术实现规范.md"):
            if name not in extras:
                probs.append("收据 extras 未声明 " + name)
    if spec is None:
        probs.append("style.json 不可读/缺失")
    else:
        if spec.get("schema") != "video-style/1":
            probs.append("style.json schema 非 video-style/1")
        # 演练候选可无收据：没有收据就没有可对账的 slug/version，缺件仍由上面拦下
        if require_receipt or receipt.get("exists"):
            if spec.get("slug") != receipt.get("slug"):
                probs.append("style.json slug %r 与收据 %r 不一致"
                             % (spec.get("slug"), receipt.get("slug")))
            if str(spec.get("version")) != str(receipt.get("version")):
                probs.append("style.json version %r 与收据 %r 不一致"
                             % (spec.get("version"), receipt.get("version")))
    if not params:
        probs.append("style.json 参数校验未通过: " + "；".join(spec_issues or ["未知原因"]))
    if spec_issues:
        probs.append("style.json 校验问题: " + "；".join(spec_issues))
    if not norm.get("exists"):
        probs.append("技术实现规范.md 不可解析")
    if require_references:
        if ref_issues:
            probs.append("参考清单问题: " + "；".join(ref_issues))
        items = refs.get("items") or []
        have = {(i.get("side"), i.get("role")) for i in items}
        for side in PROD_SIDES:
            for role in PROD_ROLES:
                if (side, role) not in have:
                    probs.append("参考清单缺 %s/%s（两版各 opening/key/end/motion 共 8 项）"
                                 % (side, role))
    return probs


class StyleSpec(object):
    """一次风格加载结果：参数 + 规范 + 参考 + 收据 + 缺口，可整体序列化进 plan。"""

    def __init__(self, slug, source, dirpath, tokens, params, spec_issues, spec_warns,
                 norm, refs, ref_issues, receipt, mode, gaps):
        self.slug = slug
        self.source = source
        self.dirpath = dirpath
        self.tokens = tokens
        self.params = params
        self.spec_issues = spec_issues
        self.spec_warns = spec_warns
        self.norm = norm
        self.references = refs
        self.ref_issues = ref_issues
        self.receipt = receipt
        self.mode = mode
        self.gaps = gaps

    @property
    def complete(self):
        return bool(self.params and self.norm.get("exists") and self.references.get("items")
                    and not self.ref_issues and not self.spec_issues)

    @property
    def production_allowed(self):
        return self.mode in ("production", "legacy")

    def summary(self):
        return {"slug": self.slug, "source": self.source,
                "dir": self.dirpath, "mode": self.mode,
                "complete": self.complete,
                "production_allowed": self.production_allowed,
                "theme_tokens": self.tokens, "params": self.params,
                "params_complete": bool(self.params), "gaps": self.gaps,
                "spec_issues": self.spec_issues, "spec_warnings": self.spec_warns,
                "norm": self.norm, "references": self.references,
                "ref_issues": self.ref_issues, "registration": self.receipt}


def load_style(slug, styles_root=None, rehearsal=False):
    """按名加载风格：目录风格优先于内置六套；未知风格抛 ValueError。

    mode：production = 收据通过且 style.json 参数齐备；
          legacy     = 收据通过但无 style.json（旧五件包兼容，参数不生效并列出缺口）；
          rehearsal  = 收据缺失/演练/坏数据，仅在显式 rehearsal=True 时加载。
    任一「新版信号」（v0.4 收据 / style.json / 技术规范 / 参考清单）都触发严格包校验；
    旧五件包仍由 theme.py 的原校验口径加载。
    """
    from .theme import _styles_root
    if not isinstance(slug, str) or not _SLUG_RE.match(slug):
        raise ValueError("风格 slug %r 非法（只允许 ^[a-z0-9][a-z0-9-]{1,48}$）" % (slug,))
    root = os.path.realpath(styles_root or _styles_root())
    dirpath = os.path.join(root, slug)
    if os.path.lexists(dirpath) and os.path.islink(dirpath):
        raise ValueError("风格 %r 目录是软链，拒绝加载" % slug)
    dir_exists = os.path.isdir(dirpath)
    spec_issues, spec_warns = [], []
    params = None
    norm = {"exists": False}
    refs = {"exists": False, "items": []}
    ref_issues = []

    if dir_exists:
        specpath = os.path.join(dirpath, "style.json")
        normpath = os.path.join(dirpath, "技术实现规范.md")
        refpath = os.path.join(dirpath, "examples", "manifest.json")
        linked = [name for name, path in (
            ("theme.json", os.path.join(dirpath, "theme.json")),
            ("style.json", specpath),
            ("技术实现规范.md", normpath),
            ("examples/manifest.json", refpath),
            ("_registration.json", os.path.join(dirpath, "_registration.json")),
        ) if os.path.islink(path)]
        if linked:
            raise ValueError("风格 %r 含软链文件，拒绝加载：%s" % (slug, "/".join(linked)))
        receipt = _read_receipt(dirpath)
        registered = bool(
            receipt.get("exists") and receipt.get("approved")
            and not receipt.get("rehearsal") and receipt.get("slug") == slug
            and isinstance(receipt.get("style_name"), str) and receipt["style_name"].strip()
            and isinstance(receipt.get("version"), str) and receipt["version"].strip()
            and (isinstance(receipt.get("score"), (int, float))
                 and 90 <= receipt["score"] <= 100))
        new_signal = bool(
            receipt.get("schema") == "vsa-receipt-v0.4"
            or os.path.lexists(specpath) or os.path.lexists(normpath)
            or os.path.lexists(refpath))
        tokens = None
        if registered and not new_signal:
            try:
                tokens = load_style_tokens(slug, root)
            except ValueError as e:
                spec_issues.append("旧五件包未通过 theme.py 原校验：%s" % e)
        else:
            tokens, twhy = _read_theme_json(dirpath)
            if tokens is None:
                spec_issues.append(twhy or "theme.json 不可用")
        spec = None
        if os.path.isfile(specpath):
            spec, why = _read_json(specpath)
            if why:
                spec_issues.append("style.json " + why)
            else:
                iss, war, prm = validate_style_spec(spec, slug)
                spec_issues.extend(iss)
                spec_warns.extend(war)
                params = prm
        if os.path.isfile(normpath):
            try:
                norm = dict(parse_norm(_read_text(normpath), "技术实现规范.md"), exists=True)
            except (OSError, UnicodeDecodeError) as e:
                spec_issues.append("技术实现规范.md 不可读：%s" % e)
        refs, ref_issues = read_references(dirpath)
        # 已登记包与「已有参考信号」的候选都要 8 项齐全；首轮 preview 无任何参考文件时
        # 才允许缺省（仍须 --rehearsal 加载、--pilot 渲染，final 会被 QA 拦下）。
        require_references = bool(registered or reference_signal(dirpath))
        if tokens is None:
            raise ValueError("风格 %r 的 theme tokens 不可用：%s"
                             % (slug, "；".join(spec_issues)))
        if new_signal:
            probs = production_problems(dirpath, receipt, spec, spec_issues, params,
                                        norm, refs, ref_issues,
                                        require_receipt=registered,
                                        require_references=require_references)
            if probs:
                raise ValueError("风格 %r 的新版包不完整（不得降级 legacy/默认参数）：%s"
                                 % (slug, "；".join(probs[:8])))
        if not registered and not rehearsal:
            raise ValueError(
                "风格 %r 无有效审核收据（不得用于正式制作；未登记候选只能用 --rehearsal 显式试片）"
                % slug)
        if not registered:
            mode = "rehearsal"
        elif params:
            mode = "production"
        else:
            mode = "legacy"
        gaps = default_gap_list(bool(params), norm.get("exists"), bool(refs.get("items")), registered)
        gaps += ["style.json 校验问题：" + s for s in spec_issues]
        if require_references:
            gaps += ["参考清单问题：" + s for s in ref_issues]
        return StyleSpec(slug, "style-dir", dirpath, tokens, params, spec_issues,
                         spec_warns, norm, refs, ref_issues, receipt, mode, gaps)

    if slug in PRESETS:
        tokens = dict(PRESETS[slug])
        md = os.path.join(_styles_root(), slug + ".md")
        norm = {"exists": False}
        if os.path.isfile(md) and not os.path.islink(md):
            try:
                norm = dict(parse_norm(_read_text(md), "styles/" + slug + ".md"), exists=True)
            except (OSError, UnicodeDecodeError):
                pass
        gaps = default_gap_list(False, norm.get("exists"), False, True)
        gaps.append("内置六套只有色板与扁平规范：无 style.json/技术实现规范/参考清单，参数不生效")
        return StyleSpec(slug, "builtin", None, tokens, None, [], [], norm,
                         {"exists": False, "items": []}, [],
                         {"exists": False, "builtin": True}, "legacy", gaps)
    raise ValueError("未知风格 %r：既不是内置六套 %s，也不是 %s 下的风格目录"
                     % (slug, sorted(PRESETS), root))
