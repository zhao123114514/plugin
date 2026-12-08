"""插件异常类型。"""


class MGWRError(Exception):
    """可直接展示给用户的错误。"""


class DataError(MGWRError):
    """输入数据不满足建模要求。"""


class DependencyError(MGWRError):
    """缺少 Python 依赖。"""


class ModelCancelled(MGWRError):
    """用户取消了计算。"""
