"""图表、HTML 报告与 CSV 导出。"""

from __future__ import annotations

import base64
import csv
import html
import io
import math
import os
from datetime import datetime
from typing import Optional

import numpy as np

from .fields import field_specs, field_value
from .types import ModelResult, fmt


def _font_family() -> str:
    try:
        from matplotlib import font_manager

        available = {f.name for f in font_manager.fontManager.ttflist}
        for name in (
            "Microsoft YaHei",
            "Microsoft YaHei UI",
            "SimHei",
            "Noto Sans CJK SC",
            "Source Han Sans SC",
            "Arial Unicode MS",
            "DejaVu Sans",
        ):
            if name in available:
                return name
    except Exception:
        return "DejaVu Sans"
    return "DejaVu Sans"


def _setup_matplotlib():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["font.sans-serif"] = [_font_family(), "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["figure.facecolor"] = "white"
    plt.rcParams["axes.facecolor"] = "white"
    plt.rcParams["axes.edgecolor"] = "#cbd5e1"
    plt.rcParams["axes.labelcolor"] = "#334155"
    plt.rcParams["xtick.color"] = "#475569"
    plt.rcParams["ytick.color"] = "#475569"
    plt.rcParams["grid.color"] = "#e2e8f0"
    return plt


def _save(fig) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight", facecolor="white")
    buf.seek(0)
    return buf.read()


def ensure_charts(result: ModelResult) -> dict[str, bytes]:
    """生成四张结果图；失败时跳过，不影响报告其余内容。"""
    if result.charts and all(
        key in result.charts for key in ("fit", "resid", "coef", "bandwidth")
    ):
        return result.charts
    try:
        plt = _setup_matplotlib()
    except Exception:
        return result.charts

    charts = dict(result.charts)
    try:
        if "fit" not in charts:
            charts["fit"] = _chart_fit(plt, result)
    except Exception:
        charts["fit"] = b""
    try:
        if "resid" not in charts:
            charts["resid"] = _chart_resid(plt, result)
    except Exception:
        charts["resid"] = b""
    try:
        if "coef" not in charts:
            charts["coef"] = _chart_coef(plt, result)
    except Exception:
        charts["coef"] = b""
    try:
        if "bandwidth" not in charts:
            charts["bandwidth"] = _chart_bandwidth(plt, result)
    except Exception:
        charts["bandwidth"] = b""
    result.charts = charts
    return charts


def _chart_fit(plt, result: ModelResult) -> bytes:
    fig, ax = plt.subplots(figsize=(6.2, 4.2))
    obs = np.asarray(result.y_obs, dtype=float)
    fit = np.asarray(result.y_fit, dtype=float)
    ax.scatter(obs, fit, s=18, alpha=0.65, color="#2563eb", edgecolors="white", linewidths=0.3)
    lo = float(min(np.min(obs), np.min(fit)))
    hi = float(max(np.max(obs), np.max(fit)))
    pad = (hi - lo) * 0.05 or 1.0
    ax.plot([lo - pad, hi + pad], [lo - pad, hi + pad], color="#f59e0b", lw=1.5, ls="--")
    ax.set_xlim(lo - pad, hi + pad)
    ax.set_ylim(lo - pad, hi + pad)
    ax.set_xlabel("观测值")
    ax.set_ylabel("拟合值")
    ax.set_title("观测值 vs 拟合值")
    ax.grid(True, alpha=0.55)
    ax.text(
        0.04,
        0.96,
        f"R² = {fmt(result.metric('r2'))}\nRMSE = {fmt(result.metric('rmse'))}",
        transform=ax.transAxes,
        va="top",
        fontsize=9,
        bbox=dict(boxstyle="round,pad=0.35", fc="#f8fafc", ec="#e2e8f0"),
    )
    fig.tight_layout()
    data = _save(fig)
    plt.close(fig)
    return data


def _chart_resid(plt, result: ModelResult) -> bytes:
    fig, ax = plt.subplots(figsize=(6.2, 4.2))
    resid = np.asarray(result.resid, dtype=float)
    bins = int(max(8, min(30, math.sqrt(len(resid)) * 1.6)))
    ax.hist(resid, bins=bins, color="#0ea5e9", edgecolor="white", alpha=0.9)
    ax.axvline(0.0, color="#f59e0b", lw=1.5, ls="--")
    ax.axvline(float(np.mean(resid)), color="#ef4444", lw=1.2, ls=":")
    ax.set_xlabel("残差")
    ax.set_ylabel("频数")
    ax.set_title("残差分布")
    ax.grid(True, axis="y", alpha=0.55)
    ax.text(
        0.98,
        0.96,
        f"均值 {fmt(np.mean(resid))}\n标准差 {fmt(np.std(resid))}",
        transform=ax.transAxes,
        ha="right",
        va="top",
        fontsize=9,
        bbox=dict(boxstyle="round,pad=0.35", fc="#f8fafc", ec="#e2e8f0"),
    )
    fig.tight_layout()
    data = _save(fig)
    plt.close(fig)
    return data


def _chart_coef(plt, result: ModelResult) -> bytes:
    rows = [r for r in result.coef_summary if r["name"] != "Intercept"]
    if not rows:
        rows = result.coef_summary
    shown = rows[:4]
    cols = 1 if len(shown) == 1 else 2
    rows_n = 1 if len(shown) <= 2 else 2
    fig, axes = plt.subplots(rows_n, cols, figsize=(6.4, 3.3 if rows_n == 1 else 5.2), squeeze=False)
    for ax, row in zip(axes.ravel(), shown):
        values = result.params[:, result.coef_names.index(row["name"])]
        values = values[np.isfinite(values)]
        bins = int(max(8, min(22, math.sqrt(len(values)) * 1.4)))
        ax.hist(values, bins=bins, color="#6366f1", edgecolor="white", alpha=0.9)
        ax.axvline(float(np.mean(values)), color="#f59e0b", lw=1.4, ls="--")
        ax.set_title(str(row["display"]), fontsize=10)
        ax.set_ylabel("频数", fontsize=8)
        ax.tick_params(labelsize=8)
        ax.grid(True, axis="y", alpha=0.45)
    for ax in axes.ravel()[len(shown):]:
        ax.axis("off")
    fig.suptitle("局部系数分布", fontsize=12, y=1.01)
    fig.tight_layout()
    data = _save(fig)
    plt.close(fig)
    return data


def _chart_bandwidth(plt, result: ModelResult) -> bytes:
    fig, ax = plt.subplots(figsize=(6.2, 4.0))
    rows = result.bandwidth_rows
    labels = [str(r["display"]) for r in rows]
    values = [float(r["bandwidth"]) for r in rows]
    ypos = np.arange(len(labels))
    color = "#14b8a6" if result.spec.model_type == "MGWR" else "#3b82f6"
    bars = ax.barh(ypos, values, color=color, alpha=0.88, height=0.6)
    ax.set_yticks(ypos)
    ax.set_yticklabels(labels)
    ax.invert_yaxis()
    ax.set_xlabel("带宽（" + ("邻居数" if not result.spec.fixed else result.coord_unit) + "）")
    ax.set_title("变量带宽" if result.spec.model_type == "MGWR" else "模型带宽")
    ax.grid(True, axis="x", alpha=0.5)
    for bar, value in zip(bars, values):
        ax.text(
            bar.get_width(),
            bar.get_y() + bar.get_height() / 2,
            f" {fmt(value, 1)}",
            va="center",
            fontsize=8,
            color="#334155",
        )
    fig.tight_layout()
    data = _save(fig)
    plt.close(fig)
    return data


def _html_table(headers: list[str], rows: list[list], classes: str = "") -> str:
    head = "".join(f"<th>{html.escape(str(h))}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in row) + "</tr>"
        for row in rows
    )
    return f'<table class="{classes}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def build_html_report(result: ModelResult, charts: Optional[dict[str, bytes]] = None) -> str:
    charts = charts if charts is not None else ensure_charts(result)
    m = result.metrics
    g = result.global_metrics
    spec = result.spec
    generated = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def num(value, digits=3):
        return html.escape(fmt(value, digits))

    kpis = [
        ("R²", num(m.get("r2")), "局部模型解释力"),
        ("调整 R²", num(m.get("adj_r2")), "考虑有效参数"),
        ("AICc", num(m.get("aicc"), 2), "越小越好"),
        ("RMSE", num(m.get("rmse")), "残差均方根"),
        ("有效参数", num(m.get("enp"), 1), "trace(S)"),
        ("样本量", str(result.n), f"剔除 {result.dropped} 条"),
    ]
    kpi_html = "".join(
        f'<div class="kpi"><div class="kpi-label">{html.escape(k)}</div>'
        f'<div class="kpi-value">{v}</div><div class="kpi-hint">{html.escape(h)}</div></div>'
        for k, v, h in kpis
    )

    settings_rows = [
        ["模型", result.model_label],
        ["空间核", spec.kernel_label],
        ["带宽准则", spec.criterion],
        ["带宽", result.bandwidth_text()],
        ["因变量", spec.y_name],
        ["自变量", "、".join(spec.x_names)],
        ["截距", "包含" if spec.constant else "不包含"],
        ["自变量标准化", "是（z-score）" if spec.standardize else "否"],
        ["坐标处理", result.crs_note or "—"],
        ["样本", f"{result.n} / 原始 {result.n_total}（剔除 {result.dropped}）"],
        ["重复坐标", str(result.duplicates)],
        ["运行时间", f"{result.runtime:.1f} 秒"],
        ["生成时间", generated],
    ]
    settings_html = _html_table(["项目", "设定"], settings_rows, "compact")

    bw_rows = []
    for row in result.bandwidth_rows:
        bw_rows.append(
            [
                row["display"],
                num(row["bandwidth"], 1),
                num(row["enp_j"], 2) if row.get("enp_j") is not None else "—",
                num(row["adj_t"], 2),
                num(row["adj_alpha"], 4),
            ]
        )
    bandwidth_html = _html_table(
        ["变量", "带宽", "ENP_j", "校正 t 临界值", "校正 α"], bw_rows, "compact"
    )

    coef_rows = []
    for row in result.coef_summary:
        coef_rows.append(
            [
                row["display"],
                num(row["mean"], 4),
                num(row["std"], 4),
                num(row["min"], 4),
                num(row["median"], 4),
                num(row["max"], 4),
                "—",
            ]
        )
    # sig_ratio 以比例显示更直观
    for row, original in zip(coef_rows, result.coef_summary):
        ratio = original.get("sig_ratio")
        if ratio is not None and ratio == ratio:
            row[6] = f"{ratio * 100:.0f}%"
    coef_html = _html_table(
        ["变量", "均值", "标准差", "最小值", "中位数", "最大值", "显著比例"],
        coef_rows,
        "compact",
    )

    compare_rows = [
        ["R²", num(g.get("r2")), num(m.get("r2"))],
        ["调整 R²", num(g.get("adj_r2")), num(m.get("adj_r2"))],
        ["AICc", num(g.get("aicc"), 2), num(m.get("aicc"), 2)],
        ["RMSE", num(g.get("rmse")), num(m.get("rmse"))],
    ]
    compare_html = _html_table(["指标", "全局 OLS", "局部模型"], compare_rows, "compact")

    vif_rows = [
        [row["name"], num(row["vif"], 2)] for row in result.vif
    ]
    vif_html = _html_table(["变量", "VIF"], vif_rows, "compact")

    local_rows = []
    if result.local_vif is not None:
        local_rows.append(
            [
                "局部 VIF",
                num(np.nanmedian(result.local_vif), 2),
                num(np.nanmax(result.local_vif), 2),
                "GWR 局部共线性诊断",
            ]
        )
    if result.local_cn is not None:
        local_rows.append(
            [
                "局部条件数",
                num(np.nanmedian(result.local_cn), 2),
                num(np.nanmax(result.local_cn), 2),
                "数值越大，局部设计矩阵越病态",
            ]
        )
    if result.max_vdp is not None:
        local_rows.append(
            [
                "最大方差分解比例",
                num(np.nanmedian(result.max_vdp), 3),
                num(np.nanmax(result.max_vdp), 3),
                "接近 1 表示存在明显共线性",
            ]
        )
    local_html = (
        _html_table(["指标", "中位数", "最大值", "说明"], local_rows, "compact")
        if local_rows
        else '<p class="muted">本次未计算局部共线性（样本量过大或模型不支持）。</p>'
    )

    moran = result.moran or {}
    moran_html = (
        f'<div class="note"><b>残差 Moran\'s I = {num(moran.get("i"))}</b>，'
        f'p = {num(moran.get("p"))}（{html.escape(str(moran.get("label", "—")))}）。'
        "使用 KNN 空间权重与置换检验；p 值不显著并不等同于模型设定正确。</div>"
        if moran.get("i") is not None
        else '<p class="muted">未计算残差空间自相关。</p>'
    )

    warnings_html = ""
    if result.warnings:
        warnings_html = '<section><h2>数据与解释提示</h2><ul class="warnlist">'
        warnings_html += "".join(f"<li>{html.escape(w)}</li>" for w in result.warnings)
        warnings_html += "</ul></section>"

    chart_html = ""
    chart_titles = {
        "fit": "观测值 vs 拟合值",
        "resid": "残差分布",
        "coef": "局部系数分布",
        "bandwidth": "变量带宽",
    }
    for key, title in chart_titles.items():
        if charts.get(key):
            b64 = base64.b64encode(charts[key]).decode("ascii")
            chart_html += (
                f'<figure><img src="data:image/png;base64,{b64}" alt="{html.escape(title)}">'
                f"<figcaption>{html.escape(title)}</figcaption></figure>"
            )

    equation = f"{html.escape(spec.y_name)} = β₀(u,v)"
    for name in spec.x_names:
        equation += f" + β<sub>{html.escape(name)}</sub>(u,v)·{html.escape(name)}"

    log_html = ""
    if result.log:
        log_html = (
            "<details><summary>计算日志</summary><pre>"
            + html.escape("\n".join(result.log))
            + "</pre></details>"
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MGWR Studio 报告 · {html.escape(spec.y_name)}</title>
<style>
:root {{
  --ink:#0f172a; --muted:#64748b; --line:#e2e8f0; --bg:#f8fafc;
  --blue:#2563eb; --teal:#0d9488; --amber:#d97706;
}}
* {{ box-sizing: border-box; }}
body {{
  margin:0; color:var(--ink); background:var(--bg);
  font-family: "Microsoft YaHei UI","Microsoft YaHei","PingFang SC",
               "Noto Sans CJK SC","Segoe UI",Arial,sans-serif;
  line-height:1.65;
}}
.wrap {{ max-width:1180px; margin:0 auto; padding:28px 26px 46px; }}
header {{
  background: linear-gradient(135deg,#0f172a 0%,#12324a 55%,#0e7490 100%);
  color:#fff; border-radius:18px; padding:30px 34px; margin-bottom:22px;
  box-shadow:0 18px 40px rgba(15,23,42,.15);
}}
header .eyebrow {{ letter-spacing:.16em; font-size:12px; opacity:.72; text-transform:uppercase; }}
header h1 {{ margin:6px 0 6px; font-size:30px; font-weight:650; }}
header p {{ margin:4px 0; opacity:.82; }}
.equation {{ margin-top:12px; font-family:Consolas,monospace; font-size:13px; opacity:.88; }}
.kpis {{ display:grid; grid-template-columns:repeat(6,1fr); gap:12px; margin:20px 0 4px; }}
.kpi {{ background:#fff; border:1px solid var(--line); border-radius:12px; padding:14px 15px; }}
.kpi-label {{ color:var(--muted); font-size:12px; }}
.kpi-value {{ font-size:23px; font-weight:650; margin:2px 0; }}
.kpi-hint {{ color:var(--muted); font-size:11px; }}
section {{ background:#fff; border:1px solid var(--line); border-radius:14px; padding:20px 22px; margin:18px 0; }}
h2 {{ font-size:17px; margin:0 0 12px; }}
h3 {{ font-size:14px; margin:18px 0 8px; }}
table {{ width:100%; border-collapse:collapse; font-size:12.5px; }}
th {{ text-align:left; background:#f1f5f9; color:#334155; font-weight:600; }}
th,td {{ border-bottom:1px solid var(--line); padding:7px 9px; vertical-align:top; }}
tr:last-child td {{ border-bottom:0; }}
table.compact td:first-child {{ white-space:nowrap; }}
.muted {{ color:var(--muted); }}
.note {{ background:#f0f9ff; border:1px solid #bae6fd; border-radius:10px; padding:11px 13px; font-size:12.5px; }}
.warnlist {{ margin:0; padding-left:20px; }}
.warnlist li {{ margin:5px 0; }}
.figures {{ display:grid; grid-template-columns:repeat(2,1fr); gap:16px; }}
figure {{ margin:0; border:1px solid var(--line); border-radius:12px; overflow:hidden; background:#fff; }}
figure img {{ width:100%; display:block; }}
figcaption {{ padding:8px 11px; color:var(--muted); font-size:12px; border-top:1px solid var(--line); }}
pre {{ background:#0f172a; color:#e2e8f0; padding:14px; border-radius:10px; overflow:auto; font-size:11.5px; }}
details summary {{ cursor:pointer; color:var(--muted); }}
footer {{ color:var(--muted); font-size:11.5px; text-align:center; margin-top:24px; }}
@media (max-width:900px) {{
  .kpis {{ grid-template-columns:repeat(3,1fr); }}
  .figures {{ grid-template-columns:1fr; }}
}}
@media print {{
  body {{ background:#fff; }}
  .wrap {{ max-width:none; padding:0; }}
  section, .kpi {{ break-inside:avoid; }}
  header {{ box-shadow:none; }}
}}
</style>
</head>
<body>
<div class="wrap">
<header>
  <div class="eyebrow">MGWR Studio · Model Report</div>
  <h1>{html.escape(spec.y_name)} 的空间回归结果</h1>
  <p>{html.escape(result.model_label)} · {html.escape(spec.kernel_label)} ·
  {html.escape(spec.criterion)} · 带宽 {html.escape(result.bandwidth_text())}</p>
  <p>样本 n={result.n} · 自变量 {len(spec.x_names)} 个 · 用时 {result.runtime:.1f} 秒 · {generated}</p>
  <div class="equation">{equation}</div>
</header>
<div class="kpis">{kpi_html}</div>

<section>
  <h2>模型设定与数据</h2>
  {settings_html}
</section>

<section>
  <h2>带宽与有效参数</h2>
  <p class="muted">自适应核的带宽单位为邻居数；固定核的单位为{html.escape(result.coord_unit)}。MGWR 为每个系数单独搜索带宽。</p>
  {bandwidth_html}
</section>

<section>
  <h2>局部系数摘要</h2>
  {coef_html}
  <p class="muted">显著比例按各变量的校正 t 临界值计算；MGWR 使用变量级校正，GWR 使用全局校正。</p>
</section>

<section>
  <h2>模型对比与诊断</h2>
  <div class="figures" style="grid-template-columns:1fr 1fr;">
    <div><h3>全局 OLS 对比</h3>{compare_html}</div>
    <div><h3>全局 VIF</h3>{vif_html}</div>
  </div>
  <h3>局部共线性</h3>
  {local_html}
  <h3>残差空间自相关</h3>
  {moran_html}
</section>

<section>
  <h2>图表</h2>
  <div class="figures">{chart_html}</div>
</section>

{warnings_html}
<section>
  <h2>方法与复现说明</h2>
  <p class="muted">
  本报告由 QGIS 插件 MGWR Studio 生成。模型使用 <code>mgwr</code> Python 包估计；
  自适应核以邻居数定义带宽，固定核以{html.escape(result.coord_unit)}定义带宽。
  地理坐标系图层会先投影到以数据中心为原点的 AEQD 本地等距投影，仅用于距离计算，
  输出几何保持原坐标系。MGWR 的局部推断采用变量级校正 t 临界值，不能按普通 OLS 的
  p 值解释。系数地图表达的是空间非平稳关系，不建议直接外推到样本范围之外。
  </p>
  {log_html}
</section>

<footer>
  MGWR Studio · 输出时间 {generated} · 结果图层、CSV 与 GeoPackage 可在 QGIS 中继续编辑与制图
</footer>
</div>
</body>
</html>
"""


def write_html_report(result: ModelResult, path: str) -> str:
    charts = ensure_charts(result)
    text = build_html_report(result, charts)
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def export_feature_csv(result: ModelResult, path: str) -> str:
    specs = field_specs(result)
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow([spec["name"] for spec in specs])
        for i in range(result.n):
            writer.writerow([field_value(spec, i) for spec in specs])
    return path
