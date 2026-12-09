"""安全的结果序列化：JSON 元数据 + NumPy NPZ 数组。

不使用 pickle。子进程与主进程之间只交换本地临时目录中的 JSON/NPZ 文件，
``np.load`` 明确设置 ``allow_pickle=False``。
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import numpy as np

from .types import ModelResult, ModelSpec, PreparedData

INPUT_JSON = "input.json"
INPUT_NPZ = "input.npz"
RESULT_JSON = "result.json"
RESULT_NPZ = "result.npz"

_ARRAY_FIELDS = (
    "params",
    "bse",
    "tvalues",
    "y_obs",
    "y_fit",
    "resid",
    "z_resid",
    "local_r2",
    "influence",
    "cooksd",
    "local_cn",
    "max_vdp",
    "local_vif",
)


def _default(value: Any):
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    if dataclasses.is_dataclass(value):
        return dataclasses.asdict(value)
    raise TypeError(f"无法序列化类型：{type(value)!r}")


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, default=_default, allow_nan=True),
        encoding="utf-8",
    )


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def save_input(directory: str | Path, data: PreparedData, spec: ModelSpec) -> None:
    directory = Path(directory)
    np.savez_compressed(
        directory / INPUT_NPZ,
        coords=np.asarray(data.coords, dtype=float),
        y=np.asarray(data.y, dtype=float),
        X=np.asarray(data.X, dtype=float),
    )
    meta = {
        "spec": dataclasses.asdict(spec),
        "x_names": list(data.x_names),
        "y_name": data.y_name,
        "layer_name": data.layer_name,
        "layer_id": data.layer_id,
        "n_total": int(data.n_total),
        "dropped": int(data.dropped),
        "duplicates": int(data.duplicates),
        "vif": list(data.vif),
        "vif_names": list(data.vif_names),
        "rank": int(data.rank),
        "rank_deficient": bool(data.rank_deficient),
        "coords_kind": data.coords_kind,
        "crs_note": data.crs_note,
        "coord_unit": data.coord_unit,
        "layer_crs_authid": data.layer_crs_authid,
        "geometry_type": data.geometry_type,
        "warnings": list(data.warnings),
    }
    _write_json(directory / INPUT_JSON, meta)


def load_input(directory: str | Path) -> tuple[PreparedData, ModelSpec]:
    directory = Path(directory)
    meta = _read_json(directory / INPUT_JSON)
    with np.load(directory / INPUT_NPZ, allow_pickle=False) as npz:
        coords = np.array(npz["coords"], dtype=float)
        y = np.array(npz["y"], dtype=float)
        X = np.array(npz["X"], dtype=float)
    data = PreparedData(
        feature_ids=[],
        geometries=[],
        coords=coords,
        y=y,
        X=X,
        x_names=list(meta["x_names"]),
        y_name=str(meta["y_name"]),
        layer_name=str(meta["layer_name"]),
        layer_id=str(meta["layer_id"]),
        n_total=int(meta["n_total"]),
        dropped=int(meta["dropped"]),
        duplicates=int(meta["duplicates"]),
        vif=list(meta["vif"]),
        vif_names=list(meta["vif_names"]),
        rank=int(meta["rank"]),
        rank_deficient=bool(meta["rank_deficient"]),
        coords_kind=str(meta["coords_kind"]),
        crs_note=str(meta["crs_note"]),
        coord_unit=str(meta["coord_unit"]),
        layer_crs_authid=str(meta["layer_crs_authid"]),
        geometry_type=str(meta["geometry_type"]),
        warnings=list(meta["warnings"]),
    )
    spec = ModelSpec(**meta["spec"])
    return data, spec


def save_result(directory: str | Path, result: ModelResult) -> None:
    directory = Path(directory)
    arrays = {}
    for name in _ARRAY_FIELDS:
        value = getattr(result, name, None)
        if value is not None:
            arrays[name] = np.asarray(value, dtype=float)
    np.savez_compressed(directory / RESULT_NPZ, **arrays)
    meta = {
        "state": "ok",
        "spec": dataclasses.asdict(result.spec),
        "coef_names": list(result.coef_names),
        "bws": list(result.bws),
        "enp_j": list(result.enp_j) if result.enp_j is not None else None,
        "adj_t": list(result.adj_t) if result.adj_t is not None else None,
        "adj_alpha": list(result.adj_alpha) if result.adj_alpha is not None else None,
        "metrics": dict(result.metrics),
        "global_metrics": dict(result.global_metrics),
        "bandwidth_rows": list(result.bandwidth_rows),
        "coef_summary": list(result.coef_summary),
        "vif": list(result.vif),
        "moran": dict(result.moran),
        "warnings": list(result.warnings),
        "log": list(result.log),
        "runtime": float(result.runtime),
        "timestamp": result.timestamp,
        "geometry_type": result.geometry_type,
        "crs_authid": result.crs_authid,
        "n_total": int(result.n_total),
        "dropped": int(result.dropped),
        "duplicates": int(result.duplicates),
        "coord_unit": result.coord_unit,
        "crs_note": result.crs_note,
        "summary_text": result.summary_text,
    }
    _write_json(directory / RESULT_JSON, meta)


def load_result(directory: str | Path) -> ModelResult:
    directory = Path(directory)
    meta = _read_json(directory / RESULT_JSON)
    if meta.get("state") != "ok":
        raise ValueError(meta.get("message") or "模型计算失败。")
    with np.load(directory / RESULT_NPZ, allow_pickle=False) as npz:
        arrays = {name: np.array(npz[name]) for name in npz.files}
    result = ModelResult(
        spec=ModelSpec(**meta["spec"]),
        coef_names=list(meta["coef_names"]),
        params=arrays["params"],
        bse=arrays["bse"],
        tvalues=arrays["tvalues"],
        y_obs=arrays["y_obs"],
        y_fit=arrays["y_fit"],
        resid=arrays["resid"],
        z_resid=arrays["z_resid"],
        local_r2=arrays.get("local_r2"),
        influence=arrays.get("influence"),
        cooksd=arrays.get("cooksd"),
        local_cn=arrays.get("local_cn"),
        max_vdp=arrays.get("max_vdp"),
        bws=list(meta["bws"]),
        enp_j=list(meta["enp_j"]) if meta.get("enp_j") is not None else None,
        adj_t=list(meta["adj_t"]) if meta.get("adj_t") is not None else None,
        adj_alpha=list(meta["adj_alpha"]) if meta.get("adj_alpha") is not None else None,
        metrics=dict(meta["metrics"]),
        global_metrics=dict(meta["global_metrics"]),
        bandwidth_rows=list(meta["bandwidth_rows"]),
        coef_summary=list(meta["coef_summary"]),
        vif=list(meta["vif"]),
        moran=dict(meta["moran"]),
        warnings=list(meta["warnings"]),
        log=list(meta["log"]),
        runtime=float(meta["runtime"]),
        timestamp=str(meta["timestamp"]),
        geometry_type=str(meta["geometry_type"]),
        crs_authid=str(meta["crs_authid"]),
        n_total=int(meta["n_total"]),
        dropped=int(meta["dropped"]),
        duplicates=int(meta["duplicates"]),
        coord_unit=str(meta["coord_unit"]),
        crs_note=str(meta["crs_note"]),
        summary_text=str(meta["summary_text"]),
        local_vif=arrays.get("local_vif"),
    )
    return result


def write_error(directory: str | Path, message: str, detail: str = "") -> None:
    directory = Path(directory)
    _write_json(
        directory / RESULT_JSON,
        {"state": "error", "message": str(message), "detail": str(detail)},
    )
