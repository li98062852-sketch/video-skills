#!/usr/bin/env python3
"""素材与组件索引：扫描显式指定的本地目录（可一次多个根、跨项目），登记素材与组件（路径/用途/来源/sha256），支持关键词查找。

· 不联网；只扫描命令行显式给定的根目录；跳过隐藏文件、缓存目录（tmp/cache/.git/__pycache__/node_modules/.out 等）、
  软链接（文件与目录都不跟随，防出根、防环）与索引文件自身（含 --index 自定义路径，按解析后绝对路径匹配）。
· sha256 去重：内容相同的文件只登记首次出现的一份（跨根同样去重）。
· build 可重复执行 = 增量更新：文件仍在的条目保留、内容变更更新、文件消失移除、新文件登记。
· 组件识别：路径含 comp_lib/components 的 .py，用途取模块 docstring 首行。
· 索引格式 version 2：条目含 "root"（该文件所在根的绝对路径）；旧 version 1 单根索引可读（root 取旧文档字段）。

用法：
  python3 tools/素材索引.py build <根目录> [<根目录>...] [--index 索引.json] [--meta 用途.json]
  python3 tools/素材索引.py search <关键词> [--index 索引.json] [--kind 类型]
  python3 tools/素材索引.py list [--index 索引.json]

索引默认写到第一个根目录下的 素材索引.json，--index 可另指定（任意位置，且自身不会被登记）；
--meta 可选 JSON：{"相对路径": {"purpose": "...", "source": "..."}} 覆盖自动用途/来源（按相对路径匹配任意根）。
"""
import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path

_TQ1 = '"""'
_TQ2 = "'''"

SKIP_DIRS = {"tmp", "cache", ".git", "__pycache__", "node_modules", ".out",
             ".drawai-motion", ".svn", ".hg"}
INDEX_NAME = "素材索引.json"
KIND_BY_EXT = {
    ".png": "图片", ".jpg": "图片", ".jpeg": "图片", ".webp": "图片", ".gif": "图片", ".svg": "图片",
    ".mp4": "视频", ".mov": "视频", ".webm": "视频", ".mkv": "视频",
    ".mp3": "音频", ".wav": "音频", ".m4a": "音频", ".aac": "音频", ".flac": "音频",
    ".md": "文档", ".txt": "文档", ".pdf": "文档", ".docx": "文档",
    ".json": "数据", ".csv": "数据", ".srt": "数据",
    ".py": "代码", ".sh": "代码", ".js": "代码", ".ts": "代码",
}
KIND_LABEL = {"图片": "图片素材", "视频": "视频素材", "音频": "音频素材",
              "文档": "文档素材", "数据": "数据文件", "代码": "代码文件"}

def _is_component(rel):
    parts = rel.parts
    return rel.suffix == ".py" and "comp_lib" in parts and "components" in parts

def _docstring_purpose(path):
    try:
        lines = path.read_text("utf-8", errors="replace").splitlines()
    except OSError:
        return "代码文件"
    if lines and lines[0].lstrip().startswith("#!"):
        lines = lines[1:]
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s:
            continue
        if s.startswith((_TQ1, _TQ2)):
            first = s[3:].strip(_TQ1[0] + _TQ2[0]).strip()
            if first:
                return first
            for nxt in lines[i + 1:i + 3]:
                nxt = nxt.strip().strip(_TQ1[0] + _TQ2[0]).strip()
                if nxt:
                    return nxt
            break
        break
    return "代码文件"

def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def scan(root):
    """返回 [(rel_posix, abs_path)]；剔除隐藏文件/目录、缓存目录与软链接。"""
    out = []
    for p in sorted(root.rglob("*")):
        if p.is_symlink():  # 软链接不登记（防出根与环）；目录软链接 rglob 也不会深入
            continue
        if not p.is_file():
            continue
        rel = p.relative_to(root)
        if any(part in SKIP_DIRS or part.startswith(".") for part in rel.parts):
            continue
        out.append((rel.as_posix(), p))
    return out

