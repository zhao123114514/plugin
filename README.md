# MGWR Studio

[![QGIS](https://img.shields.io/badge/QGIS-3.28%2B-2f7d32.svg)](https://qgis.org/)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776ab.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-GPL--2.0--or--later-blue.svg)](LICENSE)
[![Status](https://img.shields.io/badge/status-ready%20for%20QGIS%20plugin%20submission-f59e0b.svg)](#)

MGWR Studio 是一个面向 QGIS 的 **多尺度地理加权回归（MGWR）/ 地理加权回归（GWR）** 工作台。它把数据体检、带宽搜索、局部估计、系数制图、诊断图表和可复现报告整合在一个面板里。

> 当前版本：**1.0.1** · 已在 **QGIS 3.44.14 / Windows / Python 3.12** 上完成端到端验证。

![QGIS 中的 MGWR Studio](docs/qgis_panel.png)

## 核心特性

| 模块 | 能力 |
|---|---|
| 数据 | 矢量图层、数值字段自动识别、按选择集建模、空值/空几何清洗、重复坐标提示 |
| 坐标 | 投影坐标系直接计算距离；经纬度图层自动投影到数据中心 AEQD（米），输出几何保持原坐标系 |
| 模型 | MGWR 多尺度、GWR 单尺度；自适应/固定 × 双平方/高斯/指数核 |
| 带宽 | AICc / AIC / BIC / CV；可自定义邻居数或距离范围；可调并行进程数 |
| 结果 | R²、调整 R²、AICc、RMSE、有效参数、变量带宽、ENP_j、校正 t 临界值、系数摘要 |
| 诊断 | 全局 OLS 对比、VIF、局部 VIF（GWR）、局部条件数、方差分解比例、残差 Moran's I 置换检验 |
| 制图 | 一键结果图层；残差、局部 R²、系数、t 值、局部 VIF 等字段可切换分级渲染 |
| 可视化 | 观测-拟合散点、残差分布、局部系数分布、变量带宽图 |
| 输出 | HTML 报告（图表内嵌）、逐要素 CSV、GeoPackage 结果图层、摘要复制 |
| 体验 | 独立计算进程（界面不冻结）、进度与耗时、真正可取消、字段搜索、配置记忆、中文界面 |

## 截图

![结果概览](docs/results_overview.png)

![结果图表](docs/results_charts.png)

更多输出：

- [HTML 报告示例](docs/MGWR_报告示例.html)
- [逐要素 CSV 示例](docs/MGWR_逐要素结果示例.csv)

## 安装

### 方式 A：从 GitHub 的 ZIP 安装（推荐）

1. 下载 [dist/mgwr_studio_v1.0.1.zip](dist/mgwr_studio_v1.0.1.zip)。
2. QGIS：**插件 → 管理并安装插件 → 从 ZIP 安装**。
3. 启用 **MGWR Studio**，或按 `Ctrl+Shift+M` 打开。

### 方式 B：从源码安装（开发模式）

```bash
git clone https://github.com/zhao123114514/plugin.git
```

把仓库中的 `mgwr_studio` 文件夹复制到当前 QGIS 配置的插件目录：

```text
Windows:
C:\Users\<用户名>\AppData\Roaming\QGIS\QGIS3\profiles\default\python\plugins\mgwr_studio

Linux:
~/.local/share/QGIS/QGIS3/profiles/default/python/plugins/mgwr_studio
```

确认 `metadata.txt` 位于 `mgwr_studio/` 根目录，然后在 QGIS 插件管理器中启用。

### 依赖

需要 QGIS Python 环境中的以下包：

```text
mgwr>=2.2.0
libpysal
spglm
matplotlib
numpy
scipy
```

在 QGIS 的 **Python 控制台**中执行：

```python
import sys, subprocess
subprocess.check_call([sys.executable, "-m", "pip", "install", "mgwr"])
```

安装后重启 QGIS。插件右上角菜单 → **检查依赖** 可查看状态。

## 快速开始

1. 加载点/线/面矢量图层，打开 MGWR Studio。
2. 选择因变量；勾选自变量（支持搜索、全选、清空）。
3. 选择模型：**MGWR** 每个变量独立带宽；**GWR** 共享带宽。
4. 选择空间核与带宽准则；默认 `自适应 · 双平方` + `AICc`。
5. 点击 **运行模型**。计算在独立进程中执行，界面保持响应；可随时取消。
6. 在结果中心查看概览、系数、诊断、图表和日志；建立结果图层、切换地图字段并导出。

## 输出图层

| 字段 | 含义 |
|---|---|
| `src_fid` | 源要素 ID |
| `obs_y` / `fit_y` / `resid` | 观测值 / 拟合值 / 残差 |
| `z_resid` | 标准化残差 |
| `local_r2` | 局部 R²（仅 GWR） |
| `influ` / `cooksd` | 影响值 / Cook's D（仅 GWR） |
| `local_cn` | 局部条件数 |
| `max_vdp` | 最大方差分解比例 |
| `vif_<变量>` | 局部 VIF（仅 GWR） |
| `b_<变量>` | 局部系数（`b_Intercept` 为截距） |
| `t_<变量>` | 局部 t 值 |

字段名使用 ASCII 以保证 GeoPackage/Shapefile 兼容；中文含义保存在字段别名中。

## 项目结构

```text
plugin/
├─ README.md
├─ LICENSE
├─ CHANGELOG.md
├─ build_release.py          # 生成可上传 QGIS 官网的 ZIP
├─ mgwr_studio/              # 插件源码（QGIS 插件根目录）
│  ├─ metadata.txt
│  ├─ plugin.py
│  ├─ core/
│  ├─ ui/
│  ├─ resources/
│  └─ README.md
├─ docs/                     # 截图与示例输出
└─ dist/                     # 发布 ZIP
```

## 构建发布包

```bash
python build_release.py
```

输出：

```text
dist/mgwr_studio_v1.0.1.zip
```

`build_release.py` 会从 `metadata.txt` 读取版本号；修改版本后无需改脚本。

ZIP 顶层为 `mgwr_studio/`，包含 `metadata.txt`、`__init__.py` 和全部运行文件，可直接用于 QGIS 官网或本地“从 ZIP 安装”。

## 提交 QGIS 官方插件仓库

本仓库版本已补齐官网要求的元数据：

```ini
repository=https://github.com/zhao123114514/plugin
tracker=https://github.com/zhao123114514/plugin/issues
homepage=https://github.com/zhao123114514/plugin
```

上传时使用 `dist/mgwr_studio_v1.0.1.zip`，在 [plugins.qgis.org 上传页](https://plugins.qgis.org/plugins/add/) 提交并等待审核/安全扫描。

## 方法说明与限制

- MGWR 的多带宽推断不提供单一局部 R²，这是方法限制；GWR 提供局部 R²。
- 显著性比例基于校正 t 临界值：MGWR 使用变量级校正，GWR 使用全局校正。
- 样本量 > 5000 时自动跳过局部共线性诊断以控制耗时。
- 结果图层是 QGIS 内存图层，关闭工程时可能提示 scratch 图层；可用 **导出图层** 保存为 GeoPackage。
- 当前版本面向 QGIS 3.x / Qt5（`supportsQt6=False`），QGIS 4 / Qt6 迁移尚未完成。
- 系数地图属于探索性结果，不建议外推到样本范围之外。

## 环境验证

- QGIS 3.44.14-Solothurn
- Python 3.12.14
- mgwr 2.2.1
- libpysal 4.15.1
- spglm 1.1.0
- matplotlib 3.11.1

180 个合成点、3 个自变量、自适应双平方、AICc 的验证结果：

| 模型 | R² | 调整 R² | AICc | 带宽 |
|---|---:|---:|---:|---|
| GWR | 0.928 | 0.920 | 150.06 | 96 个邻居 |
| MGWR | 0.923 | 0.917 | 151.69 | 70–179 个邻居 |

## License

GNU General Public License v2.0 or later，详见 [LICENSE](LICENSE)。

## Contact

- Issues: <https://github.com/zhao123114514/plugin/issues>
- Email: 2944187035@qq.com

---

## English

MGWR Studio is a QGIS plugin for multiscale geographically weighted regression (MGWR) and geographically weighted regression (GWR). It provides data diagnostics, bandwidth search, local estimation, coefficient mapping, model diagnostics, charts, HTML reports, CSV and GeoPackage export. The computation runs in a separate Python process so the QGIS UI stays responsive. Install the ZIP from `dist/` via **Plugins → Manage and Install Plugins → Install from ZIP**.
