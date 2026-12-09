"""内置使用说明窗口。"""

from __future__ import annotations

from qgis.PyQt.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QTextBrowser,
    QVBoxLayout,
)


HELP_HTML = """
<h2>MGWR Studio 使用指南</h2>
<p>MGWR Studio 把多尺度地理加权回归（MGWR）和地理加权回归（GWR）的完整流程放进一个 QGIS 面板：数据体检 → 带宽搜索 → 局部估计 → 系数制图 → 诊断与报告。</p>

<h3>1. 准备数据</h3>
<ul>
  <li>选择一个矢量图层。点图层最合适；线/面图层会用几何质心作为回归位置。</li>
  <li>因变量和自变量必须是数值字段。含空值、空几何的记录会被自动剔除，并在结果中注明。</li>
  <li>地理坐标系（经纬度）图层会自动投影到以数据中心为原点的本地等距投影（AEQD，米）来计算空间权重；输出几何仍保持原坐标系。</li>
  <li>如果只想分析部分要素，先在地图或属性表中选中它们，再勾选“仅使用选中要素”。</li>
</ul>

<h3>2. 选择模型</h3>
<ul>
  <li><b>MGWR</b>：每个系数拥有独立带宽，能识别不同变量在不同空间尺度上起作用，计算较慢，是默认选择。</li>
  <li><b>GWR</b>：所有系数共享一个带宽，速度快，适合作为 MGWR 的基准或快速探索。</li>
  <li><b>空间核</b>：自适应核的带宽单位是“邻居数”，适合样本分布不均匀；固定核的带宽单位是地图距离，适合规则网格或连续覆盖数据。</li>
  <li><b>带宽准则</b>：AICc 是常用默认；AIC/BIC 更偏向简洁模型；CV 适合预测导向的探索。</li>
</ul>

<h3>3. 结果解读</h3>
<ul>
  <li>结果窗口提供 R²、调整 R²、AICc、RMSE、有效参数、带宽、系数摘要、全局 OLS 对比、VIF、局部共线性和残差 Moran's I。</li>
  <li>系数地图表达空间非平稳关系：同一个自变量在不同位置可能有不同方向或强度。不要直接把局部系数外推到样本范围之外。</li>
  <li>MGWR 的多带宽推断不提供单一局部 R²；这是方法本身的限制，不是计算失败。GWR 会提供局部 R²。</li>
  <li>残差 Moran's I 显著为正时，说明还有空间结构未被解释，可以考虑加入空间变量、改变核或检查尺度。</li>
</ul>

<h3>4. 输出</h3>
<ul>
  <li><b>结果图层</b>：包含观测值、拟合值、残差、局部 R²（GWR）、局部 VIF（GWR）、各变量系数与 t 值，可直接在 QGIS 中继续制图。</li>
  <li><b>HTML 报告</b>：适合存档、分享或放进论文附录；图表已内嵌，单文件即可打开。</li>
  <li><b>CSV</b>：逐要素结果，UTF-8 BOM 编码，Excel 可直接打开。</li>
  <li><b>GeoPackage</b>：把结果内存图层导出为独立文件，便于保存和分享。</li>
</ul>

<h3>5. 常见问题</h3>
<ul>
  <li><b>依赖缺失</b>：在 QGIS Python 环境中安装 <code>mgwr</code>。本插件已在当前环境安装 mgwr 2.2.1。</li>
  <li><b>带宽搜索很久</b>：MGWR 要为每个变量单独搜索带宽，样本量大时耗时明显。可先用 GWR 检查数据，或减少变量。</li>
  <li><b>系数符号和全局回归相反</b>：局部模型允许系数随位置变化，也可能出现共线性导致的符号翻转；请结合 VIF、局部条件数和系数地图判断。</li>
  <li><b>结果图层字段名是英文</b>：为了保证 GeoPackage/Shapefile 兼容性，字段名使用 ASCII；中文字段含义保存在字段别名（Alias）中。</li>
</ul>

<p style="color:#64748b">提示：本插件的结果用于探索与解释，正式研究请报告带宽选择准则、核函数、样本清洗规则和空间权重设定。</p>
"""


class HelpDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("MGWR Studio · 使用指南")
        self.resize(720, 620)
        layout = QVBoxLayout(self)
        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        browser.setHtml(HELP_HTML)
        layout.addWidget(browser, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)


def show_help(parent=None) -> None:
    dialog = HelpDialog(parent)
    dialog.exec_()