def build(root_strs, index_path=None, meta_path=None):
    """扫描一个或多个根目录并增量更新索引；返回 {total/added/updated/removed/deduped/index}。"""
    if isinstance(root_strs, (str, Path)):
        root_strs = [root_strs]
    roots = []
    for s in root_strs:
        r = Path(s).resolve()
        if not r.is_dir():
            raise SystemExit(f"目录不存在：{s}")
        roots.append((str(s), r))
    index_path = Path(index_path) if index_path else roots[0][1] / INDEX_NAME
    index_abs = index_path.resolve()
    meta = json.loads(Path(meta_path).read_text("utf-8")) if meta_path else {}
    # 读旧索引（v2 按 (root,path) 键；v1 单根条目 root 取旧文档字段）
    old_items = {}
    if index_path.exists():
        old_doc = json.loads(index_path.read_text("utf-8"))
        old_root = str(old_doc.get("root", ""))
        for it in old_doc.get("items", []):
            old_items[(it.get("root", old_root), it["path"])] = it
    seen_sha, items = {}, []
    added = updated = deduped = 0
    for root_str, root in roots:
        for rel, p in scan(root):
            if p.name == INDEX_NAME or p.resolve() == index_abs:
                continue  # 索引自身不登记（含 --index 自定义路径）
            digest = sha256_of(p)
            if digest in seen_sha:
                deduped += 1
                continue
            seen_sha[digest] = (root_str, rel)
            comp = _is_component(p.relative_to(root))
            kind = "组件" if comp else KIND_BY_EXT.get(p.suffix.lower(), "其他")
            m = meta.get(rel, {})
            purpose = m.get("purpose") or (_docstring_purpose(p) if comp else KIND_LABEL.get(kind, "其他文件"))
            source = m.get("source") or ("comp_lib 组件库" if comp else root_str)
            item = {"root": root_str, "path": rel,
                    "name": p.stem if comp else p.name,
                    "ext": p.suffix.lower().lstrip("."), "kind": kind,
                    "purpose": purpose, "source": source, "sha256": digest,
                    "bytes": p.stat().st_size,
                    "mtime": datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")}
            prev = old_items.get((root_str, rel))
            if prev is None:
                added += 1
            elif prev.get("sha256") != digest:
                updated += 1
            items.append(item)
    kept = {(it["root"], it["path"]) for it in items}
    removed = sum(1 for k in old_items if k not in kept)
    items.sort(key=lambda it: (it["root"], it["path"]))
    doc = {"version": 2, "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
           "roots": [rs for rs, _ in roots], "count": len(items), "items": items}
    index_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", "utf-8")
    return {"index": str(index_path), "total": len(items), "added": added,
            "updated": updated, "removed": removed, "deduped": deduped}

def load_index(index_path):
    p = Path(index_path)
    if not p.exists():
        raise SystemExit(f"索引不存在：{p}（先用 build 生成）")
    return json.loads(p.read_text("utf-8"))

def search(index_path, keyword, kind=None):
    """按关键词查 name/path/purpose/source/root（不区分大小写），可选按 kind 过滤；跨根合并返回。"""
    kw = keyword.lower()
    hits = []
    for it in load_index(index_path)["items"]:
        if kind and it["kind"] != kind:
            continue
        hay = " ".join([it["name"], it["path"], it["purpose"], it["source"], it["root"]]).lower()
        if kw in hay:
            hits.append(it)
    return hits

def remove_entry(index_path, full_path):
    """按 绝对路径（root/path）或纯相对路径 精确移除一条登记（文件本体不动）；返回是否移除。"""
    doc = load_index(index_path)
    before = len(doc["items"])
    kept = []
    for it in doc["items"]:
        abs_path = it["root"] + "/" + it["path"]
        if it["path"] == full_path or abs_path == full_path:
            continue
        kept.append(it)
    doc["items"] = kept
    if len(doc["items"]) == before:
        return False
    doc["count"] = len(doc["items"])
    doc["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    Path(index_path).write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", "utf-8")
    return True

def _print_items(items):
    for it in items:
        print(f"{it['kind']}\t{it['name']}\t{it['root']}/{it['path']}\t{it['purpose']}")

def _cli():
    ap = argparse.ArgumentParser(description="本地素材与组件索引（无联网，根目录需显式指定，可多根跨项目）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="扫描一个或多个根目录并增量更新索引")
    b.add_argument("root", nargs="+", help="一个或多个根目录")
    b.add_argument("--index", default=None, help="索引输出路径，默认 <第一个根>/素材索引.json")
    b.add_argument("--meta", default=None, help="可选 JSON：覆盖条目的 purpose/source")
    s = sub.add_parser("search", help="按关键词查找")
    s.add_argument("keyword")
    s.add_argument("--index", default=None)
    s.add_argument("--kind", default=None, help="按类型过滤（图片/视频/音频/文档/数据/代码/组件）")
    l = sub.add_parser("list", help="列出全部登记")
    l.add_argument("--index", default=None)
    a = ap.parse_args()
    if a.cmd == "build":
        r = build(a.root, a.index, a.meta)
        print(f"索引 {r['index']}：共 {r['total']} 条（新增 {r['added']} / 更新 {r['updated']} / 移除 {r['removed']} / 去重 {r['deduped']}）")
    elif a.cmd == "search":
        hits = search(a.index, a.keyword, a.kind)
        _print_items(hits)
        print(f"共 {len(hits)} 条匹配「{a.keyword}」")
    else:
        doc = load_index(a.index)
        _print_items(doc["items"])
        print(f"共 {doc['count']} 条登记")

if __name__ == "__main__":
    _cli()
