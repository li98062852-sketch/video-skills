#!/usr/bin/env python3
"""素材索引独立自测：单根/多根登记、跨项目搜索、sha256 去重、隐藏与缓存跳过、软链接跳过、
索引自身（含 --index 自定义路径）跳过、增量更新/更新/移除、remove_entry。临时目录自建自清。

运行：python3 -B tools/test_素材索引.py
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parent / "素材索引.py"
BASE = Path(__file__).resolve().parent.parent.parent / "remake" / "_selftest"
FX = BASE / "tmp-素材索引自测"
FX2 = BASE / "tmp-素材索引根二"
PY = sys.executable


def py(*args):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    r = subprocess.run([PY, "-B", str(TOOL)] + list(args), capture_output=True,
                       text=True, env=env)
    if r.returncode != 0:
        raise AssertionError("命令失败 " + str(args) + ": " + r.stderr[-800:])
    return r.stdout


def items_of(idx):
    return json.loads(Path(idx).read_text("utf-8"))["items"]


def load_tool():
    spec = importlib.util.spec_from_file_location("素材索引", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_fixture():
    shutil.rmtree(FX, ignore_errors=True)
    shutil.rmtree(FX2, ignore_errors=True)
    (FX / "sub").mkdir(parents=True)
    (FX / "tmp").mkdir()
    (FX / "a.txt").write_text("alpha", "utf-8")
    (FX / "sub" / "图片.png").write_bytes(b"PNG-A")
    (FX / "重复.txt").write_text("alpha", "utf-8")
    (FX / "tmp" / "缓存.bin").write_bytes(b"CACHE")
    (FX / ".secret.txt").write_text("hidden", "utf-8")
    comp = FX / "comp_lib" / "components"
    comp.mkdir(parents=True)
    (comp / "示例组件.py").write_text(
        chr(34) * 3 + "示例：演示组件用途登记。" + chr(34) * 3
        + "\nfrom .base import Component\n",
        "utf-8")
    os.symlink(FX / "a.txt", FX / "link-a.txt")
    os.symlink(FX / "sub", FX / "link-dir")
    (FX2 / "sub").mkdir(parents=True)
    (FX2 / "b.txt").write_text("beta", "utf-8")
    (FX2 / "sub" / "图片.png").write_bytes(b"PNG-B")
    (FX2 / "重复2.txt").write_text("alpha", "utf-8")


def check_basic():
    idx = FX / "素材索引.json"
    py("build", str(FX))
    it = items_of(idx)
    paths = sorted(x["path"] for x in it)
    fails = []
    if paths != ["a.txt", "comp_lib/components/示例组件.py", "sub/图片.png"]:
        fails.append("登记集合不符：" + str(paths))
    comp_it = next((x for x in it if x["kind"] == "组件"), None)
    if not comp_it:
        fails.append("组件未识别")
    elif "演示组件用途" not in comp_it["purpose"]:
        fails.append("组件用途未取 docstring：" + str(comp_it))
    if any("tmp" in x["path"] or ".secret" in x["path"] or "link" in x["path"] for x in it):
        fails.append("隐藏/缓存/软链接被登记")
    if len({x["sha256"] for x in it}) != len(it):
        fails.append("同内容未去重")
    return fails


def check_multi_root():
    idx = FX / "素材索引.json"
    py("build", str(FX), str(FX2), "--index", str(idx))
    doc = json.loads(idx.read_text("utf-8"))
    items = doc["items"]
    fails = []
    if len(doc.get("roots", [])) != 2:
        fails.append("roots 未记两根：" + str(doc.get("roots")))
    roots = {x["root"] for x in items}
    if str(FX) not in roots or str(FX2) not in roots:
        fails.append("条目未覆盖两根")
    if [x for x in items if x["path"] == "重复2.txt"]:
        fails.append("跨根同 sha 未去重")
    hits = py("search", "图片", "--index", str(idx))
    if str(FX2 / "sub" / "图片.png") not in hits:
        fails.append("跨根搜索未命中根二图片")
    hits2 = py("search", "b.txt", "--index", str(idx))
    if "b.txt" not in hits2:
        fails.append("根二搜索未命中")
    return fails


def check_custom_index_skip():
    idx = FX / "idx-custom.json"
    py("build", str(FX), str(FX2), "--index", str(idx))
    it = items_of(idx)
    fails = []
    if any("idx-custom" in x["path"] for x in it):
        fails.append("自定义索引路径被登记")
    out = py("build", str(FX), str(FX2), "--index", str(idx))
    if "新增 0 / 更新 0 / 移除 0" not in out:
        fails.append("二次 build 非幂等：" + out)
    if any("素材索引.json" in x["path"] for x in it):
        fails.append("默认名索引文件残留在条目")
    return fails


def check_update_remove():
    idx = FX2 / "索引.json"
    py("build", str(FX), str(FX2), "--index", str(idx))
    before = len(items_of(idx))
    (FX / "a.txt").write_text("alpha-changed", "utf-8")
    out = py("build", str(FX), str(FX2), "--index", str(idx))
    after = items_of(idx)
    fails = []
    if "更新 1" not in out:
        fails.append("内容变更未计更新：" + out)
    if "新增 1" not in out:
        fails.append("重复2.txt 应因旧内容独立成为新增：" + out)
    if len(after) != before + 1:
        fails.append("总条数应为 " + str(before + 1) + "，实际 " + str(len(after)))
    (FX2 / "b.txt").unlink()
    out2 = py("build", str(FX), str(FX2), "--index", str(idx))
    if "移除 1" not in out2:
        fails.append("文件消失未移除：" + out2)
    return fails


def check_search_kind_and_remove_entry():
    idx = FX / "素材索引.json"
    py("build", str(FX), str(FX2), "--index", str(idx))
    fails = []
    hits = py("search", "示例", "--index", str(idx), "--kind", "组件")
    if "示例组件" not in hits or "a.txt" in hits:
        fails.append("kind 过滤失效：" + hits)
    mod = load_tool()
    full = str(FX2) + "/sub/图片.png"
    r1 = mod.remove_entry(idx, full)
    r2 = mod.remove_entry(idx, full)
    if (r1, r2) != (True, False):
        fails.append("remove_entry 结果异常：" + str((r1, r2)))
    left = [x for x in items_of(idx) if x["path"] == "sub/图片.png" and x["root"] == str(FX2)]
    if left:
        fails.append("remove_entry 未真正移除")
    return fails


def main():
    make_fixture()
    total = 0
    for label, fn in (("单根登记", check_basic),
                      ("多根跨项目", check_multi_root),
                      ("自定义索引跳过", check_custom_index_skip),
                      ("增量更新/移除", check_update_remove),
                      ("kind过滤/remove_entry", check_search_kind_and_remove_entry)):
        fails = fn()
        print("[" + ("PASS" if not fails else "FAIL") + "] " + label
              + "（" + str(len(fails)) + " 处问题）")
        for f in fails:
            print("  - " + f)
        total += len(fails)
    shutil.rmtree(FX, ignore_errors=True)
    shutil.rmtree(FX2, ignore_errors=True)
    print("[" + ("PASS" if not total else "FAIL") + "] 素材索引（" + str(total) + " 处问题）")
    sys.exit(1 if total else 0)


if __name__ == "__main__":
    main()