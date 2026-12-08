# MGWR Studio for QGIS

MGWR Studio 是一个面向 QGIS 的 **多尺度地理加权回归（MGWR）/ 地理加权回归（GWR）** 工作台。它把数据体检、带宽搜索、局部估计、系数制图、诊断图表和可复现报告整合在一个面板里。

> 适用于 QGIS 3.28+（当前已在 **QGIS 3.44.14 / Windows / Python 3.12** 上验证）。

---

## 功能亮点

| 模块 | 能力 |
|---|---|
| 数据 | 矢量图层、数值字段自动识别、按选择集建模、空值/空几何 listwise 清洗、重复坐标提示 |
| 坐标 | 投影坐标系直接计算距离；经纬度图层自动投影到数据中心 AEQD（米），输出几何保持原坐标系 |
| 模型 | MGWR 多尺度、GWR 单尺度；自适应/固定 × 双平方/高斯/指数核 |
| 带宽 | AICc / AIC / BIC / CV；可自定义邻居数或距离范围；可调并行进程数 |
| 结果 | R²、调整 R²、AICc、RMSE、有效参数、变量带宽、ENP_j、校正 t 临界值、系数摘要 |
| 诊断 | 全局 OLS 对比、VIF、局部 VIF（GWR）、局部条件数、方差分解比例、残差 Moran's I 置换检验 |
| 制图 | 一键生成结果内存图层；残差、局部 R²、系数、t 值、局部 VIF 等字段可直接分级渲染 |
| 可视化 | 观测-拟合散点、残差分布、局部系数分布、变量带宽图（matplotlib 生成） |
| 输出 | 单文件 HTML 报告（图表内嵌）、逐要素 CSV（UTF-8 BOM）、GeoPackage 结果图层、摘要复制 |
| 体验 | 独立计算进程（界面不冻结）、进度与耗时、真正可取消、字段搜索、上次变量配置记忆、依赖状态检查、中文界面 |

---

## 安装

### 方式 A：从文件夹安装（开发模式）

把整个 `mgwr_studio` 文件夹放到当前 QGIS 配置的插件目录：

```
C:\Users\<用户名>\AppData\Roaming\QGIS\QGIS3\profiles\default\python\plugins\mgwr_studio
```

确认 `metadata.txt` 位于该文件夹根目录，然后在 QGIS 的 **插件 → 管理并安装插件 → 已安装** 中启用 **MGWR Studio**，或重启 QGIS。

### 方式 B：从 ZIP 安装

1. 生成/获取 `mgwr_studio.zip`（压缩包内顶层必须是 `mgwr_studio/` 文件夹）。
2. QGIS：**插件 → 管理并安装插件 → 从 ZIP 安装**。
3. 启用 **MGWR Studio**。

### 依赖

需要 QGIS 自带 Python 环境中的以下包：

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

安装后重启 QGIS。插件右上角菜单 → **检查依赖** 可以查看版本状态。

---

## 使用流程

1. 点击工具栏的 **MGWR Studio** 图标，或按 `Ctrl+Shift+M` 打开面板。
2. 选择矢量图层；面板会显示要素数、CRS、几何类型和数值字段数。
3. 选择因变量；勾选自变量（支持字段搜索、全选、清空）。
4. 选择模型与空间核：
   - **MGWR**：每个变量独立带宽，适合探索不同尺度；
   - **GWR**：所有变量共享带宽，速度快，适合做基准；
   - **自适应核**：带宽单位为邻居数，适合分布不均匀的样本；
   - **固定核**：带宽单位为地图距离，适合规则网格或连续覆盖数据。
5. 需要时展开 **高级设置**：标准化自变量、自定义带宽范围、并行进程、局部共线性、结果图层和自动配色。
6. 点击 **运行模型**。计算在独立的 Python 子进程中进行，QGIS 界面保持可操作；状态栏显示阶段与耗时，点击 **取消** 会终止子进程（包括带宽搜索阶段）。
7. 完成后自动打开 **结果中心**：
   - **概览**：模型设定、带宽、有效参数；
   - **系数**：系数分布摘要与显著比例；
   - **诊断**：全局 OLS 对比、VIF、局部共线性、Moran's I；
   - **图表**：四张诊断图；
   - **日志**：计算日志与元数据。
8. 在结果中心上方可 **建立/定位结果图层**、切换 **地图字段** 并渲染，或导出 **HTML 报告**、**逐要素 CSV**、**GeoPackage 结果图层**。

---

## 结果图层字段

