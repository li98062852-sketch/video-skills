"""数据声明式组件注册：组件清单由 registry/components.json 声明，只从受信任目录加载。

信任边界：
  · 模块必须位于 comp_lib/components/ 内（realpath 校验，拒绝软链与目录逃逸）；
  · 模块源码命中可疑动态执行/外联关键字（exec/eval/subprocess/socket/urllib 等）即拒绝；
  · 模块 NAME/VERSION 必须与清单一致（版本漂移直接报错，不允许旧缓存冒充新组件）；
  · 只加载清单内点名的模块，绝不从风格包目录加载任何代码。
"""
import importlib.util
import json
import os
import sys

from .components import REGISTRY, register

COMPONENTS_DIR = os.path.dirname(os.path.abspath(__file__))
TRUSTED_DIR = os.path.join(COMPONENTS_DIR, "components")
REG_PATH = os.environ.get("VP_COMPONENT_REGISTRY") or os.path.join(
    os.path.dirname(COMPONENTS_DIR), "registry", "components.json")
SCHEMA = "component-registry/1"
BANNED = ("subprocess", "os.system", "eval(", "exec(", "__import__", "importlib",
          "socket", "urllib", "requests", "shutil")


class RegistryError(Exception):
    pass


def _read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_registry(path=None):
    """读组件清单并校验结构，返回 {name: entry}；结构非法直接抛错。"""
    path = path or REG_PATH
    data = _read(path)
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise RegistryError("组件清单 schema 必须是 %s" % SCHEMA)
    if data.get("trusted_root") != "comp_lib/components":
        raise RegistryError("组件清单 trusted_root 必须是 comp_lib/components")
    items = data.get("components")
    if not isinstance(items, dict) or not items:
        raise RegistryError("组件清单 components 必须是非空对象")
    entries = {}
    for name, e in items.items():
        if not isinstance(name, str) or not name.strip():
            raise RegistryError("组件名必须是字符串")
        if not isinstance(e, dict):
            raise RegistryError("组件 %r 条目必须是对象" % name)
        mod = e.get("module")
        if not isinstance(mod, str) or not mod.endswith(".py"):
            raise RegistryError("组件 %r 缺 module（须为 comp_lib/components 下的 .py）" % name)
        if os.path.isabs(mod) or mod.startswith("..") or ".." in mod.split("/"):
            raise RegistryError("组件 %r module 必须是受信任目录内的相对路径：%r" % (name, mod))
        if not isinstance(e.get("version"), str) or not e["version"].strip():
            raise RegistryError("组件 %r 缺 version" % name)
        kw = e.get("keywords")
        if not isinstance(kw, list) or not all(isinstance(k, str) and k for k in kw):
            raise RegistryError("组件 %r keywords 必须是非空字符串数组" % name)
        inp = e.get("inputs")
        if not isinstance(inp, list) or not all(isinstance(k, str) and k for k in inp):
            raise RegistryError("组件 %r inputs 必须是字符串数组" % name)
        if not isinstance(e.get("style_params"), bool):
            raise RegistryError("组件 %r style_params 必须是布尔" % name)
        entries[name] = dict(e)
        entries[name]["path"] = os.path.join(TRUSTED_DIR, mod)
    return entries


def check_module(rel):
    """校验模块路径与源码，返回 (abs_path, errors)。"""
    errors = []
    if os.path.isabs(rel) or rel.startswith("..") or ".." in rel.split("/"):
        return None, ["模块路径必须是受信任目录内相对路径：%r" % rel]
    path = os.path.join(TRUSTED_DIR, rel)
    real = os.path.realpath(path)
    if not real.startswith(os.path.realpath(TRUSTED_DIR) + os.sep):
        return None, ["模块越出受信任目录：%r" % rel]
    if os.path.islink(path):
        return None, ["模块是软链，拒绝：%r" % rel]
    if not os.path.isfile(path):
        return None, ["模块不存在：%r" % rel]
    with open(path, encoding="utf-8") as f:
        src = f.read()
    hits = [b for b in BANNED if b in src]
    if hits:
        errors.append("模块含不可信调用（%s）：%r" % ("/".join(hits), rel))
    return (None if errors else path), errors


def ensure_registered(names=None, path=None):
    """按清单加载受信任组件并注册进 REGISTRY，返回 {name: meta}。"""
    entries = load_registry(path)
    want = sorted(entries) if names is None else sorted(set(names))
    done = {}
    for name in want:
        e = entries.get(name)
        if e is None:
            raise RegistryError("组件 %r 未在 registry/components.json 声明" % name)
        p, errs = check_module(e["module"])
        if errs:
            raise RegistryError("；".join(errs))
        stem = os.path.splitext(e["module"])[0].replace("/", ".")
        modname = "comp_lib.components." + stem
        spec = importlib.util.spec_from_file_location(modname, p)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[modname] = mod
        spec.loader.exec_module(mod)
        cls = getattr(mod, "".join(part.capitalize() for part in name.split("_")), None)
        if cls is None:
            cands = [v for v in vars(mod).values()
                     if getattr(v, "NAME", None) == name]
            cls = cands[0] if cands else None
        if cls is None:
            raise RegistryError("组件 %r 模块里找不到 NAME=%r 的组件类" % (name, name))
        if getattr(cls, "NAME", None) != name:
            raise RegistryError("组件 %r 模块 NAME=%r 与清单不一致" % (name, getattr(cls, "NAME", None)))
        if getattr(cls, "VERSION", None) != e["version"]:
            raise RegistryError("组件 %r 版本漂移：清单 %r，代码 %r（改代码须同步升版本）"
                                % (name, e["version"], getattr(cls, "VERSION", None)))
        register(cls)
        done[name] = dict(e)
    return done