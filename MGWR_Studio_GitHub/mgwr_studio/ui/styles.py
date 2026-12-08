"""界面样式与可复用小组件。"""

from __future__ import annotations

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QFont
from qgis.PyQt.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


STYLE = """
QWidget#MgwrRoot {
    background: palette(window);
}
QDialog {
    background: palette(window);
}
QScrollArea, QScrollArea > QWidget > QWidget {
    background: transparent;
    border: none;
}
QFrame#Card {
    background: palette(base);
    border: 1px solid palette(mid);
    border-radius: 10px;
}
QFrame#MetricCard {
    background: palette(base);
    border: 1px solid palette(mid);
    border-radius: 10px;
}
QFrame#Hero {
    background: palette(base);
    border: 1px solid palette(mid);
    border-radius: 12px;
}
QLabel#Title {
    font-size: 20px;
    font-weight: 700;
}
QLabel#Subtitle {
    color: palette(mid);
    font-size: 11px;
}
QLabel#SectionTitle {
    font-size: 13px;
    font-weight: 600;
}
QLabel#SectionHint {
    color: palette(mid);
    font-size: 11px;
}
QLabel#Validation {
    border-radius: 7px;
    padding: 6px 8px;
    font-size: 11px;
    background: palette(alternate-base);
    border: 1px solid palette(mid);
}
QLabel#Validation[tone="ok"] {
    color: #15803d;
    background: rgba(34, 197, 94, 0.10);
    border: 1px solid rgba(34, 197, 94, 0.35);
}
QLabel#Validation[tone="warn"] {
    color: #b45309;
    background: rgba(245, 158, 11, 0.10);
    border: 1px solid rgba(245, 158, 11, 0.35);
}
QLabel#Validation[tone="error"] {
    color: #b91c1c;
    background: rgba(239, 68, 68, 0.10);
    border: 1px solid rgba(239, 68, 68, 0.35);
}
QLabel#Validation[tone="info"] {
    color: #1d4ed8;
    background: rgba(37, 99, 235, 0.10);
    border: 1px solid rgba(37, 99, 235, 0.30);
}
QLabel#Validation[tone="muted"] {
    color: palette(mid);
}
QLabel#MetricValue {
    font-size: 21px;
    font-weight: 700;
}
QLabel#MetricLabel {
    color: palette(mid);
    font-size: 11px;
}
QLabel#MetricHint {
    color: palette(mid);
    font-size: 10px;
}
QLabel#Pill {
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 10px;
    font-weight: 600;
}
QLabel#Pill[tone="ok"] {
    color: #15803d;
    background: rgba(34, 197, 94, 0.14);
    border: 1px solid rgba(34, 197, 94, 0.35);
}
QLabel#Pill[tone="warn"] {
    color: #b45309;
    background: rgba(245, 158, 11, 0.16);
    border: 1px solid rgba(245, 158, 11, 0.35);
}
QLabel#Pill[tone="error"] {
    color: #b91c1c;
    background: rgba(239, 68, 68, 0.14);
    border: 1px solid rgba(239, 68, 68, 0.35);
}
QLabel#Pill[tone="info"] {
    color: #1d4ed8;
    background: rgba(37, 99, 235, 0.12);
    border: 1px solid rgba(37, 99, 235, 0.30);
}
QLabel#Pill[tone="muted"] {
    color: palette(mid);
    background: palette(alternate-base);
    border: 1px solid palette(mid);
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background: palette(base);
    border: 1px solid palette(mid);
    border-radius: 7px;
    padding: 5px 7px;
    min-height: 18px;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #2563eb;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
}
QListWidget {
    background: palette(base);
    border: 1px solid palette(mid);
    border-radius: 8px;
    padding: 3px;
    outline: none;
}
QListWidget::item {
    padding: 4px 5px;
    border-radius: 5px;
}
QListWidget::item:selected {
    background: rgba(37, 99, 235, 0.16);
    color: palette(text);
}
QListWidget::item:hover {
    background: rgba(37, 99, 235, 0.08);
}
QPushButton {
    border-radius: 7px;
    padding: 6px 11px;
    border: 1px solid palette(mid);
    background: palette(button);
}
QPushButton:hover {
    border-color: #2563eb;
}
QPushButton#Primary {
    background: #2563eb;
    color: #ffffff;
    border: 1px solid #2563eb;
    font-weight: 650;
    padding: 9px 16px;
}
QPushButton#Primary:hover {
    background: #1d4ed8;
    border-color: #1d4ed8;
}
QPushButton#Primary:disabled {
    background: #94a3b8;
    border-color: #94a3b8;
    color: #f8fafc;
}
QPushButton#Ghost {
    background: transparent;
    border: 1px solid palette(mid);
    padding: 5px 9px;
}
QPushButton#Ghost:hover {
    border-color: #2563eb;
    color: #2563eb;
}
QPushButton#Danger {
    color: #b91c1c;
    border: 1px solid rgba(239, 68, 68, 0.45);
    background: rgba(239, 68, 68, 0.08);
}
QToolButton {
    border: none;
    border-radius: 6px;
    padding: 4px 7px;
    background: transparent;
}
QToolButton:hover {
    background: rgba(37, 99, 235, 0.10);
}
QProgressBar {
    border: 1px solid palette(mid);
    border-radius: 5px;
    background: palette(alternate-base);
    text-align: center;
    height: 8px;
    font-size: 9px;
}
QProgressBar::chunk {
    background: #2563eb;
    border-radius: 4px;
}
QTabWidget::pane {
    border: 1px solid palette(mid);
    border-radius: 8px;
    top: -1px;
}
QTabBar::tab {
    background: transparent;
    padding: 8px 14px;
    border: none;
    border-bottom: 2px solid transparent;
    color: palette(mid);
}
QTabBar::tab:selected {
    color: palette(text);
    border-bottom: 2px solid #2563eb;
    font-weight: 600;
}
QHeaderView::section {
    background: palette(alternate-base);
    border: none;
    border-bottom: 1px solid palette(mid);
    padding: 6px 7px;
    font-weight: 600;
}
QTableWidget {
    background: palette(base);
    border: 1px solid palette(mid);
    border-radius: 8px;
    gridline-color: palette(mid);
    selection-background-color: rgba(37, 99, 235, 0.18);
    alternate-background-color: palette(alternate-base);
}
QTextBrowser {
    background: palette(base);
    border: 1px solid palette(mid);
    border-radius: 8px;
}
QPlainTextEdit {
    background: #0f172a;
    color: #e2e8f0;
    border-radius: 8px;
    border: 1px solid #1e293b;
    font-family: Consolas, "Cascadia Mono", monospace;
    font-size: 11px;
}
QFrame#Divider {
    background: palette(mid);
    max-height: 1px;
    min-height: 1px;
    border: none;
}
QToolTip {
    background: palette(tooltip-base);
    color: palette(tooltip-text);
    border: 1px solid palette(mid);
    padding: 5px;
}
"""


