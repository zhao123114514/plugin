"""结果字段定义，供地图图层和 CSV 导出共用。"""

from __future__ import annotations

import re
from typing import Any, Callable

from .types import ModelResult


def _safe(name: str, prefix: str, used: set[str]) -> str:
    s = re.sub(r"[^0-9A-Za-z_]+", "_", name).strip("_")
    if not s:
        s = "v"
    if s[0].isdigit():
        s = "v_" + s
    base = f"{prefix}{s}"
    candidate = base[:52]
    i = 2
    while candidate in used:
        suffix = f"_{i}"
        candidate = base[: 52 - len(suffix)] + suffix
        i += 1
    used.add(candidate)
    return candidate


def _display(name: str) -> str:
    return "截距" if name == "Intercept" else name


def field_specs(result: ModelResult) -> list[dict[str, Any]]:
    """返回结果图层的字段定义。

    每项包含 name / alias / kind / get(index)。所有字段都能安全写入
    GeoPackage；原始中文变量名保留在 alias 中。
    """
    used: set[str] = set()
    specs: list[dict[str, Any]] = []

    def add(
        name: str,
        alias: str,
        kind: str,
        getter: Callable[[int], Any],
    ) -> None:
        specs.append({"name": name, "alias": alias, "kind": kind, "get": getter})

    add("src_fid", "源要素 ID", "int", lambda i: int(result.feature_ids[i]))
    add("obs_y", "观测值", "double", lambda i: float(result.y_obs[i]))
    add("fit_y", "拟合值", "double", lambda i: float(result.y_fit[i]))
    add("resid", "残差", "double", lambda i: float(result.resid[i]))
    add("z_resid", "标准化残差", "double", lambda i: float(result.z_resid[i]))
    add("local_r2", "局部 R²", "double", lambda i: _at(result.local_r2, i))
    add("influ", "影响值", "double", lambda i: _at(result.influence, i))
    add("cooksd", "Cook's D", "double", lambda i: _at(result.cooksd, i))
    add("local_cn", "局部条件数", "double", lambda i: _at(result.local_cn, i))
    add(
        "max_vdp",
        "最大方差分解比例",
        "double",
        lambda i: _row_max(result.max_vdp, i),
    )
    if result.local_vif is not None:
        for j, name in enumerate(result.spec.x_names):
            field = _safe(name, "vif_", used)
            add(
                field,
                f"局部 VIF · {name}",
                "double",
                lambda i, j=j: _at_2d(result.local_vif, i, j),
            )

    for j, name in enumerate(result.coef_names):
        display = _display(name)
        b_field = _safe(name, "b_", used)
        t_field = _safe(name, "t_", used)
        add(
            b_field,
            f"系数 · {display}",
            "double",
            lambda i, j=j: float(result.params[i, j]),
        )
        add(
            t_field,
            f"t 值 · {display}",
            "double",
            lambda i, j=j: float(result.tvalues[i, j]),
        )
    return specs


def field_value(spec: dict, index: int):
    try:
        value = spec["get"](index)
    except Exception:
        return None
    if value is None:
        return None
    try:
        if value != value:  # NaN
            return None
    except Exception:
        return None
    return value


def _at(array, index: int):
    if array is None:
        return None
    try:
        value = float(array[index])
    except Exception:
        return None
    return value if value == value else None


def _at_2d(array, row: int, col: int):
    if array is None:
        return None
    try:
        value = float(array[row, col])
    except Exception:
        return None
    return value if value == value else None


def _row_max(array, row: int):
    if array is None:
        return None
    try:
        row_values = array[row]
        if hasattr(row_values, "max"):
            value = float(row_values.max())
        else:
            value = float(row_values)
    except Exception:
        return None
    return value if value == value else None


def field_choices(result: ModelResult) -> list[tuple[str, str, bool]]:
    """地图渲染字段：(字段名, 显示名, 是否用零中心发散色带)。"""
    specs = {spec["name"]: spec for spec in field_specs(result)}
    choices: list[tuple[str, str, bool]] = []

    def add(name: str, label: str, symmetric: bool = False) -> None:
        if name in specs:
            choices.append((name, label, symmetric))

    add("resid", "残差（推荐）", True)
    add("fit_y", "拟合值")
    add("obs_y", "观测值")
    add("local_r2", "局部 R²")
    add("local_cn", "局部条件数")
    add("max_vdp", "最大方差分解比例")
    add("z_resid", "标准化残差", True)
    add("influ", "影响值")
    add("cooksd", "Cook's D")
    for spec in specs.values():
        alias = spec["alias"]
        if alias.startswith("系数 · "):
            add(spec["name"], alias.replace("系数 · ", "系数："), True)
        elif alias.startswith("t 值 · "):
            add(spec["name"], alias.replace("t 值 · ", "t 值："), True)
        elif alias.startswith("局部 VIF · "):
            add(spec["name"], alias.replace("局部 VIF · ", "局部 VIF："))
    return choices
