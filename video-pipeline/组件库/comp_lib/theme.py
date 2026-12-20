"""主题 tokens：外部数据接入点之一。

全部内置预设色板逐字取自 ../../styles/ 定义文件，禁止库外自创色。
自定义主题直接传 tokens dict（键：page/surface/field/text/muted/accent/border）。

增量风格（v3.3）：styles/<slug>/ 五件套（theme.json / 规范简版.md / 规范完整.md /
组件动效清单.md / _registration.json）经审核收据校验通过后，可按名加载：
  - 校验：五件套齐全且三份规范 .md 非空、theme.json 恰为七色扁平键且值均为
    #RRGGBB（顶层 null 视为坏数据）、收据 approved 严格 True、rehearsal 演练
    标记不得为真、slug 与目录名一致且符合白名单、style_name/version 非空、
    score 为 90-100 数字；目录或文件软链、坏数据、与内置六套同名一律拒绝。
  - 无效目录只跳过（scan_styles 给出原因），不影响内置六套与其它增量风格。
  - 只做 json 读取与文件存在性检查，不执行任何外部代码。
  - 内置六套优先：同名目录永远不会覆盖 PRESETS。
"""
import json
import os
import re
from dataclasses import dataclass

PRESETS = {
    "a-black-boldcut": {
        "page": "#000000", "surface": "#111111", "field": "#1a1a1a",
        "text": "#ffffff", "muted": "#888888", "accent": "#FF3B30", "border": "#333333",
    },
    "b-cream-cards": {
        "page": "#FDF6EC", "surface": "#FFFFFF", "field": "#FFF3E0",
        "text": "#3E3A39", "muted": "#A89F94", "accent": "#FF8A65", "border": "#F0E4D5",
    },
    "grid-black-ai": {
        "page": "#0d0d12", "surface": "#16161d", "field": "#1e1e26",
        "text": "#e8e8ec", "muted": "#7a7a85", "accent": "#4ADE80", "border": "#2e2e38",
    },
    "yeli-ink-dark": {
        "page": "#1b1c21", "surface": "#18171c", "field": "#22222a",
        "text": "#ffffff", "muted": "#9a9aa5", "accent": "#743CD3", "border": "#3a3a45",
    },
    "yeli-ink-paper": {
        "page": "#F1EAD9", "surface": "#FFFFFF", "field": "#E4DED2",
        "text": "#1F1F1F", "muted": "#8A8070", "accent": "#C0942C", "border": "#E3D9C2",
    },
    "evidence-card-flow": {
        "page": "#1B1C21", "surface": "#FFFFFF", "field": "#FFFCFF",
        "text": "#141414", "muted": "#96969E", "accent": "#7844E2", "border": "#333333",
    },
}

_TOKEN_KEYS = ("page", "surface", "field", "text", "muted", "accent", "border")
_STYLE_FILES = ("theme.json", "规范简版.md", "规范完整.md", "组件动效清单.md", "_registration.json")
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,48}$")
_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _styles_root():
    """默认增量风格根：组件库上级目录下的 styles/。"""
    lib_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(lib_root, "styles")


# json 读取失败哨兵：合法 JSON 顶层 null 经 json.load 也返回 None，不能与出错值混用
_LOAD_ERR = object()


def _load_json(path, label, reasons):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        reasons.append(f"{label} 坏数据或不可读：{e}")
        return _LOAD_ERR


_SPEC_SCHEMA = "video-style/1"
_REF_SCHEMA = "style-references/1"
_REF_SIDES = ("landscape", "portrait")
_REF_ROLES = ("opening", "key", "end", "motion")


