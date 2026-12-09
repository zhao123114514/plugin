"""把模型结果写成 QGIS 内存图层，并应用分级配色。"""

from __future__ import annotations

from datetime import datetime

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsField,
    QgsGraduatedSymbolRenderer,
    QgsMessageLog,
    QgsProject,
    QgsStyle,
    QgsSymbol,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QVariant

from ..core.fields import field_choices, field_specs, field_value
from ..core.types import ModelResult


def _field_type(spec: dict):
    if spec["kind"] == "int":
        return QVariant.Int, "integer", 18, 0
    return QVariant.Double, "double", 20, 6


def _layer_name(result: ModelResult) -> str:
    stamp = datetime.now().strftime("%H:%M")
    variables = " + ".join(result.spec.x_names)
    if len(variables) > 60:
        variables = variables[:57] + "…"
    return f"{result.spec.model_type} · {result.spec.y_name} ~ {variables} · {stamp}"


def create_result_layer(result: ModelResult) -> QgsVectorLayer:
    """创建结果内存图层并加入项目；返回图层。"""
    if not result.geometries or not result.feature_ids:
        raise ValueError("结果中没有可用的几何或要素 ID。")

    crs = QgsCoordinateReferenceSystem(result.crs_authid)
    if not crs.isValid():
        crs = QgsProject.instance().crs()
    geom = result.geometry_type or "Point"
    # 只保留二维基础类型，避免 WKB 的 Z/M 标志导致 memory provider 拒绝。
    try:
        from qgis.core import QgsWkbTypes as Wkb

        geom = Wkb.displayString(Wkb.flatType(Wkb.parseType(geom))) or "Point"
    except Exception:
        geom = "Point"

    uri = f"memory?geometry={geom}&crs={crs.authid() or 'EPSG:4326'}"
    layer = QgsVectorLayer(uri, _layer_name(result), "memory")
    if not layer.isValid():
        # 某些版本对 CRS 字符串更挑剔，退回项目 CRS。
        uri = f"memory?geometry={geom}&crs={QgsProject.instance().crs().authid() or 'EPSG:4326'}"
        layer = QgsVectorLayer(uri, _layer_name(result), "memory")
    if not layer.isValid():
        raise ValueError("无法创建结果内存图层。")

    specs = field_specs(result)
    fields = []
    for spec in specs:
        qtype, type_name, length, precision = _field_type(spec)
        fld = QgsField(spec["name"], qtype, type_name, length, precision)
        fld.setAlias(spec["alias"])
        fields.append(fld)
    provider = layer.dataProvider()
    provider.addAttributes(fields)
    layer.updateFields()

    qfeatures: list[QgsFeature] = []
    for i in range(result.n):
        feat = QgsFeature(layer.fields())
        feat.setAttributes([field_value(spec, i) for spec in specs])
        geom_obj = result.geometries[i]
        if geom_obj is not None:
            feat.setGeometry(geom_obj)
        qfeatures.append(feat)
        if len(qfeatures) >= 500:
            provider.addFeatures(qfeatures)
            qfeatures = []
    if qfeatures:
        provider.addFeatures(qfeatures)

    layer.updateExtents()
    layer.setCustomProperty("mgwr_studio/result", True)
    layer.setCustomProperty("mgwr_studio/model_type", result.spec.model_type)
    layer.setCustomProperty("mgwr_studio/y", result.spec.y_name)

    project = QgsProject.instance()
    project.addMapLayer(layer, False)
    root = project.layerTreeRoot()
    group = root.findGroup(result.spec.output_group)
    if group is None:
        group = root.insertGroup(0, result.spec.output_group)
    group.addLayer(layer)

    if result.spec.auto_style:
        choices = field_choices(result)
        default = choices[0][0] if choices else "resid"
        symmetric = choices[0][2] if choices else True
        apply_renderer(layer, default, symmetric=symmetric)
    return layer


def apply_renderer(
    layer: QgsVectorLayer,
    field_name: str,
    symmetric: bool = False,
    classes: int = 7,
) -> None:
    """为结果图层应用分级配色；失败时保留原样式。"""
    if layer is None or not layer.isValid():
        return
    if layer.fields().indexFromName(field_name) < 0:
        return
    try:
        symbol = QgsSymbol.defaultSymbol(layer.geometryType())
        if hasattr(symbol, "setSize"):
            symbol.setSize(2.6)
        ramp_name = "RdBu" if symmetric else "YlGnBu"
        ramp = QgsStyle.defaultStyle().colorRamp(ramp_name)
        renderer = QgsGraduatedSymbolRenderer.createRenderer(
            layer,
            field_name,
            classes,
            QgsGraduatedSymbolRenderer.Jenks,
            symbol,
            ramp,
            useSymmetricMode=symmetric,
            symmetryPoint=0.0,
            astride=symmetric,
        )
        if renderer is not None:
            layer.setRenderer(renderer)
            layer.triggerRepaint()
    except Exception as exc:
        # 样式不是关键路径，失败时不影响结果图层本身。
        QgsMessageLog.logMessage(
            f"应用分级配色失败：{exc}", "MGWR Studio", Qgis.Warning
        )


def export_layer_gpkg(layer: QgsVectorLayer, path: str) -> str:
    """把结果内存图层写成 GeoPackage，便于保存和分享。"""
    from qgis.core import QgsVectorFileWriter

    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = "GPKG"
    options.layerName = layer.name()
    options.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteFile
    result = QgsVectorFileWriter.writeAsVectorFormatV3(
        layer,
        path,
        QgsProject.instance().transformContext(),
        options,
    )
    error_code = result[0]
    error_message = result[3] if len(result) > 3 else ""
    if error_code != QgsVectorFileWriter.NoError:
        raise ValueError(error_message or f"写入 GeoPackage 失败（代码 {error_code}）")
    return path


def zoom_to_layer(iface, layer: QgsVectorLayer) -> None:
    if layer is None or not layer.isValid():
        return
    try:
        iface.mapCanvas().setExtent(layer.extent())
        iface.mapCanvas().refresh()
    except Exception as exc:
        QgsMessageLog.logMessage(
            f"缩放结果图层失败：{exc}", "MGWR Studio", Qgis.Warning
        )
