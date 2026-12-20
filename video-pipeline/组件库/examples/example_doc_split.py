#!/usr/bin/env python3
"""最小示例：文档切分组件。运行：python3 examples/example_doc_split.py"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from comp_lib import render_frames

data = json.loads((Path(__file__).parent / "data" / "doc_split.json").read_text("utf-8"))
for aspect in ("h", "v"):
    res = render_frames("doc_split", data, theme="grid-black-ai",
                        aspect=aspect, progress_list=(0.1, 0.45, 0.9))
    for p in res["paths"]:
        print(p)