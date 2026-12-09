"""使用独立 Python 进程运行模型，避免 mgwr 阻塞 QGIS 主线程。"""

from __future__ import annotations

import dataclasses
import json
import os
import shutil
import sys
import tempfile
from typing import Optional

from qgis.core import QgsApplication, Qgis, QgsMessageLog
from qgis.PyQt.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, pyqtSignal

from ..core.serialization import load_result, save_input
from ..core.types import ModelResult, ModelSpec, PreparedData

PREFIX = "@@MGWR_STUDIO@@"


def _python_executable() -> Optional[str]:
    candidates: list[str] = []
    env_exec = os.environ.get("PYTHONEXECUTABLE")
    if env_exec:
        candidates.append(env_exec)
    candidates.append(sys.executable)
    if sys.executable:
        folder = os.path.dirname(sys.executable)
        candidates.extend(
            [
                os.path.join(folder, "python3.exe"),
                os.path.join(folder, "python.exe"),
            ]
        )
    prefix = ""
    try:
        prefix = QgsApplication.prefixPath() or ""
    except Exception as exc:
        QgsMessageLog.logMessage(
            f"读取 QGIS prefixPath 失败：{exc}", "MGWR Studio", Qgis.Warning
        )
    if prefix:
        root = os.path.abspath(os.path.join(prefix, "..", ".."))
        candidates.extend(
            [
                os.path.join(root, "bin", "python3.exe"),
                os.path.join(root, "bin", "python.exe"),
            ]
        )
    for candidate in candidates:
        if not candidate:
            continue
        name = os.path.basename(candidate).lower()
        if "python" in name and os.path.isfile(candidate):
            return os.path.abspath(candidate)
    return None


