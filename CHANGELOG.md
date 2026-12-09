# Changelog

## 1.0.1 — 2026-12-09

- 修复 QGIS 官方安全扫描问题：
  - 移除 `pickle`，子进程通信改为 JSON + NPZ；
  - 移除 `subprocess`/`taskkill`，取消计算改用 `QProcess` 终止；
  - `MD5` 改为 `SHA-256`；
  - 清理所有 `try/except/pass` 与 `try/except/continue`；
  - 新增 `.flake8` 配置，`flake8` 本地 0 告警。
- 保持 1.0.0 的全部功能不变。

## 1.0.0 — 2026-12-08

- 初始版本。
- 支持 MGWR / GWR，自适应与固定核，AICc/AIC/BIC/CV 带宽准则。
- 数据体检：数值字段识别、选择集、空值/空几何清洗、重复坐标提示、VIF 与完全共线性检查。
- 地理坐标系自动 AEQD 投影；输出几何保持原坐标系。
- 结果中心：指标卡、系数摘要、全局 OLS 对比、局部共线性、残差 Moran's I、四张图表、日志。
- 结果图层与分级配色；残差、局部 R²、系数、t 值、局部 VIF 字段。
- HTML 报告、逐要素 CSV、GeoPackage 导出。
- 独立 Python 子进程计算，支持真正取消，QGIS 界面不冻结。
- 中文界面、字段搜索、配置记忆、依赖状态检查。
