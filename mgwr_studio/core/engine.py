"""MGWR / GWR 计算引擎。

所有 mgwr、libpysal 的导入都延迟到实际运行时，避免拖慢 QGIS 启动。
"""

from __future__ import annotations

import contextlib
import datetime as _dt
import io
import math
import time
from typing import Callable, Optional

import numpy as np

from .errors import DataError, ModelCancelled
from .types import ModelResult, ModelSpec, PreparedData

ProgressCallback = Callable[[int, str], None]
LogCallback = Callable[[str], None]
CancelCallback = Callable[[], bool]


def _noop_progress(_value: int, _message: str) -> None:
    pass


def _noop_log(_message: str) -> None:
    pass


def _check_cancel(cancel: Optional[CancelCallback]) -> None:
    if cancel and cancel():
        raise ModelCancelled("计算已取消。")


def _ols_metrics(y: np.ndarray, X: np.ndarray) -> dict[str, float]:
    """全局 OLS 基准，用于和局部模型对比。"""
    y = np.asarray(y, dtype=float).ravel()
    n = len(y)
    design = np.column_stack([np.ones(n), X])
    k = design.shape[1]
    if n <= k:
        return {}
    try:
        beta, *_ = np.linalg.lstsq(design, y, rcond=None)
        fitted = design @ beta
        resid = y - fitted
        rss = float(np.sum(resid ** 2))
        tss = float(np.sum((y - y.mean()) ** 2))
        r2 = 1.0 - rss / tss if tss > 0 else float("nan")
        adj_r2 = 1.0 - (1.0 - r2) * (n - 1) / (n - k) if tss > 0 else float("nan")
        sigma2 = rss / max(1, n - k)
        llf = -0.5 * n * (math.log(2.0 * math.pi) + math.log(max(rss / n, 1e-300)) + 1.0)
        aic = -2.0 * llf + 2.0 * k
        aicc = aic + (2.0 * k * (k + 1) / (n - k - 1) if n - k - 1 > 0 else float("inf"))
        bic = -2.0 * llf + k * math.log(n)
        rmse = math.sqrt(rss / n)
        mae = float(np.mean(np.abs(resid)))
        return {
            "r2": r2,
            "adj_r2": adj_r2,
            "aic": aic,
            "aicc": aicc,
            "bic": bic,
            "rmse": rmse,
            "mae": mae,
            "sigma2": sigma2,
            "n": float(n),
            "k": float(k),
        }
    except Exception:
        return {}


def _moran(resid: np.ndarray, coords: np.ndarray, n_perm: int = 499) -> dict:
    """残差 Moran's I（KNN 权重，行标准化，置换检验）。"""
    n = len(resid)
    if n < 10 or n > 20000:
        return {}
    try:
        from libpysal.weights import KNN

        k = min(8, n - 1)
        w = KNN.from_array(np.asarray(coords, dtype=float), k=k)
        w.transform = "r"
        z = np.asarray(resid, dtype=float).ravel()
        z = z - z.mean()
        denom = float(z @ z)
        if denom <= 0:
            return {}
        s0 = float(w.s0) or float(n)
        wz = w.sparse @ z
        stat = (n / s0) * float(z @ wz) / denom
        rng = np.random.default_rng(20240517)
        perm_stats = np.empty(n_perm, dtype=float)
        for i in range(n_perm):
            perm = rng.permutation(z)
            perm_stats[i] = (n / s0) * float(perm @ (w.sparse @ perm)) / denom
        p = (float(np.sum(np.abs(perm_stats) >= abs(stat))) + 1.0) / (n_perm + 1.0)
        if p < 0.05:
            label = "显著正空间自相关" if stat > 0 else "显著负空间自相关"
        else:
            label = "未检测到显著空间自相关"
        return {
            "i": stat,
            "p": p,
            "n_perm": n_perm,
            "neighbors": k,
            "label": label,
        }
    except Exception as exc:
        return {"error": str(exc), "label": "Moran's I 计算失败"}


def _safe_array(value, shape=None) -> Optional[np.ndarray]:
    if value is None:
        return None
    try:
        arr = np.asarray(value, dtype=float)
    except Exception:
        return None
    if shape is not None and arr.shape != shape:
        try:
            arr = arr.reshape(shape)
        except Exception:
            return None
    return arr


