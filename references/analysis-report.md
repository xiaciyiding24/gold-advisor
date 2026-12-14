# 生成分析报告功能详解（v1.4.0）

实现：`gold_advisor/analysis_report.py`；CLI：`gold_cli.py analysis-report`；
MCP：`build_analysis_report`。本功能输出**纯文本**，不生成二进制文件，
与原 `report`（Word/PDF/PPT）并列、互不影响。

## 1. 固定四段结构

| 段落 | 字段 |
|---|---|
| 数据概览 | 标的、数据来源、来源类型、数据质量、数据日期、数据行数 |
| 关键指标 | 样本区间、样本数、最新值、区间收益、年化波动率（日收益标准差×√244）、最大回撤、成交量均值（若有） |
| 趋势与异常 | 趋势判断（近 N 日均值 vs 全样本均值，±0.5% 阈值）、单日涨跌 >2.5×均值的异常点、>7 天的日期缺口 |
| 结论与建议 | 基于样本数与趋势的谨慎结论 + 数据质量披露 + 数据清洗提示（明确非投资建议） |

四段顺序固定为 `数据概览 → 关键指标 → 趋势与异常 → 结论与建议`，
由 `section_order` 字段给出，便于程序化校验。

## 2. 输出格式

| fmt | 说明 |
|---|---|
| `text` | 分节纯文本，可直接贴进回答（默认） |
| `table` | Markdown 表格，四段各一张（项目 / 内容） |
| `chart_description` | 图表**文字描述**：走势折线图、收益分布直方图、回撤曲线、成交量柱状图；明确说明不生成图片 |

`format` 参数作为历史别名保留；同时传 `fmt` 与 `format` 时以 `fmt` 为准。

## 3. 输入参数

`rows` / `data`（行数组，键兼容 `date/datetime/日期`、`close/收盘/price`、
`vol/volume/成交量`）、`source_type`、`source`、`data_quality`、`as_of`、
`instrument`、`fmt`、`warn_empty`。
MCP 的 `rows` 为 JSON 数组字符串。

## 4. 异常与空数据处理

- 无有效收盘价 → `ok=false`，四段仍返回且标注"数据不足"，`empty_reason` 写明原因；
- 部分行缺收盘价 → 逐行跳过，`warnings` 记录跳过行数；
- 非数值/NaN/Inf → 视为无效行，不参与指标计算；
- 数据质量为 stale/mock/none/local → 复用 `data_prices.quality_warning` 原文披露；
- 不支持的 `fmt` → 返回结构化错误，不抛异常。

原则：**指标必须可追溯到输入行**，不插值、不外推、不编造。

## 5. 权限与约束

本模块只读传入数据，不访问网络、不写文件、不产二进制，因此：
- 无额外权限要求；数据源阶段的权限/频率限制由 `data-acquisition.md` 约束；
- 不受 `~/.gold-advisor/outputs/` 输出目录权限影响；
- 若需落盘，调用方自行写入用户目录（禁止写 skill 包）。

## 6. 与现有功能衔接

```
获取数据 (acquire-data) ──rows──> 分析报告 (analysis-report, 纯文本快速预览)
                                      │
                                      └──> 用户回答 / MCP 返回 / 手工整理
原流程：fetch → factors → analyze → report (Word/PDF/PPT 正式文档) 不受影响
```

典型组合：先 `acquire-data --source-type file --path quotes.csv` 查看数据状态，
再 `analysis-report --source-type file --path quotes.csv --format table` 出表格版，
需要正式文档时仍走原 `report`。