def _new_package_reasons(path, slug, receipt):
    """任一新版信号触发严格校验：v0.4 收据 / style.json / 技术规范 / 参考清单。

    旧五件包（无这些信号）保持原口径；不完整新版只报原因，绝不降级。
    """
    reasons = []
    style_path = os.path.join(path, "style.json")
    norm_path = os.path.join(path, "技术实现规范.md")
    ref_path = os.path.join(path, "examples", "manifest.json")
    new_signal = (receipt.get("schema") == "vsa-receipt-v0.4"
                  or any(os.path.lexists(p) for p in (style_path, norm_path, ref_path)))
    if not new_signal:
        return reasons
    for fname, fpath in (("style.json", style_path),
                         ("技术实现规范.md", norm_path),
                         ("examples/manifest.json", ref_path)):
        if os.path.islink(fpath):
            reasons.append(f"软链文件拒绝加载 {fname}")
        elif not os.path.isfile(fpath) or os.path.getsize(fpath) == 0:
            reasons.append(f"新版缺少或为空 {fname}")
    spec = _load_json(style_path, "style.json", reasons) if os.path.isfile(style_path) else _LOAD_ERR
    if spec is not _LOAD_ERR:
        if not isinstance(spec, dict):
            reasons.append("style.json 不是 JSON 对象")
        else:
            if spec.get("schema") != _SPEC_SCHEMA:
                reasons.append(f"style.json schema 非 {_SPEC_SCHEMA}")
            if spec.get("slug") != slug:
                reasons.append("style.json slug 与目录名不一致")
            if not isinstance(spec.get("version"), str) or not spec["version"].strip():
                reasons.append("style.json version 缺失或为空")
            if str(spec.get("version")) != str(receipt.get("version")):
                reasons.append("style.json version 与收据不一致")
    if receipt.get("schema") != "vsa-receipt-v0.4":
        reasons.append("新版收据 schema 非 vsa-receipt-v0.4")
    if receipt.get("impl_schema") != _SPEC_SCHEMA:
        reasons.append("新版收据 impl_schema 非 video-style/1")
    extras = receipt.get("extras") or []
    for fname in ("style.json", "技术实现规范.md"):
        if fname not in extras:
            reasons.append(f"新版收据 extras 未声明 {fname}")
    if os.path.isfile(ref_path) and not os.path.islink(ref_path):
        refs = _load_json(ref_path, "examples/manifest.json", reasons)
        if refs is not _LOAD_ERR:
            if not isinstance(refs, dict) or refs.get("schema") != _REF_SCHEMA:
                reasons.append(f"examples/manifest.json schema 非 {_REF_SCHEMA}")
            items = refs.get("items") if isinstance(refs, dict) else None
            if not isinstance(items, list):
                items = []
            have = set()
            for i, it in enumerate(items):
                if not isinstance(it, dict):
                    continue
                side, role, name = it.get("side"), it.get("role"), it.get("file")
                if side not in _REF_SIDES or role not in _REF_ROLES:
                    reasons.append(f"参考清单 items[{i}] side/role 非法")
                    continue
                if not isinstance(name, str) or not name.strip() or os.path.isabs(name) or ".." in name.split("/"):
                    reasons.append(f"参考清单 items[{i}].file 必须是 examples 内相对文件名")
                    continue
                fp = os.path.join(path, "examples", name)
                if os.path.islink(fp):
                    reasons.append(f"参考文件是软链 {name}")
                    continue
                if not os.path.isfile(fp) or os.path.getsize(fp) == 0:
                    reasons.append(f"参考文件缺失或为空 {name}")
                    continue
                have.add((side, role))
            for side in _REF_SIDES:
                for role in _REF_ROLES:
                    if (side, role) not in have:
                        reasons.append(f"参考清单缺 {side}/{role}")
    return reasons


