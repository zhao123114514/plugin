"""子进程入口：在独立 Python 进程中执行 MGWR 计算。

QThread 无法避免 mgwr 纯 Python 数值循环长时间持有 GIL，会让 QGIS 界面
失去响应。因此插件把计算放到独立进程，通过 stdout 传递进度，通过
JSON + NPZ 文件回传结果，并支持真正的中断/取消。
"""

from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

from .engine import run_model
from .errors import ModelCancelled
from .serialization import load_input, save_result, write_error

PREFIX = "@@MGWR_STUDIO@@"


def emit(kind: str, **payload) -> None:
    print(PREFIX + json.dumps({"type": kind, **payload}, ensure_ascii=False), flush=True)


def main() -> int:
    if len(sys.argv) < 3:
        emit("error", message="worker_cli 参数不足")
        return 2
    result_path = Path(sys.argv[2])
    directory = result_path.parent

    try:
        data, spec = load_input(directory)
    except Exception as exc:
        detail = traceback.format_exc()
        write_error(directory, f"读取计算任务失败：{exc}", detail)
        emit("error", message=f"读取计算任务失败：{exc}", detail=detail)
        return 2

    logs: list[str] = []

    def progress(value: int, message: str) -> None:
        emit("progress", value=int(value), message=str(message))

    def log(message: str) -> None:
        text = str(message)
        logs.append(text)
        emit("log", message=text)

    try:
        result = run_model(data, spec, progress=progress, log=log)
        result.log = list(logs)
        # 几何对象只在主进程使用，不跨进程传输。
        result.geometries = []
        result.feature_ids = []
        save_result(directory, result)
        emit("done")
        return 0
    except ModelCancelled:
        emit("cancelled")
        return 0
    except Exception as exc:
        detail = traceback.format_exc()
        write_error(directory, str(exc), detail)
        emit("error", message=str(exc), detail=detail)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
