"""QGIS 图层读取、清洗与数据体检。"""

from __future__ import annotations

import math
from typing import Callable, Optional

import numpy as np
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
    QgsFeatureRequest,
    QgsField,
    QgsProject,
    QgsUnitTypes,
    QgsVectorLayer,
    QgsWkbTypes,
)

from .errors import DataError
from .types import PreparedData


ProgressCallback = Callable[[int, int], None]
CancelCallback = Callable[[], bool]


def numeric_fields(layer: QgsVectorLayer) -> list[QgsField]:
    """返回图层中的数值字段，保持字段顺序。"""
    fields: list[QgsField] = []
    for field in layer.fields():
        try:
            is_numeric = field.isNumeric()
        except Exception:
            is_numeric = False
        if is_numeric:
            fields.append(field)
    return fields


def field_index(layer: QgsVectorLayer, name: str) -> int:
    idx = layer.fields().indexFromName(name)
    if idx < 0:
        raise DataError(f"字段“{name}”不存在，图层可能已被修改。")
    return idx


def _clean_float(value) -> Optional[float]:
    if value is None:
        return None
    try:
        if hasattr(value, "isNull") and value.isNull():
            return None
    except Exception:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(result):
        return None
    return result


def _geometry_type_name(layer: QgsVectorLayer) -> str:
    try:
        flat = QgsWkbTypes.flatType(layer.wkbType())
        name = QgsWkbTypes.displayString(flat)
        if name:
            return name
    except Exception:
        return "Point"
    return "Point"


def _unit_label(crs: QgsCoordinateReferenceSystem) -> str:
    try:
        units = crs.mapUnits()
        if units == QgsUnitTypes.DistanceMeters:
            return "米"
        if units == QgsUnitTypes.DistanceFeet:
            return "英尺"
        if units == QgsUnitTypes.DistanceDegrees:
            return "度"
        if units == QgsUnitTypes.DistanceKilometers:
            return "千米"
        text = QgsUnitTypes.toString(units)
        return text or "地图单位"
    except Exception:
        return "地图单位"