| 字段 | 含义 |
|---|---|
| `src_fid` | 源要素 ID |
| `obs_y` / `fit_y` / `resid` | 观测值 / 拟合值 / 残差 |
| `z_resid` | 标准化残差（z-score） |
| `local_r2` | 局部 R²（仅 GWR） |
| `influ` / `cooksd` | 影响值 / Cook's D（仅 GWR） |
| `local_cn` | 局部条件数 |
| `max_vdp` | 最大方差分解比例 |
| `vif_<变量>` | 局部 VIF（仅 GWR） |
| `b_<变量>` | 局部系数（`b_Intercept` 为截距） |
| `t_<变量>` | 局部 t 值 |

字段名使用 ASCII 以保证 GeoPackage/Shapefile 兼容；中文含义保存在字段 **别名（Alias）** 中。

---

## 方法说明与限制

- 使用 [`mgwr`](https://github.com/pysal/mgwr) 2.2.1 估计；GWR/MGWR 的带宽搜索和推断由该库完成。
- 地理坐标系图层会建立以数据中心为原点的 **AEQD 本地等距投影**，仅用于空间权重计算；结果几何仍为原坐标系。
- MGWR 的多带宽推断 **不提供单一局部 R²**，这是方法限制；GWR 提供局部 R²。
- 显著性比例基于各变量的校正 t 临界值：MGWR 使用变量级校正，GWR 使用全局校正。不要把局部 t 值当作普通 OLS 的 p 值。
- 局部共线性在样本量 > 5000 时自动跳过以控制耗时。
- 残差 Moran's I 使用 KNN（k=min(8, n-1)）行标准化权重和 499 次置换，仅作为空间结构提示。
- 系数地图是探索性结果，不建议外推到样本范围之外。

---

## 开发与测试

项目结构：

```text
mgwr_studio/
├─ __init__.py            # QGIS classFactory
├─ plugin.py              # 生命周期、子进程编排
├─ metadata.txt
├─ core/
│  ├─ data.py             # 图层读取、清洗、坐标处理、VIF
│  ├─ engine.py           # MGWR/GWR 计算与诊断
│  ├─ types.py            # 数据结构
│  ├─ fields.py           # 结果字段定义
│  ├─ report.py           # 图表、HTML、CSV
│  ├─ worker_cli.py       # 子进程入口
│  └─ deps.py             # 依赖检查
├─ ui/
│  ├─ dock.py             # 主面板
│  ├─ results.py          # 结果中心
│  ├─ layer_builder.py    # 结果图层与分级配色
│  ├─ process_runner.py   # QProcess 独立计算进程
│  ├─ styles.py           # QSS 与组件
│  └─ help.py             # 使用说明
└─ resources/icon.svg
```

本机验证结果（180 个合成点，3 个自变量，自适应双平方，AICc）：

- GWR：R² = 0.928，调整 R² = 0.920，AICc = 150.06，带宽 = 96 个邻居；
- MGWR：R² = 0.923，调整 R² = 0.917，AICc = 151.69，变量带宽 70–179 个邻居；
- 结果图层、四张图表、HTML 报告、CSV 与 GeoPackage 导出均已跑通。

环境：QGIS 3.44.14-Solothurn，Python 3.12.14，mgwr 2.2.1，libpysal 4.15.1，spglm 1.1.0，matplotlib 3.11.1。

---

## 故障排查

| 现象 | 处理 |
|---|---|
| 右上角显示“依赖缺失” | 在 QGIS Python 控制台执行上面的 pip 命令，重启 QGIS；菜单 → 检查依赖 |
| 运行按钮灰色 | 检查是否已选因变量/自变量、样本量是否满足 `2(k+1)+2`、字段是否共线 |
| 带宽搜索很久 | 先用 GWR 或减少变量；MGWR 需要为每个变量单独搜索；可提高并行进程数 |
| 结果图层没有配色 | 在结果中心选择“地图字段”→ 点击“渲染”；或在图层属性中手动设置 |
| 中文图表出现方框 | 确保 Windows 字体目录可用；插件会自动选择 Microsoft YaHei / SimHei / Noto Sans CJK |
| 安装后看不到插件 | 确认插件目录层级正确（`.../plugins/mgwr_studio/metadata.txt`），并在插件管理器中启用 |

---

## License

MGWR Studio 以 **GNU General Public License v2.0 or later** 发布，详见 `LICENSE`。
源码仓库：<https://github.com/zhao123114514/plugin>。`mgwr`、`libpysal`、`spglm`
等依赖遵循其各自许可证。
