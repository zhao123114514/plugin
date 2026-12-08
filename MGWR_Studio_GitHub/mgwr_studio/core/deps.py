"""依赖检查（不导入重型库）。"""

from __future__ import annotations

import importlib.metadata as metadata
import importlib.util

PACKAGES = ("mgwr", "libpysal", "spglm", "matplotlib")


def inspect_dependencies() -> dict:
    missing = []
    versions = {}
    for name in PACKAGES:
        try:
            if importlib.util.find_spec(name) is None:
                missing.append(name)
                continue
            versions[name] = metadata.version(name)
        except Exception:
            missing.append(name)
    ok = not missing
    if ok:
        detail = " · ".join(f"{name} {versions.get(name, '?')}" for name in PACKAGES)
    else:
        detail = (
            "缺少依赖："
            + "、".join(missing)
            + "。请在 QGIS Python 环境中运行：\n\n"
            + "import sys, subprocess\n"
            + 'subprocess.check_call([sys.executable, "-m", "pip", "install", "mgwr"])\n\n'
            + "安装后重启 QGIS。"
        )
    return {
        "ok": ok,
        "missing": missing,
        "versions": versions,
        "version": versions.get("mgwr", "?"),
        "detail": detail,
    }