class ModelProcess(QObject):
    """在主线程中管理一个独立计算进程。"""

    progress = pyqtSignal(int, str)
    logMessage = pyqtSignal(str)
    succeeded = pyqtSignal(object)
    failed = pyqtSignal(str, str)
    cancelled = pyqtSignal()

    def __init__(self, data: PreparedData, spec: ModelSpec):
        super().__init__()
        self.data = data
        self.spec = spec
        self._geometries = list(data.geometries)
        self._feature_ids = list(data.feature_ids)
        self._cancelled = False
        self._emitted = False
        self._stdout_buffer = ""
        self._stderr_buffer = ""
        self._child_error = ""
        self.temp_dir = tempfile.mkdtemp(prefix="mgwr_studio_")
        self.input_path = os.path.join(self.temp_dir, "input.json")
        self.result_path = os.path.join(self.temp_dir, "result.json")

        # 只把计算需要的数据送到子进程；QgsGeometry 留在主进程。
        child_data = dataclasses.replace(data, geometries=[], feature_ids=[])
        save_input(self.temp_dir, child_data, spec)

        self.process = QProcess()
        self.process.setProcessChannelMode(QProcess.SeparateChannels)
        self.process.setWorkingDirectory(self.temp_dir)
        env = QProcessEnvironment.systemEnvironment()
        plugin_dir = os.path.dirname(os.path.dirname(__file__))
        package_parent = os.path.dirname(plugin_dir)
        old_path = env.value("PYTHONPATH", "")
        env.insert(
            "PYTHONPATH",
            package_parent + (os.pathsep + old_path if old_path else ""),
        )
        env.insert("PYTHONUTF8", "1")
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("PYTHONIOENCODING", "utf-8")
        self.process.setProcessEnvironment(env)
        self.process.readyReadStandardOutput.connect(self._read_stdout)
        self.process.readyReadStandardError.connect(self._read_stderr)
        self.process.finished.connect(self._on_finished)
        self.process.errorOccurred.connect(self._on_process_error)

    # --------------------------------------------------------------- control
    def is_running(self) -> bool:
        return self.process.state() != QProcess.NotRunning

    def start(self) -> bool:
        python = _python_executable()
        if not python:
            self._fail(
                "找不到 QGIS 可用的 Python 解释器。\n"
                "请确认 QGIS 安装完整，或设置 PYTHONEXECUTABLE 环境变量。"
            )
            return False
        self.logMessage.emit(f"使用独立进程计算：{python}")
        self.process.setProgram(python)
        self.process.setArguments(
            [
                "-u",
                "-m",
                "mgwr_studio.core.worker_cli",
                self.input_path,
                self.result_path,
            ]
        )
        self.process.start()
        if not self.process.waitForStarted(10000):
            self._fail(
                "无法启动计算子进程。\n"
                f"解释器：{python}\n错误：{self.process.errorString()}"
            )
            return False
        return True

    def cancel(self) -> None:
        if self._emitted:
            return
        self._cancelled = True
        QTimer.singleShot(3000, self._ensure_cancelled)
        if self.process.state() == QProcess.NotRunning:
            self._emit_cancelled()
            return
        self.process.terminate()
        if not self.process.waitForFinished(1200):
            self.process.kill()

    # ------------------------------------------------------------------ I/O
    def _read_stdout(self) -> None:
        raw = bytes(self.process.readAllStandardOutput())
        self._stdout_buffer += raw.decode("utf-8", "replace")
        self._consume_lines(final=False)

    def _read_stderr(self) -> None:
        raw = bytes(self.process.readAllStandardError())
        self._stderr_buffer += raw.decode("utf-8", "replace")

    def _consume_lines(self, final: bool) -> None:
        while "\n" in self._stdout_buffer:
            line, self._stdout_buffer = self._stdout_buffer.split("\n", 1)
            self._handle_line(line)
        if final and self._stdout_buffer.strip():
            self._handle_line(self._stdout_buffer)
            self._stdout_buffer = ""

    def _handle_line(self, line: str) -> None:
        line = line.strip()
        if not line.startswith(PREFIX):
            return
        try:
            payload = json.loads(line[len(PREFIX):])
        except Exception as exc:
            QgsMessageLog.logMessage(
                f"无法解析子进程消息：{exc}", "MGWR Studio", Qgis.Warning
            )
            return
        kind = payload.get("type")
        if kind == "progress":
            self.progress.emit(int(payload.get("value", 0)), str(payload.get("message", "")))
        elif kind == "log":
            self.logMessage.emit(str(payload.get("message", "")))
        elif kind == "error":
            self._child_error = str(payload.get("message", ""))

    # --------------------------------------------------------------- finish
    def _on_finished(self, exit_code: int, _status) -> None:
        self._read_stdout()
        self._read_stderr()
        self._consume_lines(final=True)
        if self._cancelled:
            self._emit_cancelled()
            return
        if self._emitted:
            return
        result = self._load_result()
        if result is None:
            detail = self._stderr_buffer.strip()
            message = self._child_error or "计算进程异常结束。"
            if detail:
                message += "\n\n" + "\n".join(detail.splitlines()[-8:])
            self._fail(message + f"\n退出码：{exit_code}")
            return
        state, payload = result
        if state == "ok":
            model_result: ModelResult = payload
            model_result.geometries = self._geometries
            model_result.feature_ids = self._feature_ids
            self._emitted = True
            self.succeeded.emit(model_result)
            self._cleanup()
        elif state == "cancelled":
            self._emit_cancelled()
        else:
            message = payload[0] if isinstance(payload, tuple) and payload else "模型计算失败。"
            detail = payload[1] if isinstance(payload, tuple) and len(payload) > 1 else ""
            self._fail(str(message), str(detail))

    def _load_result(self):
        if not os.path.exists(self.result_path):
            return None
        try:
            meta = json.loads(open(self.result_path, "r", encoding="utf-8").read())
            if meta.get("state") == "error":
                return (
                    "error",
                    (meta.get("message", ""), meta.get("detail", "")),
                )
            return ("ok", load_result(self.temp_dir))
        except Exception as exc:
            self._child_error = f"读取结果文件失败：{exc}"
            return None

    def _on_process_error(self, _error) -> None:
        if self._emitted or self._cancelled:
            return
        self._fail(
            "计算子进程发生错误："
            + self.process.errorString()
            + ("\n" + self._stderr_buffer.strip() if self._stderr_buffer.strip() else "")
        )

    def _fail(self, message: str, detail: str = "") -> None:
        if self._emitted:
            return
        self._emitted = True
        self.failed.emit(str(message), detail or self._stderr_buffer)
        self._cleanup()

    def _ensure_cancelled(self) -> None:
        if self._emitted or not self._cancelled:
            return
        try:
            self.process.kill()
        except Exception as exc:
            QgsMessageLog.logMessage(
                f"终止计算进程失败：{exc}", "MGWR Studio", Qgis.Warning
            )
        self._emit_cancelled()

    def _emit_cancelled(self) -> None:
        if self._emitted:
            return
        self._emitted = True
        self.cancelled.emit()
        self._cleanup()

    def _cleanup(self) -> None:
        try:
            if self.process.state() != QProcess.NotRunning:
                self.process.kill()
        except Exception as exc:
            QgsMessageLog.logMessage(
                f"清理计算进程失败：{exc}", "MGWR Studio", Qgis.Warning
            )
        shutil.rmtree(self.temp_dir, ignore_errors=True)
