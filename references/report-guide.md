# 报告生成（report-guide）

三种格式：Word(.docx) / PDF(.pdf) / PPT(.pptx)；三种深度：
`quick`(5-8页) / `standard`(10-15页，默认) / `deep`(20+页)。

## 中文防乱码（非 negotiable 的工程约定）

- **Word**: python-docx，逐 run 写 `w:rFonts w:eastAsia`（微软雅黑），
  Normal 样式兜底再设一次（防表格漏设）。
- **PPT**: python-pptx，run 级同时写 `a:latin + a:ea` 双字体节点；
  16:9；正文 13.5-14pt；每页 bullets ≤ 28 条；表格 >12 行截断（防溢出）。
- **PDF**: reportlab 注册 `C:\Windows\Fonts\msyh.ttc`（subfontIndex=0）内嵌；
  找不到字体文件 → 抛 FontNotFound 带指引，**绝不静默产乱码**；
  文本 XML escape。
- **图表**: matplotlib Agg 后端，rcParams 注入中文字体候选链
  （Microsoft YaHei→SimHei→…）+ `axes.unicode_minus=False`（防负号乱码）；
  PNG 先落盘再嵌入；**单图失败只跳过不拖垮导出**。
- 字体候选链可用环境变量 `GOLD_ADVISOR_CN_FONT` 覆盖。

## 报告结构

结构由 `gold_advisor/reports_document.py` 的 `build_document` 生成
（中文序号随分标的数量递增）。**没有独立封面节**——Word/PDF 把标题行
（标题 + 副标题：版本 ｜ 深度 ｜ 生成时间）放在首页顶部，PPT 是独立封面页；
**也没有独立的技术面/波动率节**——扇形图与价格图嵌在分标的明细块里。

### 通用部分（所有深度都有）

1. **标题行** —— 标题 + 副标题（gold-advisor 版本 ｜ 深度 ｜ 生成时间）
2. **一、核心结论** —— 每个有效标的一句摘要：现价与币种、八因子总分与信号、
   1 个月方向与胜率、预期涨跌幅、P10~P90、置信度、失效位
   （有投研经理研判时追加"含投研经理研判"）
3. **二、市场快照** —— 表：标的 / 代码 / 现价 / 币种 / 数据日 / 模型可用 / 置信度
4. **三、八因子仪表盘（主标的）** —— 八因子表（因子 / 评分 / 状态 / 解读，
   注：总分、信号、数据覆盖度）+ 主标的的八因子评分条形图
5. **四、五、…、〈标的〉（〈IID〉）预测明细** —— 每个有效标的一节：
   - 因子摘要段（总分 / 信号 / 有效因子数 / 模型可用 / 置信度 / 投研经理 rationale）
   - 分周期预测表（周期 / 方向 / 预期 / P10 / P50 / P90 / 胜率 / 目标区间）
   - 分周期预测扇形图（P10~P90）
   - 失效位（若有 invalidation.level）
   - 投研经理研判（h2，若有 pm_review：rationale + 风险列表 + 少数派异议）
   - 口径说明（若该标的是代理口径，如纸黄金）

### 深度差异

- **quick** = 通用部分 + 附录（**不含长史背景**）
- **standard** = quick + **N+、200年长史背景**（名义涨跌 / CAGR / 最大回撤 /
  通胀调整涨跌 + 固定价时代警示 + 200 年对数价格图 + 时代分段表）
- **deep** = standard + **央行购金专题**（近 15 年净购金表 + 央行购金图）
  + 每标的近期价格图 + **预测跟踪质量**（已复盘条数 / 方向命中率 /
  平均预测 vs 平均实现 + 分周期命中率表）

所有深度都以 **附录：数据源与免责声明** 收尾（数据源清单、1971 年前官价警示、
纸黄金代理口径、概率非承诺声明）。

## 输出位置

默认 `~/.gold-advisor/outputs/`（env GOLD_ADVISOR_OUTPUT_DIR 可覆盖）。
**禁止写入 skill 包内**——docx/pdf/pptx 是二进制，会被上传系统拒收（历史坑）。
文件名：`gold_report_<instruments>_<depth>_<YYYYMMDD_HHMM>.<ext>`。

## API

```python
from gold_advisor.reports_builder import build_report
paths = build_report(fmt="ppt", depth="deep",
                     instruments=["GC", "XAU"], include_charts=True)
```
`build_report` 内部先跑 pipeline.analyze_batch，再构建文档 IR
（统一中间表示），三端 exporter 各自消费同一 IR——格式间内容一致。
