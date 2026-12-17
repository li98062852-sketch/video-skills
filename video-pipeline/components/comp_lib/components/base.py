class Component:
    """组件基类：NAME/VERSION 参与缓存键，VERSION 变更即整体失效。

    子类只需实现 draw(ctx, data, progress)：
      ctx   绘制上下文（逻辑坐标 + 主题 + 安全区几何）
      data  外部数据 dict（结构契约见各组件 docstring）
      progress 0..1 镜头进度，动画铺满 0.05–0.95
    """
    NAME = "base"
    VERSION = "1.0.0"

    def draw(self, ctx, data, progress):
        raise NotImplementedError

    def _require(self, data, keys):
        missing = [k for k in keys if k not in data]
        if missing:
            raise ValueError(f"{self.NAME}: 数据缺少必填键 {missing}")