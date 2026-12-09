"""插件内部的数据结构。

这些对象只保存纯 Python / NumPy 数据（PreparedData 还保存 QgsGeometry
的引用，但只在主线程使用），便于在计算进程和结果窗口之间传递。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

import numpy as np


def fmt(value: Any, digits: int = 3, dash: str = "—") -> str:
    """格式化数值，None / NaN 显示为破折号。"""
    if value is None:
        return dash
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not np.isfinite(v):
        return dash
    if abs(v) >= 1e6 or (0 < abs(v) < 1e-3):
        return f"{v:.{digits}e}"
    return f"{v:.{digits}f}"


@dataclass
class ModelSpec:
    """一次建模的完整设定。"""

    layer_id: str = ""
    layer_name: str = ""
    y_name: str = ""
    x_names: list[str] = field(default_factory=list)
    model_type: str = "MGWR"  # MGWR / GWR
    kernel: str = "bisquare"
    fixed: bool = False
    criterion: str = "AICc"
    bw_min: Optional[float] = None
    bw_max: Optional[float] = None
    standardize: bool = False
    constant: bool = True
    n_jobs: int = 1
    use_selection: bool = False
    selected_count: int = 0
    total_count: int = 0
    coords_kind: str = "point"
    crs_note: str = ""
    coord_unit: str = "地图单位"
    layer_crs_authid: str = ""
    output_group: str = "MGWR Studio"
    make_layer: bool = True
    auto_style: bool = True
    compute_local_collinearity: bool = True
    open_results: bool = True

    @property
    def kernel_label(self) -> str:
        names = {
            "bisquare": "双平方",
            "gaussian": "高斯",
            "exponential": "指数",
        }
        return ("固定" if self.fixed else "自适应") + " · " + names.get(self.kernel, self.kernel)

    @property
    def model_label(self) -> str:
        return "MGWR（多尺度）" if self.model_type == "MGWR" else "GWR（单尺度）"


@dataclass
class PreparedData:
    """从 QGIS 图层抽取并清洗后的建模数据。"""

    feature_ids: list[int]
    geometries: list[Any]
    coords: np.ndarray
    y: np.ndarray
    X: np.ndarray
    x_names: list[str]
    y_name: str
    layer_name: str
    layer_id: str = ""
    n_total: int = 0
    dropped: int = 0
    duplicates: int = 0
    vif: list[float] = field(default_factory=list)
    vif_names: list[str] = field(default_factory=list)
    rank: int = 0
    rank_deficient: bool = False
    coords_kind: str = "point"
    crs_note: str = ""
    coord_unit: str = "地图单位"
    layer_crs_authid: str = ""
    geometry_type: str = "Point"
    warnings: list[str] = field(default_factory=list)

    @property
    def n(self) -> int:
        return int(self.X.shape[0])

    @property
    def k(self) -> int:
        return int(self.X.shape[1])


@dataclass
class ModelResult:
    """模型结果，供结果窗口、制图和报告共用。"""

    spec: ModelSpec
    coef_names: list[str]
    params: np.ndarray
    bse: np.ndarray
    tvalues: np.ndarray
    y_obs: np.ndarray
    y_fit: np.ndarray
    resid: np.ndarray
    z_resid: np.ndarray
    local_r2: Optional[np.ndarray]
    influence: Optional[np.ndarray]
    cooksd: Optional[np.ndarray]
    local_cn: Optional[np.ndarray]
    max_vdp: Optional[np.ndarray]
    bws: list[float]
    enp_j: Optional[list[float]]
    adj_t: Optional[list[float]]
    adj_alpha: Optional[list[float]]
    metrics: dict[str, float]
    global_metrics: dict[str, float]
    bandwidth_rows: list[dict[str, Any]]
    coef_summary: list[dict[str, Any]]
    vif: list[dict[str, Any]]
    moran: dict[str, Any]
    warnings: list[str]
    log: list[str]
    runtime: float
    timestamp: str
    geometries: list[Any] = field(default_factory=list)
    feature_ids: list[int] = field(default_factory=list)
    geometry_type: str = "Point"
    crs_authid: str = ""
    n_total: int = 0
    dropped: int = 0
    duplicates: int = 0
    coord_unit: str = "地图单位"
    crs_note: str = ""
    summary_text: str = ""
    charts: dict[str, bytes] = field(default_factory=dict)
    local_vif: Optional[np.ndarray] = None

    @property
    def n(self) -> int:
        return int(len(self.y_obs))

    @property
    def k_predictors(self) -> int:
        """自变量个数（不含截距）。"""
        return len(self.coef_names) - (1 if self.spec.constant else 0)

    @property
    def model_label(self) -> str:
        return self.spec.model_label

    def metric(self, key: str, default: Any = None) -> Any:
        return self.metrics.get(key, default)

    def coefficient_display(self, name: str) -> str:
        return "截距" if name == "Intercept" else name

    def bandwidth_text(self) -> str:
        if self.spec.model_type == "GWR":
            bw = self.bws[0] if self.bws else None
            if bw is None:
                return "—"
            if self.spec.fixed:
                return f"{fmt(bw, 1)} {self.coord_unit}"
            return f"{int(round(bw))} 个邻居"
        finite = [b for b in self.bws if b is not None and np.isfinite(b)]
        if not finite:
            return "—"
        lo, hi = min(finite), max(finite)
        if self.spec.fixed:
            return f"{fmt(lo, 1)}–{fmt(hi, 1)} {self.coord_unit}"
        if abs(hi - lo) < 0.5:
            return f"{int(round(lo))} 个邻居"
        return f"{int(round(lo))}–{int(round(hi))} 个邻居"

    def build_summary_text(self) -> str:
        m = self.metrics
        lines = [
            "MGWR Studio · 模型结果",
            "=" * 46,
            f"模型        {self.model_label}",
            f"空间核      {self.spec.kernel_label}",
            f"带宽准则    {self.spec.criterion}",
            f"因变量      {self.spec.y_name}",
            "自变量      " + ", ".join(self.spec.x_names),
            f"样本        n = {self.n}（原始 {self.n_total}，剔除 {self.dropped}）",
            f"带宽        {self.bandwidth_text()}",
            "",
            f"R²          {fmt(m.get('r2'))}",
            f"调整 R²     {fmt(m.get('adj_r2'))}",
            f"AICc        {fmt(m.get('aicc'))}",
            f"RMSE        {fmt(m.get('rmse'))}",
            f"有效参数    {fmt(m.get('enp'))}",
            "",
            "系数摘要",
            "-" * 46,
        ]
        for row in self.coef_summary:
            lines.append(
                f"{row['display']:<14} 均值 {fmt(row['mean']):>9}  "
                f"标准差 {fmt(row['std']):>8}  "
                f"显著比例 {fmt(row.get('sig_ratio', 0) * 100, 0):>3}%"
            )
        if self.moran.get("i") is not None:
            lines += [
                "",
                f"残差 Moran's I = {fmt(self.moran.get('i'))}，"
                f"p = {fmt(self.moran.get('p'))}（{self.moran.get('label', '')}）",
            ]
        if self.warnings:
            lines += ["", "提示"]
            lines += ["  · " + w for w in self.warnings]
        lines += ["", "由 MGWR Studio 生成 · " + self.timestamp]
        return "\n".join(lines)


def make_result_summary(result: ModelResult) -> str:
    return result.build_summary_text()