def run_model(
    data: PreparedData,
    spec: ModelSpec,
    progress: Optional[ProgressCallback] = None,
    log: Optional[LogCallback] = None,
    cancel: Optional[CancelCallback] = None,
) -> ModelResult:
    """执行带宽搜索、模型拟合与诊断。"""
    progress = progress or _noop_progress
    log = log or _noop_log
    started = time.time()

    _check_cancel(cancel)
    y = np.asarray(data.y, dtype=float).reshape(-1, 1)
    X = np.asarray(data.X, dtype=float)
    n, k = X.shape

    # 标准化自变量：只影响系数尺度，不改变拟合值和 y。
    if spec.standardize:
        means = X.mean(axis=0)
        stds = X.std(axis=0, ddof=0)
        if np.any(stds <= 0):
            bad = [name for name, s in zip(data.x_names, stds) if s <= 0]
            raise DataError("以下变量方差为 0，无法标准化：" + "、".join(bad))
        X_fit = (X - means) / stds
        log("已标准化自变量（z-score）；系数为标准化系数。")
    else:
        X_fit = X

    if n < 2 * (k + 1) + 2:
        raise DataError("样本量不足，无法进行局部分析。")

    log(
        f"样本 n={n}，自变量 k={k}，模型={spec.model_type}，"
        f"核={spec.kernel_label}，准则={spec.criterion}。"
    )
    progress(15, "构建全局基准模型…")
    global_metrics = _ols_metrics(y.ravel(), X_fit)
    if global_metrics:
        log(
            f"全局 OLS：R²={global_metrics.get('r2', float('nan')):.3f}，"
            f"AICc={global_metrics.get('aicc', float('nan')):.2f}。"
        )

    _check_cancel(cancel)
    progress(-1, "搜索最优带宽（此阶段可能较久）…")
    log("开始搜索最优带宽…")

    # 延迟导入：QGIS 启动时不加载科学计算栈。
    try:
        from mgwr.gwr import GWR, MGWR
        from mgwr.sel_bw import Sel_BW
    except Exception as exc:  # pragma: no cover - 依赖异常在真实环境中展示
        raise DataError(
            "无法导入 mgwr 依赖。请在 QGIS Python 环境中安装 mgwr、libpysal、spglm。\n"
            f"原始错误：{exc}"
        ) from exc

    try:
        import mgwr as _mgwr

        log(f"mgwr {getattr(_mgwr, '__version__', '?')} 已载入。")
    except Exception as exc:
        log(f"mgwr 版本信息不可用：{exc}")

    selector_kwargs = dict(
        kernel=spec.kernel,
        fixed=spec.fixed,
        multi=(spec.model_type == "MGWR"),
        constant=spec.constant,
        n_jobs=int(spec.n_jobs),
    )
    selector = Sel_BW(data.coords, y, X_fit, **selector_kwargs)

    # mgwr 的部分版本会向 stdout 打印进度；在 GUI 中捕获，保持 QGIS 控制台干净。
    captured = io.StringIO()
    search_result = None
    try:
        with contextlib.redirect_stdout(captured), contextlib.redirect_stderr(captured):
            if spec.model_type == "MGWR":
                min_values = [spec.bw_min] if spec.bw_min else [None]
                max_values = [spec.bw_max] if spec.bw_max else [None]
                search_result = selector.search(
                    criterion=spec.criterion,
                    multi_bw_min=min_values,
                    multi_bw_max=max_values,
                    verbose=False,
                )
            else:
                search_result = selector.search(
                    criterion=spec.criterion,
                    bw_min=spec.bw_min,
                    bw_max=spec.bw_max,
                    verbose=False,
                )
    except Exception as exc:
        tail = captured.getvalue().strip().splitlines()[-8:]
        if tail:
            log("带宽搜索输出：\n" + "\n".join(tail))
        if cancel and cancel():
            raise ModelCancelled("计算已取消。") from exc
        raise DataError(f"带宽搜索失败：{exc}") from exc

    if spec.model_type == "GWR" and search_result is None:
        raise DataError("带宽搜索没有返回有效结果。")
    _check_cancel(cancel)
    log("带宽搜索完成。")
    progress(55, "拟合局部回归模型…")

    try:
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured), contextlib.redirect_stderr(captured):
            if spec.model_type == "MGWR":
                model = MGWR(
                    data.coords,
                    y,
                    X_fit,
                    selector,
                    kernel=spec.kernel,
                    fixed=spec.fixed,
                    constant=spec.constant,
                    name_x=list(data.x_names),
                    n_jobs=int(spec.n_jobs),
                ).fit()
                bw_values = np.asarray(model.model.bws, dtype=float).ravel().tolist()
            else:
                model = GWR(
                    data.coords,
                    y,
                    X_fit,
                    float(search_result),
                    kernel=spec.kernel,
                    fixed=spec.fixed,
                    constant=spec.constant,
                    name_x=list(data.x_names),
                    n_jobs=int(spec.n_jobs),
                ).fit()
                bw_values = [float(model.model.bw)] * (
                    len(data.x_names) + (1 if spec.constant else 0)
                )
    except Exception as exc:
        if cancel and cancel():
            raise ModelCancelled("计算已取消。") from exc
        raise DataError(f"模型拟合失败：{exc}") from exc

    _check_cancel(cancel)
    progress(78, "整理系数与诊断…")

    coef_names = (["Intercept"] if spec.constant else []) + list(data.x_names)
    params = _safe_array(getattr(model, "params", None), (n, len(coef_names)))
    if params is None:
        raise DataError("模型没有返回系数矩阵，无法生成结果。")
    bse = _safe_array(getattr(model, "bse", None), (n, len(coef_names)))
    if bse is None:
        bse = np.full((n, len(coef_names)), np.nan)
    tvalues = _safe_array(getattr(model, "tvalues", None), (n, len(coef_names)))
    if tvalues is None:
        with np.errstate(divide="ignore", invalid="ignore"):
            tvalues = params / bse

    predy = _safe_array(getattr(model, "predy", None))
    if predy is None:
        design = np.column_stack([np.ones(n), X_fit]) if spec.constant else X_fit
        predy = np.sum(params * design, axis=1)
    predy = np.asarray(predy, dtype=float).ravel()
    resid = _safe_array(getattr(model, "resid_response", None))
    if resid is None:
        resid = y.ravel() - predy
    resid = np.asarray(resid, dtype=float).ravel()
    y_obs = y.ravel()

    std = float(np.std(resid, ddof=0))
    z_resid = (resid - float(np.mean(resid))) / std if std > 0 else np.zeros_like(resid)

    local_r2 = None
    influence = None
    cooksd = None
    if spec.model_type == "GWR":
        try:
            local_r2 = _safe_array(getattr(model, "localR2", None), (n,))
        except Exception:
            local_r2 = None
        try:
            influence = _safe_array(getattr(model, "influ", None), (n,))
        except Exception:
            influence = None
        try:
            cooksd = _safe_array(getattr(model, "cooksD", None), (n,))
        except Exception:
            cooksd = None

    local_cn = None
    max_vdp = None
    local_vif = None
    if spec.compute_local_collinearity and n <= 5000:
        try:
            collinearity = model.local_collinearity()
            if len(collinearity) == 4:
                _corr, vifs, cn, vdp = collinearity
                local_vif = _safe_array(vifs)
                if local_vif is not None and local_vif.ndim == 2:
                    local_vif = local_vif[:, :k]
                local_cn = _safe_array(cn, (n,))
            elif len(collinearity) == 2:
                cn, vdp = collinearity
                local_cn = _safe_array(cn, (n,))
            else:
                vdp = None
            if vdp is not None:
                vdp_arr = np.asarray(vdp, dtype=float)
                if vdp_arr.ndim == 3:
                    max_vdp = np.nanmax(vdp_arr, axis=2)  # (n, p)
                elif vdp_arr.ndim == 2 and vdp_arr.shape[0] == n:
                    max_vdp = vdp_arr
            if local_vif is not None:
                log(
                    "局部 VIF：中位数 "
                    f"{float(np.nanmedian(local_vif)):.2f}，最大 "
                    f"{float(np.nanmax(local_vif)):.2f}。"
                )
        except Exception as exc:
            log(f"局部共线性诊断跳过：{exc}")
    elif spec.compute_local_collinearity:
        log("样本量超过 5000，已跳过局部共线性诊断（避免耗时过长）。")

    progress(88, "计算诊断指标…")

    n_params = len(coef_names)
    enp_j = None
    if spec.model_type == "MGWR":
        try:
            enp_j = np.asarray(model.ENP_j, dtype=float).ravel().tolist()
        except Exception:
            enp_j = None
    adj_t: list[float] = []
    adj_alpha: list[float] = []
    if spec.model_type == "MGWR":
        try:
            crit = np.asarray(model.critical_tval(), dtype=float).ravel()
            if crit.size == 1:
                crit = np.repeat(crit, n_params)
            adj_t = crit.tolist()
        except Exception:
            adj_t = [float("nan")] * n_params
        try:
            alpha = np.asarray(model.adj_alpha_j, dtype=float)
            adj_alpha = alpha[:, 1].ravel().tolist()
        except Exception:
            adj_alpha = [float("nan")] * n_params
    else:
        try:
            crit = float(model.critical_tval())
        except Exception:
            crit = float("nan")
        adj_t = [crit] * n_params
        try:
            alpha = float(np.asarray(model.adj_alpha).ravel()[1])
        except Exception:
            alpha = float("nan")
        adj_alpha = [alpha] * n_params

    metrics = {
        "r2": float(getattr(model, "R2", float("nan"))),
        "adj_r2": float(getattr(model, "adj_R2", float("nan"))),
        "aic": float(getattr(model, "aic", float("nan"))),
        "aicc": float(getattr(model, "aicc", float("nan"))),
        "bic": float(getattr(model, "bic", float("nan"))),
        "sigma2": float(getattr(model, "sigma2", float("nan"))),
        "tr_s": float(getattr(model, "tr_S", float("nan"))),
        "enp": float(getattr(model, "tr_S", float("nan"))),
        "df_resid": float(getattr(model, "df_model", float("nan"))),
        "rmse": float(np.sqrt(np.mean(resid ** 2))),
        "mae": float(np.mean(np.abs(resid))),
        "n": float(n),
        "n_params": float(n_params),
        "k_predictors": float(k),
    }

    coef_summary: list[dict] = []
    bandwidth_rows: list[dict] = []
    for j, name in enumerate(coef_names):
        values = params[:, j]
        finite = values[np.isfinite(values)]
        if finite.size == 0:
            finite = np.array([float("nan")])
        bandwidth = bw_values[j] if j < len(bw_values) else float("nan")
        crit = adj_t[j] if j < len(adj_t) else float("nan")
        with np.errstate(invalid="ignore"):
            sig_ratio = (
                float(np.mean(np.abs(tvalues[:, j]) >= crit))
                if np.isfinite(crit)
                else float("nan")
            )
        display = "截距" if name == "Intercept" else name
        coef_summary.append(
            {
                "name": name,
                "display": display,
                "mean": float(np.mean(finite)),
                "std": float(np.std(finite)),
                "min": float(np.min(finite)),
                "q25": float(np.percentile(finite, 25)),
                "median": float(np.median(finite)),
                "q75": float(np.percentile(finite, 75)),
                "max": float(np.max(finite)),
                "bandwidth": bandwidth,
                "sig_ratio": sig_ratio,
                "t_mean": float(np.nanmean(tvalues[:, j])),
            }
        )
        bandwidth_rows.append(
            {
                "name": name,
                "display": display,
                "bandwidth": bandwidth,
                "enp_j": enp_j[j] if enp_j and j < len(enp_j) else None,
                "adj_t": crit,
                "adj_alpha": adj_alpha[j] if j < len(adj_alpha) else None,
            }
        )

    moran = _moran(resid, data.coords)
    if moran:
        log(
            f"残差 Moran's I={moran.get('i', float('nan')):.3f}，"
            f"p={moran.get('p', float('nan')):.3f}（{moran.get('label')}）。"
        )

    warnings_list = list(data.warnings)
    if spec.model_type == "MGWR":
        warnings_list.append(
            "MGWR 的多带宽推断不提供单一局部 R²；结果图层以残差和系数地图为主。"
        )
    if spec.standardize:
        warnings_list.append(
            "自变量已标准化：系数表示自变量每增加 1 个标准差对因变量的影响。"
        )
    if n > 5000 and spec.compute_local_collinearity:
        warnings_list.append("样本量较大，已跳过局部共线性诊断以控制耗时。")

    elapsed = time.time() - started
    result = ModelResult(
        spec=spec,
        coef_names=coef_names,
        params=params,
        bse=bse,
        tvalues=tvalues,
        y_obs=y_obs,
        y_fit=predy,
        resid=resid,
        z_resid=z_resid,
        local_r2=local_r2,
        influence=influence,
        cooksd=cooksd,
        local_cn=local_cn,
        max_vdp=max_vdp,
        local_vif=local_vif,
        bws=bw_values,
        enp_j=enp_j,
        adj_t=adj_t,
        adj_alpha=adj_alpha,
        metrics=metrics,
        global_metrics=global_metrics,
        bandwidth_rows=bandwidth_rows,
        coef_summary=coef_summary,
        vif=[
            {"name": name, "vif": float(v)}
            for name, v in zip(data.vif_names, data.vif)
        ],
        moran=moran,
        warnings=warnings_list,
        log=[],
        runtime=elapsed,
        timestamp=_dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        geometries=list(data.geometries),
        feature_ids=list(data.feature_ids),
        geometry_type=data.geometry_type,
        crs_authid=data.layer_crs_authid,
        n_total=data.n_total,
        dropped=data.dropped,
        duplicates=data.duplicates,
        coord_unit=data.coord_unit,
        crs_note=data.crs_note,
    )
    result.summary_text = result.build_summary_text()
    progress(100, "完成")
    log(f"完成，用时 {elapsed:.1f} 秒。")
    return result