def _check_style_dir(path, slug):
    """校验单个增量风格目录，返回原因列表；空列表 = 通过，可按名加载。"""
    reasons = []
    if os.path.islink(path):
        return ["软链目录拒绝加载"]
    for fname in _STYLE_FILES:
        fpath = os.path.join(path, fname)
        if os.path.islink(fpath):
            reasons.append(f"软链文件拒绝加载 {fname}")
        elif not os.path.isfile(fpath):
            reasons.append(f"缺少必需文件 {fname}")
        elif fname.endswith(".md"):
            try:
                with open(fpath, encoding="utf-8") as f:
                    if not f.read().strip():
                        reasons.append(f"规范文件为空 {fname}")
            except (OSError, UnicodeDecodeError) as e:
                reasons.append(f"规范文件不可读 {fname}：{e}")
    if reasons:
        return reasons

    tokens = _load_json(os.path.join(path, "theme.json"), "theme.json", reasons)
    if tokens is _LOAD_ERR:
        return reasons
    if not isinstance(tokens, dict):
        reasons.append("theme.json 不是 JSON 对象（顶层 null 也拒绝）")
    elif set(tokens) != set(_TOKEN_KEYS):
        reasons.append("theme.json 必须恰为七色扁平键 " + "/".join(_TOKEN_KEYS))
    else:
        bad = [k for k, v in tokens.items()
               if not (isinstance(v, str) and _HEX_RE.match(v))]
        if bad:
            reasons.append("theme.json 色值非法：" + "/".join(bad))

    receipt = _load_json(os.path.join(path, "_registration.json"),
                         "_registration.json", reasons)
    if receipt is _LOAD_ERR:
        return reasons
    if not isinstance(receipt, dict):
        reasons.append("_registration.json 不是 JSON 对象（顶层 null 也拒绝）")
        return reasons
    if receipt.get("approved") is not True:
        reasons.append("收据 approved 非严格 true，未批准不得加载")
    if receipt.get("rehearsal"):
        reasons.append("收据 rehearsal 为真，演练条目不得用于真实制作")
    if not isinstance(slug, str) or not _SLUG_RE.match(slug):
        reasons.append("slug 不符合白名单 ^[a-z0-9][a-z0-9-]{1,48}$")
    if receipt.get("slug") != slug:
        reasons.append("收据 slug 与目录名不一致")
    style_name = receipt.get("style_name")
    if not isinstance(style_name, str) or not style_name.strip():
        reasons.append("收据 style_name 缺失或为空")
    version = receipt.get("version")
    if not isinstance(version, str) or not version.strip():
        reasons.append("收据 version 缺失或为空")
    score = receipt.get("score")
    if isinstance(score, bool) or not isinstance(score, (int, float)) \
            or not (90 <= score <= 100):
        reasons.append("收据 score 必须是 90-100 的数字")
    if slug in PRESETS:
        reasons.append("与内置六套同名，拒绝")
    reasons.extend(_new_package_reasons(path, slug, receipt))
    return reasons


def scan_styles(root=None):
    """扫描增量风格目录，返回 {slug: [原因, ...]}；空列表 = 通过校验可加载。

    只看根下一级子目录（跳过软链与非目录项），用于诊断与测试。
    """
    root = os.path.realpath(root or _styles_root())
    result = {}
    if not os.path.isdir(root):
        return result
    for entry in sorted(os.listdir(root)):
        path = os.path.join(root, entry)
        if os.path.islink(path):
            result[entry] = ["软链目录拒绝加载"]
            continue
        if not os.path.isdir(path) or entry.startswith("."):
            continue
        result[entry] = _check_style_dir(path, entry)
    return result


def list_styles(root=None):
    """可加载风格全集：内置六套 + styles/ 下通过校验的增量风格，按名排序。"""
    valid = [slug for slug, reasons in scan_styles(root).items() if not reasons]
    return sorted(set(PRESETS) | set(valid))


def load_style_tokens(slug, root=None):
    """按名读取增量风格七色 tokens；未通过校验即抛 ValueError（含全部原因）。"""
    root = os.path.realpath(root or _styles_root())
    path = os.path.join(root, slug)
    if os.path.islink(path):
        reasons = ["软链目录拒绝加载"]
    elif not os.path.isdir(path):
        reasons = ["styles/ 下不存在该风格目录"]
    else:
        reasons = _check_style_dir(path, slug)
    if reasons:
        detail = "；".join(reasons)
        raise ValueError(
            f"未知主题预设 {slug}：既不是内置六套 {sorted(PRESETS)}，"
            f"也不是 styles/ 下通过校验的增量风格（原因：{detail}）；"
            "或直接传 tokens dict")
    with open(os.path.join(path, "theme.json"), encoding="utf-8") as f:
        tokens = json.load(f)
    return {k: tokens[k] for k in _TOKEN_KEYS}


def _hex(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

@dataclass
class Theme:
    name: str = "a-black-boldcut"
    tokens: dict = None

    def __post_init__(self):
        if self.tokens is None:
            if self.name in PRESETS:
                self.tokens = dict(PRESETS[self.name])
            else:
                self.tokens = load_style_tokens(self.name)

    def c(self, key):
        """取色为 (r, g, b, 255)。"""
        return _hex(self.tokens[key]) + (255,)

    def hashable(self):
        return {"name": self.name, "tokens": self.tokens}

def from_preset(name):
    return Theme(name=name)
