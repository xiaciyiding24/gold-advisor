# CLI 命令速查

> 对应版本：gold-advisor v1.3.0 ｜ 入口：`scripts/gold_cli.py`、
> `scripts/kb_cli.py`、`scripts/preflight.py`、`scripts/mcp_server.py`

## 零、先做环境探测

```bash
python scripts/preflight.py
```

本机 `python` 可能指向不含依赖的解释器（LibreOffice / Anaconda / Store 版）。
preflight 会给出**可直接粘贴执行**的命令前缀。以下命令统一写作
`<PY>`，请替换为探测输出的前缀（例如
`& "C:\Users\<你>\AppData\Local\Programs\Python\Python311\python.exe"`）。

---

## 一、gold_cli.py（分析主入口）

```bash
<PY> scripts/gold_cli.py <子命令> [参数]
```

### fetch —— 拉取行情历史

```bash
<PY> scripts/gold_cli.py fetch --instruments GC,XAU --days 120 --refresh
```

| 参数 | 默认 | 说明 |
|---|---|---|
| `--instruments` | 全部主标的 | 逗号分隔的标的 ID |
| `--days` | 250 | 历史回看自然日（实际按缓存桶归一：60/120/400/600/1000/2000） |
| `--refresh` | 关 | 绕过磁盘缓存强制重拉 |

输出每标的的 `rows` / `source` / `as_of`；失败原因列在 `backend_errors`。
`source=sample` 表示已退到假数据，**结论不可用于投资决策**。

### quote —— 实时/最近收盘报价

```bash
<PY> scripts/gold_cli.py quote --instruments XAU,GC
```

走 `quote_backends` 链（东财 → 新浪 → 腾讯 → gold-api → yfinance → 本地库 → 样例）。

### factors —— 八因子打分

```bash
<PY> scripts/gold_cli.py factors --instruments GC --json
```

输出 `total`（-100~100 加权总分）、`signal`（看多/中性/看空）、
`data_coverage`（数据完整度）、逐因子 `score`/`note`/`data_ok`。

> `data_coverage < 50%` 时，必须告知用户"因子数据覆盖不足，结论以技术面为主"。

### analyze —— 完整分析（因子 + 预测 + 存证）

```bash
<PY> scripts/gold_cli.py analyze --instruments GC,XAU --mc-paths 500
<PY> scripts/gold_cli.py analyze --instruments GC --horizons 1w,1m --no-save
<PY> scripts/gold_cli.py analyze --instruments GC --pm-rationale "实际利率下行，看多"
```

| 参数 | 默认 | 说明 |
|---|---|---|
| `--instruments` | 全部主标的 | |
| `--horizons` | 1w,1m,3m,6m,1y | 预测周期 |
| `--mc-paths` | 2000（config） | Monte Carlo 路径数；快速试跑用 500 |
| `--no-save` | 关 | 不写预测存证 |
| `--pm-rationale` | 空 | 投研经理结论摘要（存证用） |
| `--json` | 关 | 追加结构化 JSON 输出 |

输出核心字段：`direction` / `prob_up` / `expected_ret_pct` / `p10_pct`~`p90_pct` /
`target_range` / `invalidation.level` / `confidence` / `model_ests` / `weights`。

投研经理判断层走 Python API（见文末），CLI 的 `--pm-rationale` 只写摘要。

### history —— 200 年长史

```bash
<PY> scripts/gold_cli.py history --span 200y --live
```

| 参数 | 默认 | 说明 |
|---|---|---|
| `--span` | 200y | 回溯跨度 |
| `--live` | 关 | 拼接实时行情到长史尾部 |
| `--json` | 关 | |

输出名义/通胀调整收益、CAGR、最大回撤、最好/最差年份、覆盖时代清单。
**1971 年前为官价时代**，输出自动带 `fixed_price_warning`。

### track —— 预测存证 / 到期复盘 / 命中率

```bash
<PY> scripts/gold_cli.py track --limit 20                 # 最近存证
<PY> scripts/gold_cli.py track --stats --iid GC --horizon 1m   # 命中率 JSON
<PY> scripts/gold_cli.py track --iid GC --resolve 2712.5    # 手工复盘
```

### backtest —— walk-forward 回测

```bash
<PY> scripts/gold_cli.py backtest --horizon all --models technical,ensemble --save
```

| 参数 | 默认 | 说明 |
|---|---|---|
| `--instruments` | 全部主标的 | |
| `--horizon` | 1m | 1w/1m/3m/6m/1y/all |
| `--models` | technical,ensemble | technical/momentum/arima/ensemble |
| `--folds` | 6 | walk-forward 折数（样本不足自动折减） |
| `--lookback` | 600 | 本地库 + 行情合并回看天数 |
| `--save` | 关 | 结果落库 `backtest_stats` |

> **口径说明**：回测的 `ensemble` = 技术 + ARIMA（因子观点无法逐日重放，
> 不参与回测），与生产 ensemble 的因子权重不同，两者命中率不可直接对比。
> 长周期需要 `td×2+90` 根 K 线（1y 需 594+），样本不足会自动折减并标注。

### daily —— 每日例行

