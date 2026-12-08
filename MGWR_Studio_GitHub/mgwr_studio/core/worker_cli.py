"""子进程入口：在独立 Python 进程中执行 MGWR 计算。

QThread 无法避免 mgwr 纯 Python 数值循环长时间持有 GIL，会让 QGIS 界面
失去响应。因此插件把计算放到独立进程，通过 stdout 传递进度，通过
pickle 文件回传结果，并支持真正的中断/取消。
"""

from __future__ import annotations

import json
import pickle
import sys
import traceback

from .engine import run_model
from .errors import ModelCancelled

PREFIX = "@@MGWR_STUDIO@@"


def emit(kind: str, **payload) -> None:
    print(PREFIX + json.dumps({"type": kind, **payload}, ensure_ascii=False), flush=True)


def main() -> int:
    if len(sys.argv) < 3:
        emit("error", message="worker_cli 参数不足")
        return 2
    input_path, result_path = sys.argv[1], sys.argv[2]
    try:
        with open(input_path, "rb") as fh:
            payload = pickle.load(fh)
        data = payload["data"]
        spec = payload["spec"]
    except Exception as exc:
        emit("error", message=f"读取计算任务失败：{exc}")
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
        with open(result_path, "wb") as fh:
            pickle.dump(("ok", result), fh, protocol=4)
        emit("done")
        return 0
    except ModelCancelled:
        try:
            with open(result_path, "wb") as fh:
                pickle.dump(("cancelled", None), fh, protocol=4)
        except Exception:
            pass
        emit("cancelled")
        return 0
    except Exception as exc:
        detail = traceback.format_exc()
        try:
            with open(result_path, "wb") as fh:
                pickle.dump(("error", str(exc), detail), fh, protocol=4)
        except Exception:
            pass
        emit("error", message=str(exc), detail=detail)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
