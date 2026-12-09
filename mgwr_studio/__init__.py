"""
MGWR Studio — 多尺度地理加权回归工作台。

QGIS 插件入口。保持模块级导入轻量，避免在 QGIS 启动时加载 mgwr /
matplotlib 等较重的科学计算依赖。
"""


def classFactory(iface):  # noqa: N802 (QGIS plugin API)
    from .plugin import MGWRStudioPlugin

    return MGWRStudioPlugin(iface)