def apply_style(widget: QWidget) -> None:
    widget.setStyleSheet(STYLE)


class Card(QFrame):
    def __init__(self, title: str = "", hint: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(12, 10, 12, 11)
        self._layout.setSpacing(7)
        self.header = None
        if title:
            self.header = SectionHeader(title, hint)
            self._layout.addWidget(self.header)

    def body(self) -> QVBoxLayout:
        return self._layout

    def add_widget(self, widget: QWidget) -> None:
        self._layout.addWidget(widget)

    def add_layout(self, layout) -> None:
        self._layout.addLayout(layout)


class SectionHeader(QWidget):
    def __init__(self, title: str, hint: str = "", parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.title = QLabel(title)
        self.title.setObjectName("SectionTitle")
        row.addWidget(self.title)
        row.addStretch(1)
        self.hint = QLabel(hint)
        self.hint.setObjectName("SectionHint")
        row.addWidget(self.hint)
        layout.addLayout(row)


class Pill(QLabel):
    def __init__(self, text: str = "", tone: str = "muted", parent=None):
        super().__init__(text, parent)
        self.setObjectName("Pill")
        self.setAlignment(Qt.AlignCenter)
        self.set_tone(tone)

    def set_tone(self, tone: str) -> None:
        self.setProperty("tone", tone)
        self.style().unpolish(self)
        self.style().polish(self)


class MetricCard(QFrame):
    def __init__(self, label: str, value: str = "—", hint: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("MetricCard")
        self.setMinimumWidth(105)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(11, 9, 11, 9)
        layout.setSpacing(1)
        self.label = QLabel(label)
        self.label.setObjectName("MetricLabel")
        self.value = QLabel(value)
        self.value.setObjectName("MetricValue")
        self.hint = QLabel(hint)
        self.hint.setObjectName("MetricHint")
        self.hint.setWordWrap(True)
        layout.addWidget(self.label)
        layout.addWidget(self.value)
        layout.addWidget(self.hint)

    def set_value(self, value: str, hint: str = None) -> None:
        self.value.setText(value)
        if hint is not None:
            self.hint.setText(hint)


class CollapsibleSection(QWidget):
    def __init__(self, title: str, expanded: bool = False, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.toggle = QToolButton()
        self.toggle.setText(title)
        self.toggle.setCheckable(True)
        self.toggle.setChecked(expanded)
        self.toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.toggle.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)
        self.toggle.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.toggle.setStyleSheet("QToolButton { text-align: left; font-weight: 600; padding: 3px 2px; }")
        layout.addWidget(self.toggle)
        self.content = QWidget()
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(2, 0, 2, 0)
        self.content_layout.setSpacing(6)
        self.content.setVisible(expanded)
        layout.addWidget(self.content)
        self.toggle.toggled.connect(self._on_toggled)

    def _on_toggled(self, checked: bool) -> None:
        self.content.setVisible(checked)
        self.toggle.setArrowType(Qt.DownArrow if checked else Qt.RightArrow)

    def add_widget(self, widget: QWidget) -> None:
        self.content_layout.addWidget(widget)

    def add_layout(self, layout) -> None:
        self.content_layout.addLayout(layout)
