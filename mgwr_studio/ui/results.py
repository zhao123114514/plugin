"""结果中心窗口：摘要、系数、诊断、图表和导出。"""

from __future__ import annotations

import html
import os
from datetime import datetime

from qgis.core import QgsProject, QgsVectorLayer
from qgis.PyQt.QtCore import QSize, Qt, QUrl
from qgis.PyQt.QtGui import QDesktopServices, QPixmap
from qgis.PyQt.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..core.fields import field_choices
from ..core.report import (
    ensure_charts,
    export_feature_csv,
    write_html_report,
)
from ..core.types import ModelResult, fmt
from .layer_builder import (
    apply_renderer,
    create_result_layer,
    export_layer_gpkg,
    zoom_to_layer,
)
from .styles import Card, Pill, apply_style


class NumericItem(QTableWidgetItem):
    def __init__(self, value, text: str = None, digits: int = 3):
        super().__init__()
        self._value = float(value) if value is not None else float("-inf")
        self.setText(text if text is not None else fmt(value, digits))
        self.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.setData(Qt.UserRole, self._value)

    def __lt__(self, other):
        try:
            return float(self._value) < float(other._value)
        except Exception:
            return super().__lt__(other)


class ChartCard(QFrame):
    def __init__(self, title: str, data: bytes = b"", parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self._pixmap = QPixmap()
        self.setMinimumSize(220, 200)
        self.setMaximumHeight(270)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 10)
        layout.setSpacing(5)
        label = QLabel(title)
        label.setObjectName("SectionTitle")
        layout.addWidget(label)
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignCenter)
        self.image.setMinimumSize(0, 0)
        self.image.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        layout.addWidget(self.image, 1)
        if data:
            self.set_image(data)

    def sizeHint(self):  # noqa: N802
        return QSize(420, 240)

    def minimumSizeHint(self):  # noqa: N802
        return QSize(240, 200)

    def set_image(self, data: bytes) -> None:
        pix = QPixmap()
        if pix.loadFromData(data):
            self._pixmap = pix
            self._rescale()

    def _rescale(self) -> None:
        if self._pixmap.isNull():
            return
        width = max(240, self.image.width())
        height = max(150, self.image.height())
        scaled = self._pixmap.scaled(
            QSize(width, height), Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self.image.setPixmap(scaled)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._rescale()


def _make_table(
    headers: list[str],
    rows: list[list],
    numeric_cols: set[int] = None,
    sortable: bool = True,
) -> QTableWidget:
    numeric_cols = numeric_cols or set()
    table = QTableWidget(len(rows), len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QTableWidget.NoEditTriggers)
    table.setSelectionBehavior(QTableWidget.SelectRows)
    table.setSelectionMode(QTableWidget.SingleSelection)
    table.setAlternatingRowColors(True)
    table.setWordWrap(True)
    table.verticalHeader().setVisible(False)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    table.horizontalHeader().setStretchLastSection(True)
    table.setMinimumWidth(0)
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            if c in numeric_cols and isinstance(value, (int, float)):
                item = NumericItem(value, fmt(value, 3))
            else:
                item = QTableWidgetItem(str(value))
            table.setItem(r, c, item)
    table.setSortingEnabled(bool(sortable))
    table.resizeRowsToContents()
    return table


def _table_tsv(table: QTableWidget) -> str:
    headers = [
        table.horizontalHeaderItem(c).text() if table.horizontalHeaderItem(c) else ""
        for c in range(table.columnCount())
    ]
    lines = ["\t".join(headers)]
    for r in range(table.rowCount()):
        cells = []
        for c in range(table.columnCount()):
            item = table.item(r, c)
            cells.append(item.text() if item else "")
        lines.append("\t".join(cells))
    return "\n".join(lines)


class ResultsDialog(QDialog):
    def __init__(self, iface, result: ModelResult, layer=None, parent=None):
        super().__init__(parent or (iface.mainWindow() if iface else None))
        self.iface = iface
        self.result = result
        self.layer: QgsVectorLayer = layer if isinstance(layer, QgsVectorLayer) else None
        self._coef_table = None
        self._field_map = {}
        self.setWindowTitle("MGWR Studio · 结果中心")
        self.setWindowModality(Qt.NonModal)
        self.setMinimumSize(940, 620)
        # 按屏幕“逻辑尺寸”留出边距；Windows 125% 缩放下逻辑 840 会变成
        # 1050 物理像素，容易超出 960 高的屏幕。
        width, height = 1180, 840
        try:
            screen = QApplication.primaryScreen()
            if screen is not None:
                available = screen.availableGeometry()
                dpr = float(screen.devicePixelRatio() or 1.0)
                # 有些 Windows/Qt 组合下 availableGeometry 返回物理像素，
                # 而 resize 使用逻辑像素，需要按 DPR 换算。
                logical_w = available.width() / dpr
                logical_h = available.height() / dpr
                width = min(width, max(940, int(logical_w * 0.92)))
                height = min(height, max(620, int(logical_h * 0.90)))
        except Exception:
            width, height = 1180, 840
        self.resize(width, height)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAutoFillBackground(True)
        apply_style(self)
        self._build_shell()
        self.set_result(result, layer)

    # ----------------------------------------------------------------- shell
    def _build_shell(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 10)
        outer.setSpacing(9)

        header = QFrame()
        header.setObjectName("Hero")
        h = QVBoxLayout(header)
        h.setContentsMargins(16, 12, 14, 12)
        h.setSpacing(6)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        title_box = QVBoxLayout()
        title_box.setContentsMargins(0, 0, 0, 0)
        title_box.setSpacing(1)
        self.title_label = QLabel("模型结果")
        self.title_label.setObjectName("Title")
        self.subtitle_label = QLabel("")
        self.subtitle_label.setObjectName("Subtitle")
        self.subtitle_label.setWordWrap(True)
        title_box.addWidget(self.title_label)
        title_box.addWidget(self.subtitle_label)
        top.addLayout(title_box, 1)
        self.warn_pill = Pill("", "warn")
        self.warn_pill.setVisible(False)
        top.addWidget(self.warn_pill, 0, Qt.AlignTop)
        h.addLayout(top)

        badges = QHBoxLayout()
        badges.setContentsMargins(0, 2, 0, 0)
        badges.setSpacing(5)
        self.badge_model = Pill("", "info")
        self.badge_kernel = Pill("", "muted")
        self.badge_criterion = Pill("", "muted")
        self.badge_n = Pill("", "muted")
        badges.addWidget(self.badge_model)
        badges.addWidget(self.badge_kernel)
        badges.addWidget(self.badge_criterion)
        badges.addWidget(self.badge_n)
        badges.addStretch(1)
        h.addLayout(badges)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 4, 0, 0)
        actions.setSpacing(6)
        self.layer_btn = QPushButton("建立结果图层")
        self.layer_btn.setObjectName("Primary")
        self.layer_btn.clicked.connect(self._ensure_layer)
        actions.addWidget(self.layer_btn)
        self.attr_btn = QPushButton("属性表")
        self.attr_btn.setObjectName("Ghost")
        self.attr_btn.clicked.connect(self._open_attribute_table)
        actions.addWidget(self.attr_btn)
        self.zoom_btn = QPushButton("缩放")
        self.zoom_btn.setObjectName("Ghost")
        self.zoom_btn.clicked.connect(self._zoom)
        actions.addWidget(self.zoom_btn)
        actions.addSpacing(6)
        actions.addWidget(QLabel("地图字段"))
        self.field_combo = QComboBox()
        self.field_combo.setMinimumWidth(190)
        self.field_combo.currentIndexChanged.connect(self._update_render_enabled)
        actions.addWidget(self.field_combo)
        self.render_btn = QPushButton("渲染")
        self.render_btn.setObjectName("Ghost")
        self.render_btn.clicked.connect(self._render_field)
        actions.addWidget(self.render_btn)
        actions.addStretch(1)
        self.report_btn = QPushButton("导出报告")
        self.report_btn.setObjectName("Ghost")
        self.report_btn.setMinimumWidth(96)
        self.report_btn.clicked.connect(self._export_report)
        actions.addWidget(self.report_btn)
        self.csv_btn = QPushButton("导出 CSV")
        self.csv_btn.setObjectName("Ghost")
        self.csv_btn.setMinimumWidth(96)
        self.csv_btn.clicked.connect(self._export_csv)
        actions.addWidget(self.csv_btn)
        self.gpkg_btn = QPushButton("导出图层")
        self.gpkg_btn.setObjectName("Ghost")
        self.gpkg_btn.setMinimumWidth(96)
        self.gpkg_btn.clicked.connect(self._export_layer)
        actions.addWidget(self.gpkg_btn)
        self.copy_btn = QPushButton("复制摘要")
        self.copy_btn.setObjectName("Ghost")
        self.copy_btn.setMinimumWidth(96)
        self.copy_btn.clicked.connect(self._copy_summary)
        actions.addWidget(self.copy_btn)
        h.addLayout(actions)
        outer.addWidget(header)

        self.kpi_row = QHBoxLayout()
        self.kpi_row.setSpacing(6)
        self.kpi_cards = {}
        for key, label, hint in (
            ("r2", "R²", "解释力"),
            ("adj_r2", "调整 R²", "惩罚复杂度"),
            ("aicc", "AICc", "越小越好"),
            ("rmse", "RMSE", "残差尺度"),
            ("enp", "有效参数", "trace(S)"),
            ("n", "样本量", "参与拟合"),
        ):
            from .styles import MetricCard

            card = MetricCard(label, "—", hint)
            self.kpi_row.addWidget(card, 1)
            self.kpi_cards[key] = card
        outer.addLayout(self.kpi_row)

        self.tabs = QTabWidget()
        outer.addWidget(self.tabs, 1)

        bottom = QHBoxLayout()
        bottom.setContentsMargins(2, 0, 2, 0)
        self.status_label = QLabel("结果已就绪")
        self.status_label.setObjectName("SectionHint")
        bottom.addWidget(self.status_label, 1)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.close)
        bottom.addWidget(close_btn)
        outer.addLayout(bottom)

    # --------------------------------------------------------------- content
    def set_result(self, result: ModelResult, layer=None) -> None:
        is_new = result is not self.result
        self.result = result
        if isinstance(layer, QgsVectorLayer) and layer.isValid():
            self.layer = layer
        elif is_new:
            self.layer = None
        self.title_label.setText(f"{result.spec.y_name} 的空间回归")
        self.subtitle_label.setText(
            f"{result.model_label} · {result.spec.kernel_label} · "
            f"{result.spec.criterion} · 带宽 {result.bandwidth_text()} · "
            f"{result.timestamp}"
        )
        self.badge_model.setText(result.spec.model_type)
        self.badge_kernel.setText(result.spec.kernel_label)
        self.badge_criterion.setText(result.spec.criterion)
        self.badge_n.setText(f"n={result.n}")
        if result.warnings:
            self.warn_pill.setText(f"{len(result.warnings)} 条提示")
            self.warn_pill.setVisible(True)
        else:
            self.warn_pill.setVisible(False)

        for key, card in self.kpi_cards.items():
            value = result.metric(key)
            if key == "n":
                card.set_value(str(result.n), f"剔除 {result.dropped}")
            elif key == "enp":
                card.set_value(fmt(value, 1), "trace(S)")
            elif key == "aicc":
                card.set_value(fmt(value, 1), "越小越好")
            else:
                card.set_value(fmt(value), card.hint.text())

        self._update_map_controls()
        self._populate_tabs()
        self.status_label.setText("结果已就绪 · 可切换地图字段或导出报告")

    def _update_map_controls(self) -> None:
        field_choices_list = field_choices(self.result)
        self._field_map = {label: (name, sym) for name, label, sym in field_choices_list}
        current = self.field_combo.currentText()
        self.field_combo.blockSignals(True)
        self.field_combo.clear()
        for _name, label, _sym in field_choices_list:
            self.field_combo.addItem(label)
        default_index = 0
        for i, (_name, label, _sym) in enumerate(field_choices_list):
            if label.startswith("残差"):
                default_index = i
                break
        if current in self._field_map:
            default_index = max(0, self.field_combo.findText(current))
        self.field_combo.setCurrentIndex(default_index)
        self.field_combo.blockSignals(False)

        has_layer = bool(self.layer and QgsProject.instance().mapLayer(self.layer.id()))
        self.field_combo.setEnabled(has_layer)
        self.render_btn.setEnabled(has_layer)
        self.attr_btn.setEnabled(has_layer)
        self.zoom_btn.setEnabled(has_layer)
        self.layer_btn.setText("定位结果图层" if has_layer else "建立结果图层")

    def _populate_tabs(self) -> None:
        while self.tabs.count():
            widget = self.tabs.widget(0)
            self.tabs.removeTab(0)
            widget.deleteLater()
        self._coef_table = None

        self.tabs.addTab(self._scroll(self._build_overview()), "概览")
        self.tabs.addTab(self._build_coefficients(), "系数")
        self.tabs.addTab(self._scroll(self._build_diagnostics()), "诊断")
        self.tabs.addTab(self._scroll(self._build_charts()), "图表")
        self.tabs.addTab(self._build_log(), "日志")

    def _scroll(self, widget: QWidget) -> QScrollArea:
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setWidget(widget)
        return area

    def _build_overview(self) -> QWidget:
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(2, 6, 2, 2)
        layout.setSpacing(9)

        left = Card("模型设定", "可复现")
        left.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        rows = [
            ["模型", self.result.model_label],
            ["空间核", self.result.spec.kernel_label],
            ["带宽准则", self.result.spec.criterion],
            ["带宽", self.result.bandwidth_text()],
            ["因变量", self.result.spec.y_name],
            ["自变量", "、".join(self.result.spec.x_names)],
            ["截距", "包含" if self.result.spec.constant else "不包含"],
            ["标准化", "是" if self.result.spec.standardize else "否"],
            ["坐标", self.result.crs_note or "—"],
            ["运行时间", f"{self.result.runtime:.1f} 秒"],
        ]
        model_table = _make_table(["项目", "设定"], rows, sortable=False)
        model_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        left.add_widget(model_table)
        layout.addWidget(left, 1)

        right = Card("带宽与有效参数", "变量尺度")
        right.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        bw_rows = []
        for row in self.result.bandwidth_rows:
            bw_rows.append(
                [
                    row["display"],
                    row["bandwidth"],
                    row["enp_j"] if row.get("enp_j") is not None else "—",
                    row["adj_t"],
                ]
            )
        bw_table = _make_table(
            ["变量", "带宽", "ENP_j", "校正 t"],
            bw_rows,
            numeric_cols={1, 2, 3},
            sortable=False,
        )
        bw_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        right.add_widget(bw_table)
        note = QLabel(
            "自适应核的带宽单位为邻居数；固定核为地图距离。"
            "MGWR 为每个系数单独搜索带宽，GWR 共用一个带宽。"
        )
        note.setObjectName("SectionHint")
        note.setWordWrap(True)
        right.add_widget(note)
        layout.addWidget(right, 1)
        return page

    def _build_coefficients(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 6, 2, 2)
        layout.setSpacing(6)
        bar = QHBoxLayout()
        title = QLabel("局部系数摘要")
        title.setObjectName("SectionTitle")
        bar.addWidget(title)
        bar.addStretch(1)
        copy_btn = QPushButton("复制表")
        copy_btn.setObjectName("Ghost")
        copy_btn.clicked.connect(lambda: self._copy_table(self._coef_table))
        bar.addWidget(copy_btn)
        layout.addLayout(bar)
        rows = []
        for row in self.result.coef_summary:
            rows.append(
                [
                    row["display"],
                    row["mean"],
                    row["std"],
                    row["min"],
                    row["median"],
                    row["max"],
                    row["bandwidth"],
                    f"{row['sig_ratio'] * 100:.0f}%" if row.get("sig_ratio") == row.get("sig_ratio") else "—",
                ]
            )
        table = _make_table(
            ["变量", "均值", "标准差", "最小值", "中位数", "最大值", "带宽", "显著比例"],
            rows,
            numeric_cols={1, 2, 3, 4, 5, 6},
            sortable=False,
        )
        self._coef_table = table
        layout.addWidget(table, 1)
        note = QLabel(
            "显著比例按各变量的校正 t 临界值计算；MGWR 使用变量级校正，"
            "GWR 使用全局校正。系数地图可在上方“地图字段”中逐项切换。"
        )
        note.setObjectName("SectionHint")
        note.setWordWrap(True)
        layout.addWidget(note)
        return page

    def _build_diagnostics(self) -> QWidget:
        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        browser.setHtml(self._diagnostics_html())
        browser.setMinimumHeight(300)
        return browser

    def _diagnostics_html(self) -> str:
        r = self.result
        m = r.metrics
        g = r.global_metrics

        def esc(value, digits=3):
            return html.escape(fmt(value, digits))

        rows = [
            ("R²", g.get("r2"), m.get("r2")),
            ("调整 R²", g.get("adj_r2"), m.get("adj_r2")),
            ("AICc", g.get("aicc"), m.get("aicc")),
            ("RMSE", g.get("rmse"), m.get("rmse")),
        ]
        compare = "".join(
            f"<tr><td>{name}</td><td align='right'>{esc(gl, 3)}</td>"
            f"<td align='right'>{esc(loc, 3)}</td></tr>"
            for name, gl, loc in rows
        )
        vif_rows = "".join(
            f"<tr><td>{html.escape(str(v['name']))}</td>"
            f"<td align='right'>{esc(v['vif'], 2)}</td></tr>"
            for v in r.vif
        )
        local_rows = []
        if r.local_vif is not None:
            import numpy as np

            local_rows.append(
                ("局部 VIF 中位数 / 最大值", f"{np.nanmedian(r.local_vif):.2f} / {np.nanmax(r.local_vif):.2f}")
            )
        if r.local_cn is not None:
            import numpy as np

            local_rows.append(
                ("局部条件数中位数 / 最大值", f"{np.nanmedian(r.local_cn):.2f} / {np.nanmax(r.local_cn):.2f}")
            )
        if r.max_vdp is not None:
            import numpy as np

            local_rows.append(
                ("最大方差分解比例中位数 / 最大值", f"{np.nanmedian(r.max_vdp):.3f} / {np.nanmax(r.max_vdp):.3f}")
            )
        local_html = "".join(
            f"<tr><td>{html.escape(k)}</td><td align='right'>{html.escape(v)}</td></tr>"
            for k, v in local_rows
        ) or "<tr><td colspan='2'>本次未计算局部共线性。</td></tr>"
        moran = r.moran or {}
        moran_text = (
            f"Moran's I = <b>{esc(moran.get('i'), 3)}</b>，p = {esc(moran.get('p'), 3)}；"
            f"{html.escape(str(moran.get('label', '—')))}。"
            if moran.get("i") is not None
            else "未计算残差空间自相关。"
        )
        warnings = "".join(f"<li>{html.escape(w)}</li>" for w in r.warnings) or "<li>无额外提示。</li>"
        return f"""
        <h2 style="margin:4px 0 8px;">模型诊断</h2>
        <p style="color:#64748b;">对比全局 OLS 与局部模型，并检查共线性和残差空间结构。</p>
        <h3>全局 OLS 对比</h3>
        <table width="70%" cellspacing="0" cellpadding="5">
          <tr style="background:#f1f5f9;">
            <th align="left">指标</th>
            <th align="right">全局 OLS</th>
            <th align="right">局部模型</th>
          </tr>
          {compare}
        </table>
        <h3>全局 VIF</h3>
        <table width="55%" cellspacing="0" cellpadding="5">
          <tr style="background:#f1f5f9;"><th align="left">变量</th><th align="right">VIF</th></tr>
          {vif_rows}
        </table>
        <h3>局部共线性</h3>
        <table width="70%" cellspacing="0" cellpadding="5">{local_html}</table>
        <h3>残差空间自相关</h3>
        <p>{moran_text}</p>
        <h3>数据与解释提示</h3>
        <ul>{warnings}</ul>
        <p style="color:#64748b;font-size:11px;">
          MGWR 的推断使用变量级校正 t 临界值；GWR 使用全局校正。AICc 可用于模型比较，
          但不应跨不同样本或不同因变量直接比较。
        </p>
        """

    def _build_charts(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 6, 2, 2)
        layout.setSpacing(6)
        bar = QHBoxLayout()
        title = QLabel("结果图表")
        title.setObjectName("SectionTitle")
        bar.addWidget(title)
        bar.addStretch(1)
        hint = QLabel("图表由 matplotlib 生成，可随 HTML 报告一起归档")
        hint.setObjectName("SectionHint")
        bar.addWidget(hint)
        layout.addLayout(bar)

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            charts = ensure_charts(self.result)
        finally:
            QApplication.restoreOverrideCursor()

        grid = QGridLayout()
        grid.setSpacing(8)
        items = [
            ("fit", "观测值 vs 拟合值"),
            ("resid", "残差分布"),
            ("coef", "局部系数分布"),
            ("bandwidth", "变量带宽"),
        ]
        for idx, (key, title_text) in enumerate(items):
            data = charts.get(key, b"")
            card = ChartCard(title_text, data)
            grid.addWidget(card, idx // 2, idx % 2)
        layout.addLayout(grid, 1)
        return page

    def _build_log(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 6, 2, 2)
        layout.setSpacing(6)
        title = QLabel("计算日志")
        title.setObjectName("SectionTitle")
        layout.addWidget(title)
        log = QPlainTextEdit()
        log.setReadOnly(True)
        lines = list(self.result.log)
        if not lines:
            lines = ["（没有记录日志）"]
        lines += [
            "",
            "— 元数据 —",
            f"模型: {self.result.model_label}",
            f"核: {self.result.spec.kernel_label}",
            f"准则: {self.result.spec.criterion}",
            f"时间: {self.result.timestamp}",
            f"运行时: {self.result.runtime:.2f}s",
            f"坐标: {self.result.crs_note}",
        ]
        log.setPlainText("\n".join(lines))
        layout.addWidget(log, 1)
        return page

    # --------------------------------------------------------------- actions
    def _current_field(self):
        label = self.field_combo.currentText()
        return self._field_map.get(label)

    def _update_render_enabled(self, *_args) -> None:
        self.render_btn.setEnabled(
            bool(self.layer and QgsProject.instance().mapLayer(self.layer.id()))
        )

    def _ensure_layer(self) -> None:
        if self.layer and QgsProject.instance().mapLayer(self.layer.id()):
            zoom_to_layer(self.iface, self.layer)
            self.status_label.setText("已定位到结果图层。")
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.layer = create_result_layer(self.result)
        except Exception as exc:
            QMessageBox.critical(self, "创建图层失败", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self._update_map_controls()
        self.status_label.setText("结果图层已创建，并加入“MGWR Studio”组。")

    def _open_attribute_table(self) -> None:
        if not self.layer or not QgsProject.instance().mapLayer(self.layer.id()):
            return
        try:
            self.iface.openAttributeTable(self.layer)
        except Exception as exc:
            QMessageBox.warning(self, "无法打开属性表", str(exc))

    def _zoom(self) -> None:
        if self.layer:
            zoom_to_layer(self.iface, self.layer)

    def _render_field(self) -> None:
        if not self.layer or not QgsProject.instance().mapLayer(self.layer.id()):
            return
        field = self._current_field()
        if not field:
            return
        name, symmetric = field
        apply_renderer(self.layer, name, symmetric=symmetric)
        self.status_label.setText(f"已渲染字段：{self.field_combo.currentText()}")

    def _copy_summary(self) -> None:
        QApplication.clipboard().setText(self.result.summary_text or self.result.build_summary_text())
        self.status_label.setText("模型摘要已复制到剪贴板。")

    def _copy_table(self, table) -> None:
        if table is None:
            return
        QApplication.clipboard().setText(_table_tsv(table))
        self.status_label.setText("表格已复制到剪贴板。")

    def _default_dir(self) -> str:
        from qgis.core import QgsApplication

        docs = QgsApplication.qgisSettingsDirPath()
        # 优先用户文档目录，失败时退回 QGIS 配置目录。
        try:
            from qgis.PyQt.QtCore import QStandardPaths

            path = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
            if path:
                return path
        except Exception:
            return docs
        return docs

    def _export_report(self) -> None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        default = os.path.join(
            self._default_dir(),
            f"MGWR_报告_{self.result.spec.y_name}_{stamp}.html",
        )
        path, _ = QFileDialog.getSaveFileName(self, "保存 HTML 报告", default, "HTML (*.html)")
        if not path:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            write_html_report(self.result, path)
        except Exception as exc:
            QMessageBox.critical(self, "导出报告失败", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.status_label.setText(f"报告已保存：{path}")
        if self.iface:
            try:
                self.iface.messageBar().pushSuccess("MGWR Studio", "HTML 报告已保存。")
            except Exception:
                self.status_label.setText(f"报告已保存（消息栏不可用）：{path}")
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _export_layer(self) -> None:
        if not self.layer or not QgsProject.instance().mapLayer(self.layer.id()):
            QMessageBox.information(self, "导出图层", "请先建立结果图层。")
            return
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        default = os.path.join(
            self._default_dir(),
            f"MGWR_结果图层_{self.result.spec.y_name}_{stamp}.gpkg",
        )
        path, _ = QFileDialog.getSaveFileName(
            self,
            "导出结果图层",
            default,
            "GeoPackage (*.gpkg)",
        )
        if not path:
            return
        if not path.lower().endswith(".gpkg"):
            path += ".gpkg"
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            export_layer_gpkg(self.layer, path)
        except Exception as exc:
            QMessageBox.critical(self, "导出图层失败", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.status_label.setText(f"结果图层已保存：{path}")
        if self.iface:
            try:
                self.iface.messageBar().pushSuccess("MGWR Studio", "结果图层已保存为 GeoPackage。")
            except Exception:
                self.status_label.setText(f"结果图层已保存（消息栏不可用）：{path}")

    def _export_csv(self) -> None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        default = os.path.join(
            self._default_dir(),
            f"MGWR_逐要素结果_{self.result.spec.y_name}_{stamp}.csv",
        )
        path, _ = QFileDialog.getSaveFileName(self, "保存逐要素 CSV", default, "CSV (*.csv)")
        if not path:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            export_feature_csv(self.result, path)
        except Exception as exc:
            QMessageBox.critical(self, "导出 CSV 失败", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.status_label.setText(f"CSV 已保存：{path}")
        if self.iface:
            try:
                self.iface.messageBar().pushSuccess("MGWR Studio", "逐要素 CSV 已保存。")
            except Exception:
                self.status_label.setText(f"CSV 已保存（消息栏不可用）：{path}")