```bash
<PY> scripts/gold_cli.py daily
<PY> scripts/gold_cli.py daily --status
<PY> scripts/gold_cli.py daily --instruments GC --markdown --report
```

| 参数 | 默认 | 说明 |
|---|---|---|
| `--instruments` | 全部主标的 | |
| `--days` | 400 | 行情回看天数（与缓存桶对齐） |
| `--mc-paths` | 500 | 每日预测路径数（比 analyze 小，保证速度） |
| `--no-analyze` | 关 | 跳过当日新预测（只累积数据） |
| `--no-refresh` | 关 | 允许读缓存（默认强刷） |
| `--show` | 8 | 复盘明细展示条数 |
| `--markdown` | 关 | 跟进分析另存 markdown |
| `--report` / `--report-format` / `--report-depth` | 关 / word / quick | 顺带生成报告 |
| `--status` | 关 | 只看状态不执行 |

执行链：**数据累积入库 → 到期预测自动复盘 → 当日新预测 → 跟踪质量总览
→（可选）markdown/报告**。建议每天跑一次；本地价格库是回测样本的来源。

### followup —— 跟进分析

```bash
<PY> scripts/gold_cli.py followup
<PY> scripts/gold_cli.py followup --no-auto --markdown
```

自动复盘（实现价优先取**到期日收盘价**）+ 分标的/分周期命中率 +
概率校准（预测胜率 vs 实际上涨率，分周期明细）。

### report —— 生成 Word/PDF/PPT

```bash
<PY> scripts/gold_cli.py report --format ppt --depth deep --instruments GC
```

| 参数 | 默认 | 说明 |
|---|---|---|
| `--format` | word | word / pdf / ppt |
| `--depth` | config(standard) | quick(5-8页) / standard(10-15页) / deep(20+页) |
| `--instruments` | 全部主标的 | |
| `--out` | `~/.gold-advisor/outputs/` | 输出目录，**必须在 skill 包外** |
| `--no-charts` | 关 | 不生成图表 |

产物：`<name>.docx|.pdf|.pptx` + 同名 `.meta.json`。
结构详见 `references/report-guide.md`。

---

## 二、kb_cli.py（知识库）

```bash
<PY> scripts/kb_cli.py add-target <名称> --type <类型> --path "<路径>" [--options k=v]
<PY> scripts/kb_cli.py list-targets
<PY> scripts/kb_cli.py write --iid GC [--target <名称>] [--what forecast,factors,summary]
<PY> scripts/kb_cli.py read --iid GC --target <名称>
<PY> scripts/kb_cli.py search --query "黄金" [--target <名称>]
<PY> scripts/kb_cli.py compare --iid GC --target <名称>
```

支持的 `--type`：ima / dify / obsidian / yuque / siyuan / flomo / notion /
markdown / sqlite / json / csv。凭证通过**环境变量**传入（详见
`references/knowledge-base.md`），`--options` 中的敏感键在
`list-targets` 输出里会被脱敏成 `***REDACTED***`。

---

## 三、preflight.py（环境探测）

```bash
<PY> scripts/preflight.py            # 人类可读报告 + 建议命令前缀
<PY> scripts/preflight.py --json     # 机器可读
<PY> scripts/preflight.py --check    # 只看退出码（0=可用）
<PY> scripts/preflight.py --no-network   # 纯本地体检
```

检查项：Python 解释器（当前 + 候选）、必需/可选依赖、数据源可用性、
本地价格库覆盖、输出目录与数据库可写性、中文字体。

---

## 四、mcp_server.py（MCP Server）

```bash
<PY> scripts/mcp_server.py check   # 自检（不依赖 mcp 包）
<PY> scripts/mcp_server.py         # 以 stdio 协议启动
```

14 个工具，详见 SKILL.md 的「MCP 服务」一节。

---

## 五、Python API

```python
import sys
sys.path.insert(0, "scripts")          # 或直接 sys.path.insert(0, "<skill_dir>")

from gold_advisor.pipeline import analyze_instrument, analyze_batch
from gold_advisor.judgment_judgment import build_review_brief, finalize
from gold_advisor import data_prices as prices

# 取数
hist = prices.fetch_history("GC", days=250)
print(hist["source"], hist["data_quality"], hist["as_of"])

# 量化预测
fc = analyze_instrument("GC", mc_paths=500)
print(build_review_brief(fc))

# 投研经理判断（rationale 必填）
fc = finalize(fc, {
    "rationale": "实际利率下行+央行购金延续，看多；但短期超买，下调1周概率",
    "prob_adjust": {"1w": -0.05},
    "key_risks": ["FOMC鹰派超预期"],
    "dissent": "若央行购金减速，1y逻辑失效"})

# 批量（按标的注入不同判断层）
batch = analyze_batch(["GC", "XAU"], pm_views={"GC": {...}})
```

> 模块名注意：判断层是 `gold_advisor.judgment_judgment`，
> **没有** `gold_advisor.judgment`。

---

## 六、测试

```bash
<PY> runtests.py            # 离线全量
<PY> runtests.py -k daily   # 按关键字
```

必须经 `runtests.py`（它设置 `PYTHONDONTWRITEBYTECODE`，防 conftest
改写缓存 pyc 污染包目录）。
