"""QGIS 插件生命周期与运行编排。"""

from __future__ import annotations

import os
import threading

from qgis.core import Qgis, QgsMessageLog, QgsProject, QgsVectorLayer
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QIcon, QKeySequence
from qgis.PyQt.QtWidgets import QAction, QApplication, QMessageBox

from .core.data import prepare_data
from .core.deps import inspect_dependencies
from .core.types import ModelResult
from .ui.dock import MGWRDock
from .ui.process_runner import ModelProcess
from .ui.results import ResultsDialog


class MGWRStudioPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.plugin_dir = os.path.dirname(__file__)
        self.action = None
        self.dock = None
        self.results_dialog: ResultsDialog = None
        self.runner: ModelProcess = None
        self.deps = inspect_dependencies()
        self.last_result: ModelResult = None
        self.last_layer = None
        self._cancel_requested = threading.Event()

    # ------------------------------------------------------------------ QGIS
    def initGui(self):  # noqa: N802
        icon = QIcon(os.path.join(self.plugin_dir, "resources", "icon.svg"))
        self.action = QAction(icon, "MGWR Studio", self.iface.mainWindow())
        self.action.setCheckable(True)
        self.action.setToolTip("MGWR Studio · 多尺度地理加权回归")
        self.action.setShortcut(QKeySequence("Ctrl+Shift+M"))
        self.action.setShortcutContext(Qt.ApplicationShortcut)
        self.action.triggered.connect(self.toggle_dock)
        self.iface.addPluginToMenu("&MGWR Studio", self.action)
        self.iface.addToolBarIcon(self.action)

        self.dock = MGWRDock(
            self.iface,
            self,
            self.deps,
            self.plugin_dir,
            self.iface.mainWindow(),
        )
        self.iface.addDockWidget(Qt.RightDockWidgetArea, self.dock)
        self.dock.runRequested.connect(self.run_model)
        self.dock.cancelRequested.connect(self.cancel_run)
        self.dock.openResultsRequested.connect(self.show_results)
        self.dock.visibilityChanged.connect(self._on_dock_visibility)
        self.action.setChecked(True)
        self.dock.show()
        self.dock.raise_()
        if not self.deps.get("ok"):
            self.iface.messageBar().pushWarning(
                "MGWR Studio",
                "缺少 mgwr 依赖，请从插件菜单打开“检查依赖”。",
            )

    def unload(self):
        try:
            self._cancel_requested.set()
            if self.runner is not None:
                self.runner.cancel()
                try:
                    self.runner.process.waitForFinished(2000)
                except Exception as exc:
                    QgsMessageLog.logMessage(
                        f"等待计算进程退出失败：{exc}", "MGWR Studio", Qgis.Warning
                    )
                self.runner = None
            if self.results_dialog is not None:
                self.results_dialog.close()
                self.results_dialog.deleteLater()
                self.results_dialog = None
        except Exception as exc:
            QgsMessageLog.logMessage(
                f"卸载 MGWR Studio 时发生错误：{exc}", "MGWR Studio", Qgis.Warning
            )
        if self.action is not None:
            self.iface.removePluginMenu("&MGWR Studio", self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action.deleteLater()
            self.action = None
        if self.dock is not None:
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None

    def _on_dock_visibility(self, visible: bool) -> None:
        if self.action is not None:
            self.action.setChecked(bool(visible))

    # ------------------------------------------------------------------- UI
    def toggle_dock(self, checked: bool) -> None:
        if self.dock is None:
            return
        if checked:
            self.dock.show()
            self.dock.raise_()
        else:
            self.dock.hide()

    def check_dependencies(self, show_message: bool = False) -> dict:
        self.deps = inspect_dependencies()
        if self.dock is not None:
            self.dock.set_dependency_status(self.deps)
        if show_message:
            if self.deps.get("ok"):
                QMessageBox.information(
                    self.iface.mainWindow(),
                    "MGWR Studio · 依赖状态",
                    "依赖已就绪。\n\n" + self.deps.get("detail", ""),
                )
            else:
                box = QMessageBox(self.iface.mainWindow())
                box.setIcon(QMessageBox.Warning)
                box.setWindowTitle("MGWR Studio · 缺少依赖")
                box.setText("当前 QGIS Python 环境缺少 MGWR 所需的依赖。")
                box.setInformativeText(
                    "可在 QGIS 的 Python 控制台中执行下面的命令安装，然后重启 QGIS。"
                )
                box.setDetailedText(self.deps.get("detail", ""))
                box.exec_()
        return self.deps

    def _message(self, text: str, level: str = "info") -> None:
        try:
            bar = self.iface.messageBar()
            if level == "error":
                bar.pushCritical("MGWR Studio", text)
            elif level == "warn":
                bar.pushWarning("MGWR Studio", text)
            elif level == "success":
                bar.pushSuccess("MGWR Studio", text)
            else:
                bar.pushInfo("MGWR Studio", text)
        except Exception:
            return

    # ------------------------------------------------------------------ run
    def run_model(self, spec) -> None:
        if not self.deps.get("ok"):
            self._message("缺少 mgwr 依赖，请先检查依赖。", "error")
            return
        if self.runner is not None and self.runner.is_running():
            self._message("已有计算在运行，请等待或取消。", "warn")
            return
        layer = QgsProject.instance().mapLayer(spec.layer_id)
        if not isinstance(layer, QgsVectorLayer) or not layer.isValid():
            self._message("目标图层已不存在或无效，请重新选择。", "error")
            return
        if not spec.y_name or not spec.x_names:
            self._message("请选择因变量和至少一个自变量。", "warn")
            return

        self._cancel_requested.clear()
        if self.dock is not None:
            self.dock.set_running(True)
            self.dock.on_progress(0, "读取图层数据…")
        QApplication.setOverrideCursor(Qt.WaitCursor)

        def prep_progress(done: int, total: int) -> None:
            if total > 0:
                pct = int(max(0, min(14, done / total * 14)))
            else:
                pct = -1
            if self.dock is not None:
                self.dock.on_progress(
                    pct, f"读取数据 {done}/{total}" if total else "读取数据…"
                )
            QApplication.processEvents()

        try:
            data = prepare_data(
                layer,
                spec.y_name,
                spec.x_names,
                use_selection=spec.use_selection,
                progress=prep_progress,
                cancel=self._cancel_requested.is_set,
            )
        except Exception as exc:
            if self.dock is not None:
                self.dock.set_running(False)
                if self._cancel_requested.is_set():
                    self.dock.on_cancelled()
                else:
                    self.dock.on_error(str(exc))
            self._message(
                str(exc), "warn" if self._cancel_requested.is_set() else "error"
            )
            return
        finally:
            QApplication.restoreOverrideCursor()

        if self._cancel_requested.is_set():
            if self.dock is not None:
                self.dock.set_running(False)
                self.dock.on_cancelled()
            return

        spec.crs_note = data.crs_note
        spec.coord_unit = data.coord_unit
        spec.coords_kind = data.coords_kind
        spec.layer_crs_authid = data.layer_crs_authid
        self.last_layer = layer

        try:
            runner = ModelProcess(data, spec)
        except Exception as exc:
            if self.dock is not None:
                self.dock.set_running(False)
                self.dock.on_error(f"准备计算任务失败：{exc}")
            self._message(f"准备计算任务失败：{exc}", "error")
            return
        self.runner = runner
        runner.progress.connect(self._on_runner_progress)
        runner.logMessage.connect(self._on_runner_log)
        runner.succeeded.connect(self._on_runner_succeeded)
        runner.failed.connect(self._on_runner_failed)
        runner.cancelled.connect(self._on_runner_cancelled)
        if not runner.start() and self.dock is not None:
            # start() 失败时会同步发出 failed，这里只做兜底。
            self.dock.set_running(False)

    def _on_runner_progress(self, value: int, message: str) -> None:
        if self.dock is not None:
            self.dock.on_progress(value, message)

    def _on_runner_log(self, message: str) -> None:
        QgsMessageLog.logMessage(message, "MGWR Studio", Qgis.Info)

    def _on_runner_succeeded(self, result: ModelResult) -> None:
        self.runner = None
        self.last_result = result
        layer = None
        if result.spec.make_layer:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                from .ui.layer_builder import create_result_layer

                layer = create_result_layer(result)
            except Exception as exc:
                result.warnings.append(f"结果图层创建失败：{exc}")
                self._message(f"结果图层创建失败：{exc}", "warn")
            finally:
                QApplication.restoreOverrideCursor()
        if self.dock is not None:
            self.dock.on_result(result, layer)
        self.last_layer = layer or self.last_layer
        self._message(
            f"完成：{result.model_label}，R²={result.metric('r2', float('nan')):.3f}。",
            "success",
        )
        if result.spec.open_results:
            self._show_results_dialog(result, layer)
        elif self.dock is not None:
            self.dock.raise_()

    def _on_runner_failed(self, message: str, detail: str) -> None:
        self.runner = None
        if self.dock is not None:
            self.dock.set_running(False)
            self.dock.on_error(message)
        if detail:
            QgsMessageLog.logMessage(detail, "MGWR Studio", Qgis.Critical)
        self._message(message, "error")

    def _on_runner_cancelled(self) -> None:
        self.runner = None
        if self.dock is not None:
            self.dock.set_running(False)
            self.dock.on_cancelled()
        self._message("已取消计算。", "warn")

    def cancel_run(self) -> None:
        self._cancel_requested.set()
        if self.runner is not None and self.runner.is_running():
            self.runner.cancel()
            if self.dock is not None:
                self.dock.on_progress(-1, "正在取消…")
                self.dock.cancel_btn.setEnabled(False)
        elif self.dock is not None:
            self.dock.on_progress(-1, "正在取消数据读取…")

    # --------------------------------------------------------------- results
    def show_results(self) -> None:
        if self.last_result is None:
            self._message("还没有可展示的结果，请先运行模型。", "warn")
            return
        self._show_results_dialog(self.last_result, self.last_layer)

    def _show_results_dialog(self, result: ModelResult, layer) -> None:
        if self.results_dialog is None:
            self.results_dialog = ResultsDialog(
                self.iface,
                result,
                layer=layer,
                parent=self.iface.mainWindow(),
            )
        else:
            self.results_dialog.set_result(result, layer)
        self.results_dialog.show()
        self.results_dialog.raise_()
        self.results_dialog.activateWindow()
