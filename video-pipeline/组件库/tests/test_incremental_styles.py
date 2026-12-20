#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""增量风格加载自测（v3.3）：临时副本演练新增与异常拒绝，不触碰真实 styles/。

覆盖：合法新增、rehearsal 演练收据拒绝（含 vsa-v03 真实样品隔离根正反）、
JSON 顶层 null、空规范文件、软链/同名/坏数据/越界分等异常。
运行：python3 tests/test_incremental_styles.py
退出码 0 = 全部断言通过；演练产物仅落在 remake/_selftest/vsa-独立子目录/。
"""
import json
import os
import shutil
import sys

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
LIB_DIR = os.path.dirname(TESTS_DIR)                    # 组件库/
FLOW_ROOT = os.path.dirname(os.path.dirname(LIB_DIR))   # 工作根
SELFTEST = os.path.join(FLOW_ROOT, "remake", "_selftest", "vsa-独立子目录")
TMP_STYLES = os.path.join(SELFTEST, "styles-tmp")

sys.path.insert(0, LIB_DIR)

from comp_lib import theme as theme_mod
from comp_lib.theme import (PRESETS, Theme, list_styles, load_style_tokens,
                            scan_styles)

TOKEN_KEYS = ("page", "surface", "field", "text", "muted", "accent", "border")
GOOD_TOKENS = {"page": "#102030", "surface": "#1A2A3A", "field": "#243444",
               "text": "#FFFFFF", "muted": "#8899AA", "accent": "#FF5533",
               "border": "#3A4A5A"}

_passed = 0


def ok(cond, label):
    global _passed
    if not cond:
        print("FAIL:", label)
        sys.exit(1)
    _passed += 1
    print("  ok -", label)


def write_style(root, slug, *, approved=True, score=95, slug_field=None,
                theme=None, raw_theme=None, style_name="试点演示",
                version="v0.1", missing=None, rehearsal=None,
                doc_overrides=None, raw_receipt=None):
    """在演练根下造一个增量风格目录（默认全部字段合法）。"""
    d = os.path.join(root, slug)
    os.makedirs(d, exist_ok=True)
    if missing != "theme.json":
        content = raw_theme if raw_theme is not None else json.dumps(
            dict(theme or GOOD_TOKENS), ensure_ascii=False)
        with open(os.path.join(d, "theme.json"), "w", encoding="utf-8") as f:
            f.write(content)
    for name in ("规范简版.md", "规范完整.md", "组件动效清单.md"):
        if missing != name:
            text = (doc_overrides or {}).get(
                name, "# " + name + "（演练占位，非交付文档）")
            with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                f.write(text)
    if missing != "_registration.json":
        if raw_receipt is not None:
            with open(os.path.join(d, "_registration.json"), "w",
                      encoding="utf-8") as f:
                f.write(raw_receipt)
        else:
            receipt = {"schema": "vsa-receipt-v0.2",
                       "slug": slug_field if slug_field is not None else slug,
                       "style_name": style_name, "version": version,
                       "date": "2026-12-18", "score": score, "band": "A",
                       "approved": approved, "reviewed_by": "演练审核员",
                       "artifact_hint": "styles/" + slug + "/",
                       "evidence_summary": {"measured": 3, "stable": 2}}
            if rehearsal is not None:
                receipt["rehearsal"] = rehearsal
            with open(os.path.join(d, "_registration.json"), "w",
                      encoding="utf-8") as f:
                json.dump(receipt, f, ensure_ascii=False)
    return d


def main():
    global _passed
    print("== ① 真实 styles/ 基线（只读，不触碰） ==")
    ok(list_styles() == sorted(PRESETS), "真实根可加载全集 = 内置六套")
    ok(scan_styles() == {}, "真实根无增量目录（scan 为空）")
    ok(all(Theme(name=n).tokens == PRESETS[n] for n in PRESETS),
       "内置六套按名加载 tokens 与 PRESETS 逐键一致")

    print("== ② 临时副本演练：合法第 7 套 + 异常目录 ==")
    if os.path.isdir(SELFTEST):
        shutil.rmtree(SELFTEST)
    os.makedirs(TMP_STYLES)
    write_style(TMP_STYLES, "pilot-demo")
    write_style(TMP_STYLES, "bad-unapproved", approved=False)
    write_style(TMP_STYLES, "bad-score89", score=89)
    write_style(TMP_STYLES, "bad-score-bool", score=True)
    write_style(TMP_STYLES, "bad-score101", score=101)
    write_style(TMP_STYLES, "bad-hex",
                theme=dict(GOOD_TOKENS, text="#GGHHHH"))
    write_style(TMP_STYLES, "bad-extra-key",
                theme=dict(GOOD_TOKENS, shadow="#000000"))
    write_style(TMP_STYLES, "bad-missing-doc", missing="规范完整.md")
    write_style(TMP_STYLES, "bad-missing-receipt",
                missing="_registration.json")
    write_style(TMP_STYLES, "bad-raw-theme", raw_theme="not json{{{")
    write_style(TMP_STYLES, "bad-slug-mismatch", slug_field="other-slug")
    write_style(TMP_STYLES, "bad-empty-name", style_name="   ")
    write_style(TMP_STYLES, "bad-rehearsal", rehearsal=True)
    write_style(TMP_STYLES, "bad-theme-null", raw_theme="null")
    write_style(TMP_STYLES, "bad-receipt-null", raw_receipt="null")
    write_style(TMP_STYLES, "bad-empty-doc", doc_overrides={"规范简版.md": ""})
    write_style(TMP_STYLES, "bad-ws-doc",
                doc_overrides={"规范完整.md": "  \n\t "})
    write_style(TMP_STYLES, "good-rehearsal-false", rehearsal=False)
    write_style(TMP_STYLES, "BadSlug")            # 目录名本身不合法
    write_style(TMP_STYLES, "grid-black-ai")      # 与内置六套同名
    outside = write_style(SELFTEST, "outside-real-style")
    os.symlink(outside, os.path.join(TMP_STYLES, "bad-symlink"))

    scan = scan_styles(TMP_STYLES)
    ok(scan.get("pilot-demo") == [], "合法第 7 套通过校验（原因列表为空）")
    ok(scan.get("good-rehearsal-false") == [],
       "rehearsal:false 收据视为正式收据，通过校验")
    ok(scan["bad-rehearsal"] == ["收据 rehearsal 为真，演练条目不得用于真实制作"],
       "rehearsal:true 演练收据被拒")
    ok(scan["bad-theme-null"] == ["theme.json 不是 JSON 对象（顶层 null 也拒绝）"],
       "theme.json 顶层 null 被拒（修复前 reasons 为空会放行）")
    ok(scan["bad-receipt-null"] == ["_registration.json 不是 JSON 对象（顶层 null 也拒绝）"],
       "_registration.json 顶层 null 被拒")
    ok(scan["bad-empty-doc"] == ["规范文件为空 规范简版.md"], "空规范文件被拒")
    ok(scan["bad-ws-doc"] == ["规范文件为空 规范完整.md"], "纯空白规范文件被拒")
    bad = {k: v for k, v in scan.items()
           if k not in ("pilot-demo", "good-rehearsal-false")}
    ok(len(bad) == 19 and all(bad.values()),
       "19 个异常目录全部被拒（软链/同名/未批准/演练收据/null/空规范/坏数据/越界分/非法 slug 各有原因）")
    ok(list_styles(TMP_STYLES) == sorted(set(PRESETS) | {"pilot-demo", "good-rehearsal-false"}),
       "异常目录不进入可加载全集")

    print("== ③ 增量生效 + 内置不受影响（真实组件渲染） ==")
    orig_root = theme_mod._styles_root
    theme_mod._styles_root = lambda: TMP_STYLES
    try:
        t = Theme(name="pilot-demo")
        ok(t.tokens == GOOD_TOKENS, "Theme(name=增量slug) 走增量 tokens")
        expect = [(16, 32, 48, 255), (26, 42, 58, 255), (36, 52, 68, 255),
                  (255, 255, 255, 255), (136, 153, 170, 255),
                  (255, 85, 51, 255), (58, 74, 90, 255)]
        ok([t.c(k) for k in TOKEN_KEYS] == expect,
           "c(key) 七键返回 (r,g,b,255) 与收据七色一致")
        ok(Theme(name="grid-black-ai").tokens == PRESETS["grid-black-ai"],
           "存在同名增量目录时内置六套仍优先且不受影响")
        ok(Theme(name="good-rehearsal-false").tokens == GOOD_TOKENS,
           "rehearsal:false 增量风格 Theme 按名加载")
        from comp_lib import render_frame
        with open(os.path.join(LIB_DIR, "examples", "data", "title_card.json"),
                  encoding="utf-8") as f:
            data = json.load(f)
        cache_dir = os.path.join(SELFTEST, "render-cache")
        path = render_frame("title_card", data, theme="pilot-demo",
                            aspect="h", resolution="1080p", progress=0.8,
                            cache_dir=cache_dir, use_cache=False)
        ok(str(path).startswith(SELFTEST) and os.path.isfile(str(path)),
           "真实组件渲染落盘且位于白名单临时目录: " + str(path))
        from PIL import Image
        img = Image.open(str(path)).convert("RGB")
        px = img.getpixel((2, 2))
        ok(px == (16, 32, 48),
           "渲染底色像素 (2,2) == page 色 #102030，实测 " + str(px))
    finally:
        theme_mod._styles_root = orig_root

    print("== ④ 按名读取异常风格全部拒绝 + 真实根复原 ==")
    for slug in sorted(bad):
        try:
            load_style_tokens(slug, TMP_STYLES)
            print("FAIL: 异常风格被按名加载:", slug)
            sys.exit(1)
        except ValueError:
            _passed += 1
    ok(True, "19 个异常风格按名读取全部抛 ValueError")
    ok(list_styles() == sorted(PRESETS), "恢复默认根后真实根全集仍=内置六套")

    print("== ⑤ vsa-v03 收据样品隔离根正反测试（只复制，不改原记录） ==")
    v03 = os.path.join(FLOW_ROOT, "remake", "_selftest", "vsa-v03")
    samples = [os.path.join(v03, "run1", "styles", "test-style.rolled-back-2026-12-18"),
               os.path.join(v03, "run2", "styles", "test-style.rolled-back-2026-12-18")]
    if all(os.path.isdir(p) for p in samples):
        def snap(base):
            state = {}
            for dirpath, _dirs, files in os.walk(base):
                for fn in files:
                    fp = os.path.join(dirpath, fn)
                    st = os.lstat(fp)
                    state[os.path.relpath(fp, base)] = (st.st_size, st.st_mtime_ns)
            return state
        iso_root = os.path.join(SELFTEST, "v03-copy", "styles")
        os.makedirs(iso_root)
        shutil.copytree(samples[0], os.path.join(iso_root, "test-style"))
        shutil.copytree(samples[1], os.path.join(iso_root, "formal-v03"))
        before = {p: snap(p) for p in samples}
        ok(scan_styles(iso_root).get("test-style")
           == ["收据 rehearsal 为真，演练条目不得用于真实制作"],
           "v0.3 真实演练收据（rehearsal:true）被拒且原因唯一")
        receipt_path = os.path.join(iso_root, "formal-v03", "_registration.json")
        with open(receipt_path, encoding="utf-8") as f:
            formal = json.load(f)
        formal.pop("rehearsal", None)
        formal["slug"] = "formal-v03"
        with open(receipt_path, "w", encoding="utf-8") as f:
            json.dump(formal, f, ensure_ascii=False)
        ok(scan_styles(iso_root).get("formal-v03") == [],
           "同样品去掉 rehearsal（合成正式格式 fixture）通过校验")
        ok(load_style_tokens("formal-v03", iso_root)
           == {k: "#123456" for k in TOKEN_KEYS},
           "正式格式 fixture 按名读取七色 tokens")
        theme_mod._styles_root = lambda: iso_root
        try:
            ok(Theme(name="formal-v03").tokens["accent"] == "#123456",
               "Theme(name=formal-v03) 按 v0.3 正式收据渲染 tokens")
        finally:
            theme_mod._styles_root = orig_root
        after = {p: snap(p) for p in samples}
        ok(before == after, "vsa-v03 原始收据样品未被修改（size+mtime 逐文件一致）")
    else:
        ok(True, "vsa-v03 演练样品目录不存在，跳过隔离根正反测试")

    print("PASS: %d 项断言全部通过；演练产物在 %s" % (_passed, SELFTEST))


if __name__ == "__main__":
    main()