def _local_aeqd(lon: float, lat: float) -> QgsCoordinateReferenceSystem:
    """以数据中心为原点建立本地等距投影，避免用经纬度直接算距离。"""
    proj = (
        f"+proj=aeqd +lat_0={lat:.8f} +lon_0={lon:.8f} "
        "+datum=WGS84 +units=m +no_defs"
    )
    for factory in ("fromProj", "createFromProj"):
        crs = None
        try:
            method = getattr(QgsCoordinateReferenceSystem, factory)
            crs = method(proj)
        except Exception:
            crs = None
        if crs is not None and crs.isValid():
            return crs
    # 极端情况下退回 UTM；跨 6° 带的数据仍比直接用经纬度可靠。
    zone = int((lon + 180.0) // 6.0) + 1
    epsg = (32600 if lat >= 0 else 32700) + max(1, min(zone, 60))
    return QgsCoordinateReferenceSystem(f"EPSG:{epsg}")


def _vif(values: np.ndarray) -> list[float]:
    """计算各自变量的方差膨胀因子（含截距）。"""
    n, k = values.shape
    if k <= 1:
        return [1.0]
    design = np.column_stack([np.ones(n), values])
    out: list[float] = []
    for j in range(k):
        y = design[:, j + 1]
        others = np.delete(design, j + 1, axis=1)
        try:
            beta, *_ = np.linalg.lstsq(others, y, rcond=None)
            fitted = others @ beta
            ss_res = float(np.sum((y - fitted) ** 2))
            ss_tot = float(np.sum((y - y.mean()) ** 2))
            r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0
            vif = 1.0 / max(1e-12, 1.0 - r2)
        except Exception:
            vif = float("inf")
        out.append(vif)
    return out


def layer_meta(layer: QgsVectorLayer) -> dict:
    """轻量图层信息，用于界面徽标。"""
    meta = {
        "name": layer.name(),
        "id": layer.id(),
        "feature_count": layer.featureCount(),
        "geometry": _geometry_type_name(layer),
        "crs": layer.crs().authid() or layer.crs().description() or "未定义",
        "crs_description": layer.crs().description(),
        "numeric_fields": len(numeric_fields(layer)),
        "selected": len(layer.selectedFeatureIds()),
    }
    return meta


def prepare_data(
    layer: QgsVectorLayer,
    y_name: str,
    x_names: list[str],
    use_selection: bool = False,
    progress: Optional[ProgressCallback] = None,
    cancel: Optional[CancelCallback] = None,
) -> PreparedData:
    """读取图层、执行 listwise 清洗，并计算空间坐标。

    所有 QGIS 数据访问都在主线程完成；返回的坐标/矩阵随后交给独立计算进程。
    """
    if layer is None or not layer.isValid():
        raise DataError("请选择一个有效的矢量图层。")
    if not y_name:
        raise DataError("请选择因变量。")
    if not x_names:
        raise DataError("请至少选择一个自变量。")
    if y_name in x_names:
        raise DataError("因变量不能同时作为自变量。")

    field_names = [f.name() for f in layer.fields()]
    missing = [name for name in [y_name, *x_names] if name not in field_names]
    if missing:
        raise DataError("字段不存在：" + "、".join(missing))

    y_idx = field_index(layer, y_name)
    x_idx = [field_index(layer, name) for name in x_names]

    total = int(layer.featureCount())
    if total < 0:
        total = 0

    fids = layer.selectedFeatureIds() if use_selection else []
    if use_selection and not fids:
        raise DataError("当前图层没有选中要素；请先在地图或属性表中选择。")

    request = QgsFeatureRequest()
    if use_selection:
        request.setFilterFids(fids)

    ys: list[float] = []
    xs: list[list[float]] = []
    raws: list[object] = []  # QgsPointXY in source CRS
    kept_fids: list[int] = []
    geoms: list[object] = []
    dropped = 0
    seen = 0
    step = max(1, min(500, total // 50 if total else 1))

    for feature in layer.getFeatures(request):
        if cancel and cancel():
            raise DataError("已取消数据读取。")
        seen += 1
        if progress and (seen == 1 or seen % step == 0):
            progress(seen, total or seen)
        geom = feature.geometry()
        if geom is None or geom.isEmpty():
            dropped += 1
            continue
        y_value = _clean_float(feature[y_idx])
        x_values = [_clean_float(feature[i]) for i in x_idx]
        if y_value is None or any(v is None for v in x_values):
            dropped += 1
            continue
        try:
            centroid = geom.centroid().asPoint()
        except Exception:
            dropped += 1
            continue
        ys.append(y_value)
        xs.append([float(v) for v in x_values])
        raws.append(centroid)
        kept_fids.append(int(feature.id()))
        geoms.append(geom)

    if progress:
        progress(total or seen, total or seen)

    n = len(ys)
    k = len(x_names)
    if n == 0:
        raise DataError("清洗后没有可用样本：请检查字段空值、几何有效性或选择范围。")
    if n < 2 * (k + 1) + 2:
        raise DataError(
            f"有效样本仅 {n} 条，而自变量有 {k} 个；至少需要 {2 * (k + 1) + 2} 条样本。"
        )

    y = np.asarray(ys, dtype=float)
    X = np.asarray(xs, dtype=float)
    raw_coords = np.asarray([[p.x(), p.y()] for p in raws], dtype=float)

    src_crs = layer.crs()
    if not src_crs.isValid():
        raise DataError("图层坐标系无效，无法计算空间距离。")

    coord_unit = _unit_label(src_crs)
    crs_note = "使用图层投影坐标进行距离计算。"
    coords = raw_coords
    if src_crs.isGeographic():
        center = raw_coords.mean(axis=0)
        dest_crs = _local_aeqd(float(center[0]), float(center[1]))
        if not dest_crs.isValid():
            raise DataError("无法为地理坐标系图层建立本地投影。")
        try:
            transform = QgsCoordinateTransform(src_crs, dest_crs, QgsProject.instance())
        except Exception as exc:
            raise DataError(f"无法建立坐标转换：{exc}") from exc
        projected = np.empty_like(raw_coords)
        for i, p in enumerate(raws):
            try:
                qp = transform.transform(p)
                projected[i, 0] = qp.x()
                projected[i, 1] = qp.y()
            except QgsCsException as exc:
                raise DataError(f"第 {i + 1} 个样本坐标转换失败：{exc}") from exc
        coords = projected
        coord_unit = "米"
        crs_note = (
            "图层为地理坐标系，已自动投影到以数据中心为原点的本地等距投影"
            "（AEQD，米）计算空间权重；输出几何仍保持原坐标系。"
        )

    unique_coords = len(np.unique(np.round(coords, 8), axis=0))
    duplicates = n - unique_coords

    # 设计矩阵秩检查：完全共线时 mgwr 的估计没有意义。
    design = np.column_stack([np.ones(n), X])
    rank = int(np.linalg.matrix_rank(design))
    rank_deficient = rank < design.shape[1]
    if rank_deficient:
        raise DataError(
            "设计矩阵存在完全共线性（矩阵秩不足），请删除冗余变量或合并变量。"
        )

    vif_values = _vif(X)
    warnings: list[str] = []
    if dropped:
        warnings.append(f"剔除 {dropped} 条含空值、非数值或空几何的记录。")
    if duplicates:
        warnings.append(
            f"存在 {duplicates} 个重复坐标；这会让局部估计不稳定，建议先聚合或加微小抖动。"
        )
    if _geometry_type_name(layer) not in ("Point", "MultiPoint"):
        warnings.append("非点图层使用几何质心作为回归位置，请在报告中说明。")
    if src_crs.isGeographic():
        warnings.append(crs_note)
    high_vif = [
        f"{name} (VIF={v:.1f})"
        for name, v in zip(x_names, vif_values)
        if np.isfinite(v) and v > 10
    ]
    if high_vif:
        warnings.append("存在较高共线性：" + "、".join(high_vif) + "。系数解释需谨慎。")
    if n < 5 * (k + 1):
        warnings.append(
            f"样本量 n={n} 相对变量数偏少，带宽搜索和局部推断可能不稳定。"
        )

    return PreparedData(
        feature_ids=kept_fids,
        geometries=geoms,
        coords=coords,
        y=y,
        X=X,
        x_names=list(x_names),
        y_name=y_name,
        layer_name=layer.name(),
        layer_id=layer.id(),
        n_total=total if total else seen,
        dropped=dropped,
        duplicates=duplicates,
        vif=vif_values,
        vif_names=list(x_names),
        rank=rank,
        rank_deficient=rank_deficient,
        coords_kind="point" if _geometry_type_name(layer) in ("Point", "MultiPoint") else "centroid",
        crs_note=crs_note,
        coord_unit=coord_unit,
        layer_crs_authid=src_crs.authid(),
        geometry_type=_geometry_type_name(layer),
        warnings=warnings,
    )
