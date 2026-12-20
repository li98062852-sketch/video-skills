"""组件注册表：新增组件 = 新文件继承 base.Component 并登记进 REGISTRY。"""
from .base import Component
from .compare_card import CompareCard
from .data_flow import DataFlow
from .doc_split import DocSplit
from .keyword_highlight import KeywordHighlight
from .subtitle import Subtitle
from .title_card import TitleCard
from .vector_search import VectorSearch
from .zoom_pan import ZoomPan

REGISTRY = {c.NAME: c for c in (DocSplit, VectorSearch, DataFlow,
                                Subtitle, TitleCard, KeywordHighlight, CompareCard, ZoomPan)}

def register(component):
    """数据声明注册入口：由 comp_lib/registry_ext.py 只从受信任目录加载后调用。"""
    name = getattr(component, "NAME", None)
    if not isinstance(name, str) or not name.strip():
        raise ValueError("组件缺 NAME，拒绝注册")
    REGISTRY[name] = component
    return component

def get_component(name):
    if name not in REGISTRY:
        raise ValueError(f"未知组件 {name}，可用：{sorted(REGISTRY)}")
    return REGISTRY[name]()