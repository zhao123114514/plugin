"""MGWR Studio 主面板。"""

from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Optional

from qgis.core import (
    Qgis,
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsMessageLog,
    QgsProject,
    QgsSettings,
    QgsUnitTypes,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QSize, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QIcon, QPixmap
from qgis.PyQt.QtWidgets import (
    QAction,
    QCheckBox,
    QComboBox,
    QDockWidget,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..core.data import layer_meta, numeric_fields
from ..core.types import ModelResult, ModelSpec
from .help import show_help
from .styles import Card, CollapsibleSection, MetricCard, Pill, apply_style


GEOM_LABELS = {
    "Point": "点",
    "MultiPoint": "多点",
    "LineString": "线",
    "MultiLineString": "多线",
    "Polygon": "面",
    "MultiPolygon": "多面",
}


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
        return QgsUnitTypes.toString(units) or "地图单位"
    except Exception:
        return "地图单位"


def _layer_icon(layer: QgsVectorLayer) -> QIcon:
    try:
        from qgis.core import QgsIconUtils

        return QgsIconUtils.iconForLayer(layer)
    except Exception:
        return QgsApplication.getThemeIcon("mActionAddVectorLayer.svg")


class MGWRDock(QDockWidget):
    runRequested = pyqtSignal(object)
    cancelRequested = pyqtSignal()
    openResultsRequested = pyqtSignal()

    def __init__(self, iface, plugin, deps: dict, plugin_dir: str, parent=None):
        super().__init__("MGWR Studio", parent)
        self.iface = iface
        self.plugin = plugin
        self.deps = deps or {}
        self.plugin_dir = plugin_dir
        self.settings = QgsSettings()
        self.layer: Optional[QgsVectorLayer] = None
        self.last_result: Optional[ModelResult] = None
        self.last_layer = None
        self._running = False
        self._restoring = False
        self._connected_layer_id: Optional[str] = None
        self._started_at = 0.0
        self._last_message = "准备中…"
        self._elapsed_timer = QTimer(self)
        self._elapsed_timer.setInterval(1000)
        self._elapsed_timer.timeout.connect(self._tick_elapsed)

        self.setObjectName("MGWRStudioDock")
        self.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        self.setMinimumWidth(390)
        self.setMinimumHeight(420)
        self.resize(440, 500)

        self._build_ui()
        self._restore_options()
        self._connect_project()
        self.refresh_layers()
        if not self.deps.get("ok"):
            self.validation.setText(
                "缺少 mgwr 依赖。请点击右上角菜单 → 检查依赖，按提示安装后重启 QGIS。"
            )
            self._set_validation_tone("error")
        else:
            self._update_validation()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("MgwrRoot")
        apply_style(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(9, 9, 9, 9)
        outer.setSpacing(8)

        outer.addWidget(self._build_hero())

        self.main_tabs = QTabWidget()
        self.main_tabs.setDocumentMode(True)
        self.main_tabs.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.main_tabs.addTab(self._page(self._build_data_card()), "① 数据")
        self.main_tabs.addTab(self._page(self._build_model_card()), "② 模型")
        self.main_tabs.addTab(self._page(self._build_recent_card()), "③ 结果")
        self.main_tabs.setCurrentIndex(0)
        self.scroll_content = self.main_tabs
        outer.addWidget(self.main_tabs, 1)

        outer.addWidget(self._build_run_card())
        self.setWidget(root)
        self._on_model_changed()
        self._on_kernel_changed()

    def _page(self, card: QWidget) -> QScrollArea:
        page = QWidget()
        page.setObjectName("MgwrRoot")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(1, 4, 2, 2)
        layout.setSpacing(0)
        layout.addWidget(card)
        layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(page)
        return scroll

    def _build_hero(self) -> QWidget:
        hero = QFrame()
        hero.setObjectName("Hero")
        layout = QHBoxLayout(hero)
        layout.setContentsMargins(10, 7, 8, 7)
        layout.setSpacing(8)

        logo = QLabel()
        icon_path = os.path.join(self.plugin_dir, "resources", "icon.svg")
        pix = QIcon(icon_path).pixmap(QSize(34, 34))
        if pix.isNull():
            pix = QPixmap(34, 34)
            pix.fill(Qt.transparent)
        logo.setPixmap(pix)
        logo.setFixedSize(36, 36)
        layout.addWidget(logo, 0, Qt.AlignVCenter)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(0)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)
        title = QLabel("MGWR Studio")
        title.setObjectName("Title")
        title.setStyleSheet("font-size: 16px;")
        top.addWidget(title)
        self.dep_pill = Pill(
            f"mgwr {self.deps.get('version', '?')}" if self.deps.get("ok") else "依赖缺失",
            "ok" if self.deps.get("ok") else "error",
        )
        self.dep_pill.setToolTip(self.deps.get("detail", ""))
        top.addWidget(self.dep_pill)
        top.addStretch(1)
        text.addLayout(top)
        subtitle = QLabel("多尺度地理加权回归 · QGIS 工作台")
        subtitle.setObjectName("Subtitle")
        text.addWidget(subtitle)
        layout.addLayout(text, 1)

        menu_btn = QToolButton()
        menu_btn.setText("⋯")
        menu_btn.setToolTip("更多操作")
        menu_btn.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(menu_btn)
        help_action = QAction("使用说明", menu)
        help_action.triggered.connect(lambda: show_help(self))
        menu.addAction(help_action)
        dep_action = QAction("检查依赖", menu)
        dep_action.triggered.connect(lambda: self.plugin.check_dependencies(show_message=True))
        menu.addAction(dep_action)
        reset_action = QAction("重置当前变量选择", menu)
        reset_action.triggered.connect(self._reset_selection)
        menu.addAction(reset_action)
        menu.addSeparator()
        about_action = QAction("关于 MGWR Studio", menu)
        about_action.triggered.connect(self._show_about)
        menu.addAction(about_action)
        menu_btn.setMenu(menu)
        layout.addWidget(menu_btn, 0, Qt.AlignTop)
        return hero

    def _build_data_card(self) -> Card:
        card = Card("① 数据", "字段与样本")
        card.body().setContentsMargins(10, 8, 10, 8)
        card.body().setSpacing(4)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(5)
        self.layer_combo = QComboBox()
        self.layer_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.layer_combo.setToolTip("选择用于建模的矢量图层")
        self.layer_combo.currentIndexChanged.connect(self._on_layer_changed)
        row.addWidget(self.layer_combo, 1)
        refresh_btn = QToolButton()
        refresh_btn.setIcon(QgsApplication.getThemeIcon("mActionRefresh.svg"))
        refresh_btn.setToolTip("刷新图层列表")
        refresh_btn.clicked.connect(self.refresh_layers)
        row.addWidget(refresh_btn)
        card.add_layout(row)

        pills = QHBoxLayout()
        pills.setContentsMargins(0, 0, 0, 0)
        pills.setSpacing(5)
        self.count_pill = Pill("—", "muted")
        self.crs_pill = Pill("CRS —", "muted")
        self.geom_pill = Pill("—", "muted")
        self.use_selection_check = QCheckBox("仅选中")
        self.use_selection_check.setEnabled(False)
        self.use_selection_check.setToolTip(
            "先在地图或属性表中选择要素，再勾选此项，只对选中要素建模。"
        )
        self.use_selection_check.toggled.connect(lambda _: self._update_validation())
        pills.addWidget(self.count_pill)
        pills.addWidget(self.crs_pill)
        pills.addWidget(self.geom_pill)
        pills.addStretch(1)
        pills.addWidget(self.use_selection_check)
        card.add_layout(pills)

        y_form = QFormLayout()
        y_form.setContentsMargins(0, 0, 0, 0)
        y_form.setHorizontalSpacing(10)
        y_form.setVerticalSpacing(6)
        self.y_combo = QComboBox()
        self.y_combo.setToolTip("因变量（必须是数值字段）")
        self.y_combo.currentIndexChanged.connect(self._on_y_changed)
        y_form.addRow("因变量", self.y_combo)
        card.add_layout(y_form)

        x_head = QHBoxLayout()
        x_head.setContentsMargins(0, 1, 0, 0)
        x_head.setSpacing(5)
        x_label = QLabel("自变量")
        x_label.setObjectName("SectionTitle")
        x_head.addWidget(x_label)
        self.x_count_label = QLabel("0 个已选")
        self.x_count_label.setObjectName("SectionHint")
        x_head.addWidget(self.x_count_label)
        x_head.addStretch(1)
        all_btn = QToolButton()
        all_btn.setText("全选")
        all_btn.setToolTip("选中所有可用数值字段")
        all_btn.clicked.connect(self._select_all_fields)
        x_head.addWidget(all_btn)
        clear_btn = QToolButton()
        clear_btn.setText("清空")
        clear_btn.setToolTip("取消所有自变量")
        clear_btn.clicked.connect(self._clear_all_fields)
        x_head.addWidget(clear_btn)
        card.add_layout(x_head)

        self.field_filter = QLineEdit()
        self.field_filter.setPlaceholderText("搜索字段…")
        self.field_filter.setClearButtonEnabled(True)
        self.field_filter.textChanged.connect(self._filter_fields)
        card.add_widget(self.field_filter)

        self.x_list = QListWidget()
        self.x_list.setMinimumHeight(70)
        self.x_list.setMaximumHeight(150)
        self.x_list.setAlternatingRowColors(False)
        self.x_list.setToolTip("勾选进入模型的自变量；被选为因变量的字段会自动禁用。")
        self.x_list.itemChanged.connect(lambda _: self._update_validation())
        card.add_widget(self.x_list)

        self.health_label = QLabel("")
        self.health_label.setObjectName("SectionHint")
        self.health_label.setWordWrap(True)
        card.add_widget(self.health_label)
        return card

    def _build_model_card(self) -> Card:
        card = Card("② 模型", "带宽与推断")
        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(7)

        self.model_combo = QComboBox()
        self.model_combo.addItem("MGWR · 多尺度（推荐）", "MGWR")
        self.model_combo.addItem("GWR · 单尺度基准", "GWR")
        self.model_combo.setToolTip(
            "MGWR 为每个系数单独搜索带宽；GWR 所有系数共享一个带宽。"
        )
        self.model_combo.currentIndexChanged.connect(self._on_model_changed)
        form.addRow("模型", self.model_combo)

        self.kernel_combo = QComboBox()
        self.kernel_combo.addItem("自适应 · 双平方（推荐）", ("bisquare", False))
        self.kernel_combo.addItem("自适应 · 高斯", ("gaussian", False))
        self.kernel_combo.addItem("自适应 · 指数", ("exponential", False))
        self.kernel_combo.addItem("固定 · 双平方", ("bisquare", True))
        self.kernel_combo.addItem("固定 · 高斯", ("gaussian", True))
        self.kernel_combo.addItem("固定 · 指数", ("exponential", True))
        self.kernel_combo.currentIndexChanged.connect(self._on_kernel_changed)
        form.addRow("空间核", self.kernel_combo)

        self.criterion_combo = QComboBox()
        for item in ("AICc", "AIC", "BIC", "CV"):
            self.criterion_combo.addItem(item, item)
        self.criterion_combo.setToolTip("带宽选择准则；AICc 为常用默认。")
        self.criterion_combo.currentIndexChanged.connect(lambda _: self._update_validation())
        form.addRow("带宽准则", self.criterion_combo)
        card.add_layout(form)

        self.model_hint = QLabel("")
        self.model_hint.setObjectName("SectionHint")
        self.model_hint.setWordWrap(True)
        card.add_widget(self.model_hint)

        advanced = CollapsibleSection("高级设置", expanded=False)
        self.standardize_check = QCheckBox("标准化自变量（z-score，系数可比）")
        self.standardize_check.setToolTip(
            "只标准化自变量，不改变拟合值与因变量；系数解释为每增加 1 个标准差的影响。"
        )
        advanced.add_widget(self.standardize_check)

        self.constant_check = QCheckBox("包含截距")
        self.constant_check.setChecked(True)
        advanced.add_widget(self.constant_check)

        self.custom_bw_check = QCheckBox("自定义带宽搜索范围")
        self.custom_bw_check.setToolTip("默认由 mgwr 自动确定范围；仅在需要约束搜索时启用。")
        self.custom_bw_check.toggled.connect(self._on_custom_bw_toggled)
        advanced.add_widget(self.custom_bw_check)

        bw_row = QHBoxLayout()
        bw_row.setContentsMargins(0, 0, 0, 0)
        bw_row.setSpacing(6)
        bw_row.addWidget(QLabel("最小"))
        self.bw_min_spin = QDoubleSpinBox()
        self.bw_min_spin.setDecimals(0)
        self.bw_min_spin.setRange(2, 1_000_000)
        self.bw_min_spin.setValue(2)
        self.bw_min_spin.setSpecialValueText("自动")
        self.bw_min_spin.setEnabled(False)
        bw_row.addWidget(self.bw_min_spin, 1)
        bw_row.addWidget(QLabel("最大"))
        self.bw_max_spin = QDoubleSpinBox()
        self.bw_max_spin.setDecimals(0)
        self.bw_max_spin.setRange(0, 1_000_000)
        self.bw_max_spin.setValue(0)
        self.bw_max_spin.setSpecialValueText("自动")
        self.bw_max_spin.setEnabled(False)
        bw_row.addWidget(self.bw_max_spin, 1)
        advanced.add_layout(bw_row)

        perf_row = QHBoxLayout()
        perf_row.setContentsMargins(0, 0, 0, 0)
        perf_row.setSpacing(6)
        perf_row.addWidget(QLabel("并行进程"))
        self.jobs_spin = QSpinBox()
        cpu = os.cpu_count() or 1
        self.jobs_spin.setRange(1, max(1, cpu))
        self.jobs_spin.setValue(1)
        self.jobs_spin.setSuffix(" 个")
        self.jobs_spin.setToolTip("1 最稳定；多进程可加速带宽搜索，但会占用更多 CPU。")
        perf_row.addWidget(self.jobs_spin, 1)
        advanced.add_layout(perf_row)

        self.collinearity_check = QCheckBox("计算局部共线性诊断")
        self.collinearity_check.setChecked(True)
        self.collinearity_check.setToolTip("样本量超过 5000 时自动跳过，以控制耗时。")
        advanced.add_widget(self.collinearity_check)

        self.layer_check = QCheckBox("运行后创建结果图层")
        self.layer_check.setChecked(True)
        self.layer_check.toggled.connect(self._on_layer_check_toggled)
        advanced.add_widget(self.layer_check)

        self.style_check = QCheckBox("自动应用分级配色")
        self.style_check.setChecked(True)
        advanced.add_widget(self.style_check)

        self.open_check = QCheckBox("完成后打开结果中心")
        self.open_check.setChecked(True)
        advanced.add_widget(self.open_check)

        group_row = QHBoxLayout()
        group_row.setContentsMargins(0, 0, 0, 0)
        group_row.setSpacing(6)
        group_row.addWidget(QLabel("结果组名"))
        self.group_edit = QLineEdit("MGWR Studio")
        self.group_edit.setPlaceholderText("MGWR Studio")
        group_row.addWidget(self.group_edit, 1)
        advanced.add_layout(group_row)

        card.add_widget(advanced)
        return card

    def _build_recent_card(self) -> Card:
        card = Card("③ 最近结果", "可重复打开")
        self.recent_empty = QLabel("完成一次建模后，这里会显示模型摘要。")
        self.recent_empty.setObjectName("SectionHint")
        self.recent_empty.setWordWrap(True)
        card.add_widget(self.recent_empty)

        self.recent_body = QWidget()
        body = QVBoxLayout(self.recent_body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(6)
        self.recent_title = QLabel("—")
        self.recent_title.setObjectName("SectionTitle")
        self.recent_title.setWordWrap(True)
        body.addWidget(self.recent_title)
        metrics = QHBoxLayout()
        metrics.setContentsMargins(0, 0, 0, 0)
        metrics.setSpacing(5)
        self.recent_r2 = MetricCard("R²", "—", "")
        self.recent_aicc = MetricCard("AICc", "—", "")
        self.recent_bw = MetricCard("带宽", "—", "")
        metrics.addWidget(self.recent_r2)
        metrics.addWidget(self.recent_aicc)
        metrics.addWidget(self.recent_bw)
        body.addLayout(metrics)
        self.recent_note = QLabel("")
        self.recent_note.setObjectName("SectionHint")
        self.recent_note.setWordWrap(True)
        body.addWidget(self.recent_note)
        self.open_recent_btn = QPushButton("打开结果中心")
        self.open_recent_btn.setObjectName("Primary")
        self.open_recent_btn.clicked.connect(self.openResultsRequested.emit)
        body.addWidget(self.open_recent_btn)
        self.recent_body.setVisible(False)
        card.add_widget(self.recent_body)
        return card

    def _build_run_card(self) -> Card:
        card = Card()
        card.body().setContentsMargins(10, 7, 10, 8)
        self.validation = QLabel("请选择图层与变量。")
        self.validation.setObjectName("Validation")
        self.validation.setWordWrap(True)
        card.add_widget(self.validation)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        card.add_widget(self.progress)

        self.status_label = QLabel("")
        self.status_label.setObjectName("SectionHint")
        self.status_label.setWordWrap(True)
        self.status_label.setVisible(False)
        card.add_widget(self.status_label)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.run_btn = QPushButton("运行模型")
        self.run_btn.setObjectName("Primary")
        self.run_btn.setMinimumHeight(32)
        self.run_btn.setToolTip("Ctrl+Enter")
        self.run_btn.clicked.connect(self._emit_run)
        row.addWidget(self.run_btn, 1)
        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.setObjectName("Danger")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self.cancelRequested.emit)
        row.addWidget(self.cancel_btn)
        card.add_layout(row)
        return card

    # ------------------------------------------------------------- lifecycle
    def _connect_project(self) -> None:
        project = QgsProject.instance()
        project.layersAdded.connect(lambda *_: self.refresh_layers())
        project.layersRemoved.connect(lambda *_: self.refresh_layers())

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if self.layer_combo.count() == 0:
            self.refresh_layers()

    # ---------------------------------------------------------------- layers
    def refresh_layers(self) -> None:
        project = QgsProject.instance()
        current = self.layer_combo.currentData() if self.layer_combo.count() else None
        try:
            active = self.iface.activeLayer() if self.iface else None
            active_id = active.id() if active is not None else None
        except RuntimeError:
            active_id = None

        self.layer_combo.blockSignals(True)
        self.layer_combo.clear()
        layers = [
            layer
            for layer in project.mapLayers().values()
            if isinstance(layer, QgsVectorLayer) and layer.isValid()
        ]
        layers.sort(key=lambda item: item.name().lower())
        if not layers:
            self.layer_combo.addItem("（项目中没有矢量图层）", None)
        else:
            for layer in layers:
                self.layer_combo.addItem(_layer_icon(layer), layer.name(), layer.id())
                idx = self.layer_combo.count() - 1
                self.layer_combo.setItemData(idx, layer.source(), Qt.ToolTipRole)
        self.layer_combo.blockSignals(False)

        target = -1
        if current:
            target = self.layer_combo.findData(current)
        if target < 0 and active_id is not None:
            target = self.layer_combo.findData(active_id)
        if target < 0 and layers:
            target = 0
        if self.layer_combo.count():
            self.layer_combo.setCurrentIndex(max(0, target))
        self._on_layer_changed()

    def _current_layer(self) -> Optional[QgsVectorLayer]:
        layer_id = self.layer_combo.currentData()
        if not layer_id:
            return None
        try:
            layer = QgsProject.instance().mapLayer(layer_id)
            if isinstance(layer, QgsVectorLayer) and layer.isValid():
                return layer
        except RuntimeError:
            return None
        return None

    def set_dependency_status(self, deps: dict) -> None:
        self.deps = deps or {}
        if self.deps.get("ok"):
            self.dep_pill.setText(f"mgwr {self.deps.get('version', '?')}")
            self.dep_pill.set_tone("ok")
        else:
            self.dep_pill.setText("依赖缺失")
            self.dep_pill.set_tone("error")
        self.dep_pill.setToolTip(self.deps.get("detail", ""))
        self._update_validation()

    def _on_layer_changed(self, *_args) -> None:
        layer = self._current_layer()
        if self._connected_layer_id:
            old = QgsProject.instance().mapLayer(self._connected_layer_id)
            if isinstance(old, QgsVectorLayer):
                try:
                    old.selectionChanged.disconnect(self._on_selection_changed)
                except Exception as exc:
                    QgsMessageLog.logMessage(
                        f"断开旧图层选择信号失败：{exc}", "MGWR Studio", Qgis.Warning
                    )
            self._connected_layer_id = None
        self.layer = layer
        if layer is None:
            self._clear_fields()
            self._update_layer_info(None)
            self._update_validation()
            return
        try:
            layer.selectionChanged.connect(self._on_selection_changed)
            self._connected_layer_id = layer.id()
        except Exception as exc:
            QgsMessageLog.logMessage(
                f"连接图层选择信号失败：{exc}", "MGWR Studio", Qgis.Warning
            )
        self._populate_fields(layer)
        self._update_layer_info(layer)
        self._update_validation()

    def _clear_fields(self) -> None:
        self.y_combo.blockSignals(True)
        self.y_combo.clear()
        self.y_combo.addItem("选择因变量…", "")
        self.y_combo.blockSignals(False)
        self.x_list.blockSignals(True)
        self.x_list.clear()
        self.x_list.blockSignals(False)
        self.x_count_label.setText("0 个已选")
        self.health_label.setText("")

    def _populate_fields(self, layer: QgsVectorLayer) -> None:
        self._restoring = True
        fields = numeric_fields(layer)
        names = [f.name() for f in fields]
        config = self._load_layer_config(layer)

        self.y_combo.blockSignals(True)
        self.y_combo.clear()
        self.y_combo.addItem("选择因变量…", "")
        for field in fields:
            self.y_combo.addItem(field.name(), field.name())
        self.y_combo.blockSignals(False)

        self.x_list.blockSignals(True)
        self.x_list.clear()
        for field in fields:
            item = QListWidgetItem(field.name())
            item.setData(Qt.UserRole, field.name())
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Unchecked)
            item.setToolTip(f"{field.name()} · {field.typeName()}")
            self.x_list.addItem(item)
        self.x_list.blockSignals(False)

        y_name = config.get("y") if config else ""
        if y_name not in names:
            y_name = ""
            # 常见因变量命名：自动选中，减少一次点击。
            for candidate in ("y", "Y", "dep", "dependent", "response", "target", "因变量"):
                if candidate in names:
                    y_name = candidate
                    break
        idx = self.y_combo.findData(y_name) if y_name else 0
        self.y_combo.setCurrentIndex(max(0, idx))

        saved_x = config.get("x", []) if config else []
        for i in range(self.x_list.count()):
            item = self.x_list.item(i)
            name = item.data(Qt.UserRole)
            if name in saved_x and name != y_name:
                item.setCheckState(Qt.Checked)
        self._restoring = False

        self._on_y_changed()
        self._filter_fields(self.field_filter.text())
        self._update_counts()

    def _load_layer_config(self, layer: QgsVectorLayer) -> dict:
        if layer is None:
            return {}
        key = self._config_key(layer)
        raw = self.settings.value(key, "")
        if not raw:
            return {}
        try:
            value = json.loads(raw)
            return value if isinstance(value, dict) else {}
        except Exception:
            return {}

    def _save_layer_config(self) -> None:
        if self.layer is None:
            return
        key = self._config_key(self.layer)
        data = {"y": self.y_combo.currentData() or "", "x": self.selected_x()}
        try:
            self.settings.setValue(key, json.dumps(data, ensure_ascii=False))
        except Exception as exc:
            QgsMessageLog.logMessage(
                f"保存变量配置失败：{exc}", "MGWR Studio", Qgis.Warning
            )

    @staticmethod
    def _config_key(layer: QgsVectorLayer) -> str:
        digest = hashlib.sha256(layer.source().encode("utf-8", "ignore")).hexdigest()[:18]
        return f"mgwr_studio/layer_config/{digest}"

    def _update_layer_info(self, layer: Optional[QgsVectorLayer]) -> None:
        if layer is None:
            self.count_pill.setText("—")
            self.crs_pill.setText("CRS —")
            self.geom_pill.setText("—")
            self.count_pill.set_tone("muted")
            self.crs_pill.set_tone("muted")
            self.geom_pill.set_tone("muted")
            self.use_selection_check.setEnabled(False)
            self.use_selection_check.setChecked(False)
            self.use_selection_check.setText("仅选中")
            self.health_label.setText("")
            return

        meta = layer_meta(layer)
        count = meta["feature_count"]
        self.count_pill.setText(f"{count} 要素" if count >= 0 else "要素数未知")
        self.count_pill.set_tone("info")
        crs = layer.crs()
        crs_text = crs.authid() or "未定义"
        self.crs_pill.setText(crs_text)
        self.crs_pill.set_tone("warn" if crs.isGeographic() else "muted")
        self.crs_pill.setToolTip(
            (crs.description() or crs_text)
            + ("\n地理坐标系：将自动投影后计算距离。" if crs.isGeographic() else "")
        )
        geom = meta["geometry"]
        self.geom_pill.setText(GEOM_LABELS.get(geom, geom))
        self.geom_pill.set_tone("muted")

        selected = meta["selected"]
        self.use_selection_check.setEnabled(selected > 0)
        self.use_selection_check.setText(f"仅选中 ({selected})" if selected else "仅选中")
        if selected == 0:
            self.use_selection_check.setChecked(False)
        self.health_label.setText(
            f"几何：{GEOM_LABELS.get(geom, geom)} · 数值字段：{meta['numeric_fields']} 个"
            f" · 当前选择：{selected} 个"
            + (" · 经纬度坐标将自动投影" if crs.isGeographic() else "")
        )

    def _on_selection_changed(self) -> None:
        self._update_layer_info(self.layer)
        self._update_validation()

    # ---------------------------------------------------------------- fields
    def _on_y_changed(self, *_args) -> None:
        if self._restoring:
            return
        y_name = self.y_combo.currentData() or ""
        for i in range(self.x_list.count()):
            item = self.x_list.item(i)
            name = item.data(Qt.UserRole)
            if y_name and name == y_name:
                item.setCheckState(Qt.Unchecked)
                item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
            else:
                item.setFlags(item.flags() | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self._update_counts()
        self._update_validation()

    def _filter_fields(self, text: str) -> None:
        needle = (text or "").strip().lower()
        visible = 0
        for i in range(self.x_list.count()):
            item = self.x_list.item(i)
            match = not needle or needle in str(item.data(Qt.UserRole)).lower()
            item.setHidden(not match)
            if match:
                visible += 1
        if self.x_list.count():
            self.x_count_label.setText(f"{len(self.selected_x())} 个已选 · 显示 {visible}")

    def _select_all_fields(self) -> None:
        self.x_list.blockSignals(True)
        for i in range(self.x_list.count()):
            item = self.x_list.item(i)
            if not item.isHidden() and (item.flags() & Qt.ItemIsEnabled):
                item.setCheckState(Qt.Checked)
        self.x_list.blockSignals(False)
        self._update_counts()
        self._update_validation()

    def _clear_all_fields(self) -> None:
        self.x_list.blockSignals(True)
        for i in range(self.x_list.count()):
            self.x_list.item(i).setCheckState(Qt.Unchecked)
        self.x_list.blockSignals(False)
        self._update_counts()
        self._update_validation()

    def _reset_selection(self) -> None:
        self.y_combo.setCurrentIndex(0)
        self._clear_all_fields()

    def selected_x(self) -> list[str]:
        out = []
        for i in range(self.x_list.count()):
            item = self.x_list.item(i)
            if item.checkState() == Qt.Checked and (item.flags() & Qt.ItemIsEnabled):
                out.append(str(item.data(Qt.UserRole)))
        return out

    def _update_counts(self) -> None:
        names = self.selected_x()
        visible = sum(1 for i in range(self.x_list.count()) if not self.x_list.item(i).isHidden())
        suffix = f" · 显示 {visible}" if self.field_filter.text().strip() else ""
        self.x_count_label.setText(f"{len(names)} 个已选{suffix}")

    # ---------------------------------------------------------------- options
    def _on_model_changed(self, *_args) -> None:
        model = self.model_combo.currentData() or "MGWR"
        if model == "MGWR":
            self.model_hint.setText(
                "每个变量拥有独立带宽，适合识别不同尺度的空间过程；计算较慢。"
            )
        else:
            self.model_hint.setText(
                "所有变量共享一个带宽，速度快，适合作为基准或快速探索。"
            )
        self._update_validation()

    def _kernel_fixed(self) -> bool:
        data = self.kernel_combo.currentData()
        return bool(data[1]) if data else False

    def _on_kernel_changed(self, *_args) -> None:
        fixed = self._kernel_fixed()
        unit = "地图单位"
        if self.layer is not None:
            unit = _unit_label(self.layer.crs())
            if self.layer.crs().isGeographic():
                unit = "米"
        if fixed:
            for spin in (self.bw_min_spin, self.bw_max_spin):
                spin.setDecimals(2)
                spin.setRange(0, 1_000_000_000)
                spin.setSuffix(f" {unit}")
            self.bw_min_spin.setValue(0)
            self.bw_max_spin.setValue(0)
        else:
            for spin in (self.bw_min_spin, self.bw_max_spin):
                spin.setDecimals(0)
                spin.setRange(2, 1_000_000)
                spin.setSuffix(" 邻居")
            self.bw_min_spin.setValue(2)
            self.bw_max_spin.setValue(0)
        self._on_custom_bw_toggled(self.custom_bw_check.isChecked())

    def _on_custom_bw_toggled(self, checked: bool) -> None:
        self.bw_min_spin.setEnabled(checked)
        self.bw_max_spin.setEnabled(checked)

    def _on_layer_check_toggled(self, checked: bool) -> None:
        self.style_check.setEnabled(checked)

    def _restore_options(self) -> None:
        s = self.settings

        def get(key: str, default):
            try:
                value = s.value(f"mgwr_studio/options/{key}", default)
            except Exception:
                return default
            if isinstance(default, bool):
                return str(value).lower() in ("true", "1", "yes")
            if isinstance(default, int):
                try:
                    return int(value)
                except Exception:
                    return default
            return value if value is not None else default

        model = str(get("model", "MGWR"))
        idx = self.model_combo.findData(model)
        if idx >= 0:
            self.model_combo.setCurrentIndex(idx)

        kernel = str(get("kernel", "bisquare"))
        fixed = bool(get("fixed", False))
        for i in range(self.kernel_combo.count()):
            data = self.kernel_combo.itemData(i)
            if data == (kernel, fixed):
                self.kernel_combo.setCurrentIndex(i)
                break

        criterion = str(get("criterion", "AICc"))
        idx = self.criterion_combo.findData(criterion)
        if idx >= 0:
            self.criterion_combo.setCurrentIndex(idx)

        self.standardize_check.setChecked(bool(get("standardize", False)))
        self.constant_check.setChecked(bool(get("constant", True)))
        self.custom_bw_check.setChecked(bool(get("custom_bw", False)))
        self.jobs_spin.setValue(max(1, min(self.jobs_spin.maximum(), int(get("jobs", 1)))))
        self.collinearity_check.setChecked(bool(get("collinearity", True)))
        self.layer_check.setChecked(bool(get("make_layer", True)))
        self.style_check.setChecked(bool(get("style", True)))
        self.open_check.setChecked(bool(get("open_results", True)))
        group = str(get("group", "MGWR Studio"))
        self.group_edit.setText(group or "MGWR Studio")
        self._on_custom_bw_toggled(self.custom_bw_check.isChecked())
        self._on_layer_check_toggled(self.layer_check.isChecked())
        self._on_model_changed()

    def _save_options(self) -> None:
        kernel_data = self.kernel_combo.currentData() or ("bisquare", False)
        options = {
            "model": self.model_combo.currentData() or "MGWR",
            "kernel": kernel_data[0],
            "fixed": bool(kernel_data[1]),
            "criterion": self.criterion_combo.currentData() or "AICc",
            "standardize": self.standardize_check.isChecked(),
            "constant": self.constant_check.isChecked(),
            "custom_bw": self.custom_bw_check.isChecked(),
            "jobs": self.jobs_spin.value(),
            "collinearity": self.collinearity_check.isChecked(),
            "make_layer": self.layer_check.isChecked(),
            "style": self.style_check.isChecked(),
            "open_results": self.open_check.isChecked(),
            "group": self.group_edit.text().strip() or "MGWR Studio",
        }
        for key, value in options.items():
            try:
                self.settings.setValue(f"mgwr_studio/options/{key}", value)
            except Exception as exc:
                QgsMessageLog.logMessage(
                    f"保存选项 {key} 失败：{exc}", "MGWR Studio", Qgis.Warning
                )

    # -------------------------------------------------------------- validation
    def _set_validation_tone(self, tone: str) -> None:
        self.validation.setProperty("tone", tone)
        self.validation.style().unpolish(self.validation)
        self.validation.style().polish(self.validation)

    def _update_validation(self) -> None:
        if self._running:
            return
        if not self.deps.get("ok"):
            self.validation.setText(
                "缺少 mgwr 依赖。请点击右上角菜单 → 检查依赖，按提示安装后重启 QGIS。"
            )
            self._set_validation_tone("error")
            self.run_btn.setEnabled(False)
            return
        layer = self.layer
        if layer is None:
            self.validation.setText("请先加载并选择一个矢量图层。")
            self._set_validation_tone("muted")
            self.run_btn.setEnabled(False)
            return
        y_name = self.y_combo.currentData() or ""
        x_names = self.selected_x()
        if not y_name:
            self.validation.setText("请选择因变量。")
            self._set_validation_tone("warn")
            self.run_btn.setEnabled(False)
            return
        if not x_names:
            self.validation.setText("请至少勾选一个自变量。")
            self._set_validation_tone("warn")
            self.run_btn.setEnabled(False)
            return
        if y_name in x_names:
            self.validation.setText("因变量不能同时作为自变量。")
            self._set_validation_tone("error")
            self.run_btn.setEnabled(False)
            return

        n = len(layer.selectedFeatureIds()) if self.use_selection_check.isChecked() else layer.featureCount()
        k = len(x_names)
        need = 2 * (k + 1) + 2
        if n < 0:
            # 部分提供者返回 -1，无法预知要素数；交给读取阶段做精确校验。
            self.validation.setText(
                f"就绪 · 自变量 {k} 个 · {self.model_combo.currentData()} / "
                f"{self.kernel_combo.currentText()} / {self.criterion_combo.currentData()}"
            )
            self._set_validation_tone("info")
            self.run_btn.setEnabled(True)
            return
        if n < need:
            self.validation.setText(
                f"有效样本不足：当前 {n} 条，至少需要 {need} 条（{k} 个自变量）。"
            )
            self._set_validation_tone("error")
            self.run_btn.setEnabled(False)
            return
        tone = "ok"
        note = "就绪"
        if n < 5 * (k + 1):
            tone = "warn"
            note = "样本相对变量数偏少"
        self.validation.setText(
            f"{note} · n={n}，自变量 {k} 个 · {self.model_combo.currentData()} / "
            f"{self.kernel_combo.currentText()} / {self.criterion_combo.currentData()}"
        )
        self._set_validation_tone(tone)
        self.run_btn.setEnabled(True)

    # --------------------------------------------------------------- running
    def _emit_run(self) -> None:
        if self._running or not self.run_btn.isEnabled():
            return
        spec = self.collect_spec()
        self._save_options()
        self._save_layer_config()
        self.runRequested.emit(spec)

    def collect_spec(self) -> ModelSpec:
        kernel_data = self.kernel_combo.currentData() or ("bisquare", False)
        bw_min = None
        bw_max = None
        if self.custom_bw_check.isChecked():
            bw_min = self.bw_min_spin.value() or None
            bw_max = self.bw_max_spin.value() or None
        layer = self.layer
        selected = len(layer.selectedFeatureIds()) if layer else 0
        total = layer.featureCount() if layer else 0
        unit = _unit_label(layer.crs()) if layer else "地图单位"
        if layer is not None and layer.crs().isGeographic():
            unit = "米"
        return ModelSpec(
            layer_id=layer.id() if layer else "",
            layer_name=layer.name() if layer else "",
            y_name=self.y_combo.currentData() or "",
            x_names=self.selected_x(),
            model_type=self.model_combo.currentData() or "MGWR",
            kernel=kernel_data[0],
            fixed=bool(kernel_data[1]),
            criterion=self.criterion_combo.currentData() or "AICc",
            bw_min=bw_min,
            bw_max=bw_max,
            standardize=self.standardize_check.isChecked(),
            constant=self.constant_check.isChecked(),
            n_jobs=self.jobs_spin.value(),
            use_selection=self.use_selection_check.isChecked(),
            selected_count=selected,
            total_count=total,
            coords_kind="point" if layer and layer.geometryType() == 0 else "centroid",
            crs_note="",
            coord_unit=unit,
            layer_crs_authid=layer.crs().authid() if layer else "",
            output_group=self.group_edit.text().strip() or "MGWR Studio",
            make_layer=self.layer_check.isChecked(),
            auto_style=self.style_check.isChecked() and self.layer_check.isChecked(),
            compute_local_collinearity=self.collinearity_check.isChecked(),
            open_results=self.open_check.isChecked(),
        )

    def set_running(self, running: bool) -> None:
        self._running = running
        self.scroll_content.setEnabled(not running)
        self.cancel_btn.setVisible(running)
        self.cancel_btn.setEnabled(True)
        self.run_btn.setEnabled(not running)
        self.progress.setVisible(running)
        self.status_label.setVisible(running)
        if running:
            self._started_at = time.monotonic()
            self._last_message = "准备数据…"
            self.progress.setRange(0, 0)
            self.status_label.setText("准备数据…")
            self._set_validation_tone("info")
            self.validation.setText("正在运行，请稍候…")
            self._elapsed_timer.start()
        else:
            self._elapsed_timer.stop()
            self.cancel_btn.setVisible(False)
            if self.progress.maximum() == 0:
                self.progress.setRange(0, 100)
            self.run_btn.setEnabled(True)
            self._update_validation()

    def _tick_elapsed(self) -> None:
        if not self._running:
            return
        elapsed = int(max(0, time.monotonic() - self._started_at))
        self.status_label.setText(f"{self._last_message} · {elapsed}s")

    def on_progress(self, value: int, message: str) -> None:
        self._last_message = message or self._last_message
        if value < 0:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 100)
            self.progress.setValue(max(0, min(100, int(value))))
        self._tick_elapsed()

    def on_result(self, result: ModelResult, layer=None) -> None:
        self.last_result = result
        self.last_layer = layer
        self._running = False
        self._elapsed_timer.stop()
        self.scroll_content.setEnabled(True)
        self.cancel_btn.setVisible(False)
        self.cancel_btn.setEnabled(True)
        self.run_btn.setEnabled(True)
        self.progress.setRange(0, 100)
        self.progress.setValue(100)
        QTimer.singleShot(1200, self.progress.hide)
        self.status_label.setVisible(False)
        self._update_validation()

        self.recent_empty.setVisible(False)
        self.recent_body.setVisible(True)
        self.recent_title.setText(
            f"{result.model_label} · {result.spec.y_name} ~ "
            + " + ".join(result.spec.x_names)
        )
        self.recent_r2.set_value(f"{result.metric('r2', float('nan')):.3f}", "局部模型")
        self.recent_aicc.set_value(f"{result.metric('aicc', float('nan')):.1f}", "越小越好")
        self.recent_bw.set_value(result.bandwidth_text(), result.spec.kernel_label)
        note = f"{result.n} 个样本 · 用时 {result.runtime:.1f}s"
        if layer is None and not result.spec.make_layer:
            note += " · 未创建图层"
        self.recent_note.setText(note)

        if result.warnings:
            self.validation.setText("完成，但有 " + str(len(result.warnings)) + " 条提示，详见结果中心。")
            self._set_validation_tone("warn")
        else:
            self.validation.setText(f"完成 · R²={result.metric('r2', float('nan')):.3f} · 结果已就绪。")
            self._set_validation_tone("ok")

    def on_error(self, message: str) -> None:
        self._running = False
        self._elapsed_timer.stop()
        self.scroll_content.setEnabled(True)
        self.cancel_btn.setVisible(False)
        self.run_btn.setEnabled(True)
        self.progress.setVisible(False)
        self.status_label.setVisible(False)
        self.validation.setText(message)
        self._set_validation_tone("error")

    def on_cancelled(self) -> None:
        self.on_error("已取消本次计算。")
        self._set_validation_tone("warn")

    # ------------------------------------------------------------------- misc
    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            "关于 MGWR Studio",
            "<h3>MGWR Studio 1.0.0</h3>"
            "<p>QGIS 中的多尺度地理加权回归工作台。</p>"
            "<p>基于 <b>mgwr</b>、<b>libpysal</b>、<b>spglm</b> 和 <b>matplotlib</b>。</p>"
            "<p>支持 MGWR / GWR、自适应/固定核、AICc/AIC/BIC/CV 带宽搜索、"
            "系数制图、诊断图表与 HTML 报告。</p>"
            "<p style='color:#64748b'>结果为统计探索提供参考，正式研究请报告完整设定与诊断。</p>",
        )
