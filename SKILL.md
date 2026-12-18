---
name: gold-advisor
version: 1.4.0
display_name: 黄金投资分析顾问
display_name_en: Gold Advisor
description_zh: "黄金投资分析顾问：多标的（伦敦金/COMEX 期货/沪金/上金所/纸黄金/黄金 ETF/SPDR/GDX）×多周期（200 年历史回溯 + 未来 1 周至 1 年）涨跌趋势与幅度预测，八类因子量化分析 + 4 模型集成 + 投研经理判断层。含数据降级链与数据质量分级、每日例行、walk-forward 回测、Word/PDF/PPT 报告、知识库双向同步、MCP Server。"
description_en: "Gold investment advisory: multi-asset (XAU, COMEX GC, SHFE gold, SGE Au9999, paper gold, gold ETFs, SPDR GLD, GDX) and multi-horizon (200-year backtest plus 1w/1m/3m/6m/1y ahead) trend and magnitude forecasts via eight-factor quant analysis, 4-model ensembles and a portfolio-manager judgment layer."
description: >
  黄金投资分析顾问（v1.4.0）。多标的（伦敦金XAU/COMEX黄金期货GC/沪金/上金所
  Au9999/纸黄金代理/黄金ETF 518880等/SPDR GLD/黄金股指数/黄金股ETF/GDX）×
  多周期（历史回溯最长200年 + 未来1周/1个月/3个月/半年/1年）的涨跌趋势与
  涨跌幅度预测。八类因子量化分析（美元DXY、实际利率TIPS、地区局势GPR、
  资金流向SPDR持仓、央行购金、政策事件、技术面、关联资产），技术外推+ARIMA+
  GARCH+MonteCarlo分周期集成，经投研经理判断框架裁决后输出方向+概率+P10/P90
  区间+目标价+失效位。数据层带五级降级链（实时/本地价格库/磁盘缓存/陈旧/
  样例）与 data_quality 质量分级——样例假数据会被强制标注，绝不冒充实盘。
  支持每日例行（数据获取累积SQLite+到期自动复盘+当日新预测，daily命令）、
  ensemble级多周期walk-forward回测（自动折减+结果落库）、跟进分析
  （followup：命中率+概率校准）。可生成 Word/PDF/PPT 三格式×三深度
  分析报告（中文字体防乱码、图表失败隔离）。分析结果与数据可双向同步
  ima/dify/Obsidian/语雀/思源/flomo 等11类知识库并读回检索；预测存证+到期
  复盘+命中率跟踪闭环；并内置 MCP Server（scripts/mcp_server.py，14 个工具，
  stdio 协议，供支持 Model Context Protocol 的 agent 直接以工具调用）。
  Triggers include: 黄金分析, 金价预测, 黄金走势, 金价会涨吗, 金价还会涨吗,
  黄金能买吗, 买黄金吗, 现在能买黄金吗, 黄金投资, 黄金投资建议, 黄金值得买吗,
  伦敦金, 现货黄金, COMEX黄金, 沪金, 上金所, 纸黄金, 黄金ETF, 518880,
  黄金股, 央行购金, 金价200年, 黄金长史, gold forecast, gold advisor,
  黄金报告, 黄金每日跟踪, 黄金回测, 预测复盘, 黄金MCP, 黄金多少钱一克.
license: MIT
author: "Skill of Me"
allowed-tools: Bash, Read, Write, Edit, Glob, Grep, WebFetch, WebSearch
---

# gold-advisor 黄金投资分析

## 重要限制（先读）

- **预测=概率不是承诺**：输出为方向概率+P10/P90区间；命中率是历史统计。
- **1971年前金价是官价非市场价**：长史模块对金本位/布雷顿森林时代仅作
  通胀调整背景分析，输出自动带警示。
- **纸黄金为代理口径**（XAU×USDCNY），各银行已停新开办、无公开行情接口。
- **样例假数据绝不冒充实盘**：任何 `source=sample` / `data_quality=mock` 的
  结论都必须向用户显著披露（见 Step 2 通过门）。
- **二进制产物只写用户目录** `~/.gold-advisor/outputs/`，禁止写入 skill 包内
  （docx/pdf/pptx 会被上传系统拒收）。
- **上传前必做**：运行 `python clean_pyc.py` 清理 `.pyc`/`__pycache__`。外部
  `python -c "import ..."` 与 `__init__.py` 自身仍会写 pyc，入口脚本的
  `dont_write_bytecode` 无法完全阻止——平台对二进制文件零容忍。可用
  `python clean_pyc.py --check` 做上传前守门（有残留退出码 1）。
- **测试必须经 `runtests.py`**（防 pyc 缓存污染；测试结束自动清理）。
- 免责声明全文见 `references/disclaimer.md`，任何报告输出必须附带。

---

## Step 0：环境探测（必做，约 10 秒）

**在执行任何分析命令前**先跑探测——很多 Windows 机器的 `python` 指向
LibreOffice/其他捆绑解释器，不含项目依赖，直接跑分析会以
`ModuleNotFoundError: No module named 'pandas'` 崩掉，而报错指不到根因。

```bash
python scripts/preflight.py          # 人类可读报告 + 建议命令前缀
python scripts/preflight.py --json   # 机器可读（agent 用这个）
```

| 探测结论 | 决策 |
|---|---|
| `✓ 环境可用` | 直接用 `python scripts/gold_cli.py ...` |
| `✗ 当前解释器缺依赖` | 换用报告里给出的前缀：`& "<推荐路径>" scripts/gold_cli.py ...` |
| `✗ 所有数据源不可用` | 检查网络；本地价格库有数据则可继续（质量降级为 local） |
| `✗ 本地库也为空` | 只能跑样例模式，**必须在回答里声明结论基于假数据** |

Windows 上没有可用 3.11 时：`py -3.11 scripts/gold_cli.py ...`；
或 `pip install -r requirements.txt` 装到当前解释器。

---

## 支持标的

| 类别 | 标的 ID | 名称 |
|---|---|---|
| 现货 | XAU / SGE_AU9999 / PAPER_GOLD | 伦敦金 / 上金所Au9999 / 纸黄金(代理) |
| 期货 | GC / SHFE_AU | COMEX黄金 / 沪金主连 |
| 基金 | ETF_518880 / ETF_159937 / ETF_159934 / GLD | 三只境内黄金ETF + SPDR |
| 黄金股 | GOLD_STOCK_INDEX / GOLD_STOCK_ETF / GDX | 贵金属板块指数 / 黄金股ETF / 全球金矿股ETF |

自定义标的（如 518800）在 config.yaml `extra_instruments` 登记。
辅助序列（DXY/VIX/SPX/SILVER/WTI/USDCNY）供因子引擎使用。
用户未指明标的时，默认分析 **GC**（COMEX 黄金，流动性最好、数据源最多）。

---

## 核心功能 A：获取数据（acquire-data）

独立、可单独调用的数据获取层（实现：`gold_advisor/data_acquire.py`）。当用户的
需求是"取数/导入/抓取"而非直接预测时，优先用本功能；常规金价预测继续使用
原有 `fetch` / `analyze`，无需改用本功能。

```bash
python scripts/gold_cli.py acquire-data --capabilities          # 查看来源/方式/约束
python scripts/gold_cli.py acquire-data --source-type api --instrument GC --days 120
python scripts/gold_cli.py acquire-data --source-type database --path ~/.gold-advisor/db/gold_history.db --sql "SELECT * FROM daily_prices LIMIT 10"
python scripts/gold_cli.py acquire-data --source-type file --path ./quotes.csv
python scripts/gold_cli.py acquire-data --source-type web --url https://example.com/gold
```

### 数据来源类型 / 获取方式 / 触发条件

| 来源类型 | 支持的获取方式 | 触发条件（何时调用） |
|---|---|---|
| `api` | `market_backend`（内置行情后端链：东财/新浪/腾讯/yfinance/akshare）、`http_get_json`（自定义 JSON 接口） | 用户说"获取数据/拉数据/从API取数"，或给出接口 URL |
| `database` | `local_price_store`（daily 累积的本地 SQLite 价格库）、`sqlite_query`（只读 SELECT） | 用户说"从数据库/本地库取数"，或给出 `.db/.sqlite` 路径与 SQL |
| `file` | `read_csv`、`read_json` | 用户说"从文件导入/读一下这个 CSV/JSON" |
| `web` | `http_get_text`（HTML 正文文本抽取） | 用户说"抓网页/从网页提取文本"，或给出网页 URL |

### 输入参数

| 参数 | 适用来源 | 默认值 | 说明 |
|---|---|---|---|
| `--source-type` | 全部 | `api` | api/database/file/web |
| `--method` | 全部 | 各来源默认方式 | 必须是该来源支持的方式 |
| `--instrument` | api/database | `GC` | 标的 ID |
| `--kind` | api.market_backend | `history` | `history` / `quote` |
| `--days` | api/database | 250 | 回看自然日 / 行数 |
| `--refresh` | api.market_backend | 关 | 绕过缓存强制刷新 |
| `--url` | api.http_get_json / web | 空 | HTTP 接口 / 网页地址 |
| `--path` | file / database.sqlite_query | 空 | 本地文件路径 |
| `--sql` | database.sqlite_query | 空 | 只读 SELECT 语句 |
| `--json` | 全部 | 关 | 输出统一 JSON 结构 |
| `--capabilities` | 全部 | 关 | 打印机器可读的能力/约束清单 |

### 统一返回、异常与空数据

返回结构固定：`{ok, source_type, source, method, rows, columns, row_count,
data_quality, as_of, warnings, errors, empty_reason, meta}`（永远可 JSON 序列化，
异常不抛出）。空数据时 `ok=false` + `rows=[]` + `empty_reason` 写明原因，
**绝不编造数据**；文件编码错误、JSON 解析失败、主机不在白名单、SQL 非 SELECT、
二进制文件输入等均转成 `errors` + `empty_reason`。低于 live 的质量等级
（local/cached/stale/mock）按 `references/data-quality.md` 显著披露。

### 权限与频率限制

由 `config.yaml` 的 `data_access` 节（代码真实读取，非死键）：
`enabled_source_types`（可关停某类来源）、`allowed_hosts`（HTTP/网页主机白名单）、
`allowed_roots`（本地文件路径白名单，始终禁止读取 skill 包内文件）、
`min_interval_sec`（同主机/路径最小间隔，与后端自带节流叠加）、
`max_rows`（单次返回上限）、`web_text_chars`（网页文本截断长度）。
以上均可用 `GOLD_ADVISOR_*` 路径类环境变量间接调整存储位置；普通值改 yaml。

### 与现有功能的衔接

`acquire-data` 的 `api.market_backend` 直接委托原 `data_prices.fetch_history /
fetch_quote`，**不修改原链路**；`database.local_price_store` 委托原
`data_price_store.get_history`。因此 `fetch` / `analyze` / `daily` / `report`
等行为完全不变；新功能是并列的可选入口，也可作为 `analysis-report` 的上游。

## 核心功能 B：生成分析报告（analysis-report）

独立、可单独调用的**纯文本**分析报告（实现：`gold_advisor/analysis_report.py`）。
与原 `report`（Word/PDF/PPT 二进制文件）并存，互不影响。

```bash
python scripts/gold_cli.py analysis-report --source-type api --instrument GC --days 120
python scripts/gold_cli.py analysis-report --source-type file --path ./quotes.csv --format table
python scripts/gold_cli.py analysis-report --source-type web --url https://example.com/gold --format chart_description
```

### 报告结构（固定四段）

| 段落 | 内容 |
|---|---|
| 数据概览 | 标的 / 数据来源 / 来源类型 / 数据质量 / 数据日期 / 数据行数 |
| 关键指标 | 样本区间、样本数、最新值、区间收益、年化波动率、最大回撤、成交量均值 |
| 趋势与异常 | 趋势方向（短均线 vs 长均值）、异常波动点、日期间隔缺口 |
| 结论与建议 | 谨慎表述的结论、数据质量披露、数据清洗提示（非投资建议） |

### 输出格式

| format | 输出 |
|---|---|
| `text` | 分节纯文本（默认），可直接作为回答输出 |
| `table` | Markdown 表格，四段各一张 |
| `chart_description` | 图表**文字描述**（走势折线/收益分布/回撤曲线/成交量柱状），不生成图片文件 |

### 输入参数 / 异常与空数据 / 约束

输入：`rows/data`（JSON 行数组，MCP 传 JSON 字符串）、`source_type/source/data_quality/as_of`
（数据溯源与披露）、`instrument`、`fmt`（`format` 为兼容别名）、`warn_empty`。
空数据或收盘价全无效时 `ok=false`，四段仍返回且标注"数据不足"，`empty_reason`
说明原因，指标不编造；部分行无效时逐行跳过并写入 `warnings`。本功能只处理文本，
不写文件、不产二进制，因此不受输出目录权限与上传二进制限制约束；数据获取阶段
的权限与频率限制沿用功能 A。

### 与现有功能的衔接

`analysis-report` 先调用功能 A 取数，再套用四段结构输出；也可由 MCP 传入已在
别处获取的 `rows` 独立生成。原 `report` 仍负责 Word/PDF/PPT 正式文档，两者
可串联（先 `analysis-report` 快速预览，再 `report` 出正式文件）。

## MCP 新增工具

`acquire_data`（参数同 CLI）与 `build_analysis_report`（`rows` 为 JSON 字符串，
`fmt` 可选 text/table/chart_description）；与 14 个原工具并存，当前共 **16 个**。

## Step 1~7：分析工作流

用户要求黄金分析时按此顺序推进；**每步都有通过门，未过门不要往下走**。

### Step 1：取数

```bash
python scripts/gold_cli.py fetch --instruments GC,XAU
```

- **通过门**：`source` 不是 `sample`。若为 `sample` → 读 `backend_errors`
  定位失败原因（限流/封IP/网络），重试或切本地库，并**告知用户数据受限**。
- **通过门**：读 `data_quality` 字段（live/local/cached/stale/mock），
  把非 live 的质量带入后续所有结论的表述。

### Step 2：因子打分

```bash
python scripts/gold_cli.py factors --instrument GC --json
```

- **通过门**：`data_coverage >= 50%`。低于则明确告知用户"八因子数据覆盖
  不足 X%，结论以技术面为主"。

### Step 3：事件研判（仅当用户要求结合新闻/舆情）

联网检索近期黄金新闻、地缘事件、央行政策，整理为结构化列表：
`[{"event": "...", "impact": -100~100}]`——地缘入 `events`，政策入
`policy_events`。**不要凭记忆编造事件**；检索不到就说明没有事件输入。

### Step 4：量化预测

```bash
python scripts/gold_cli.py analyze --instruments GC --mc-paths 500
```

- **通过门**：输出含 5 个周期的 `direction / prob_up / p10~p90 / target_range /
  confidence`；任一周期缺字段则说明数据不足，不要编造。

### Step 5：投研经理判断（核心，见 `references/analyst-judgment.md`）

按 `judgment_judgment.build_review_brief` 生成的审阅材料，以投研经理身份
逐因子审阅 → 按裁决层级处理因子矛盾 → 核对事件日历 → 产出 `pm_view`：

```python
import sys; sys.path.insert(0, "scripts")
from gold_advisor.judgment_judgment import build_review_brief, finalize

fc = finalize(fc, {
    "rationale": "实际利率下行+央行购金延续，看多；但短期超买，下调1周概率",
    "prob_adjust": {"1w": -0.05},
    "key_risks": ["FOMC鹰派超预期"],
    "dissent": "若央行购金减速，1y逻辑失效"})
```

- `rationale` **必填**，空则 finalize 报错——不允许"无理由跟随量化"。
- `final_direction` 是**方向否决**（最高优先级），与 `prob_adjust` 冲突时
  以 `final_direction` 为准，系统会记 `direction_conflict` 供复核。
- **通过门**：最终 `direction / prob_up` 与 rationale 的措辞一致。

### Step 6：输出（见下方"输出模板"）

### Step 7：报告 / 知识库 / 跟踪（按用户要求）

```bash
python scripts/gold_cli.py report --format ppt --depth deep --instruments GC
python scripts/kb_cli.py write --iid GC --what forecast,factors,summary
python scripts/gold_cli.py daily              # 数据累积+到期复盘+当日新预测
python scripts/gold_cli.py followup           # 命中率+概率校准
python scripts/gold_cli.py backtest --horizon all --save
```

---

## 参数默认值

**所有命令都可以不带参数跑**（默认全标的/标准配置）。下表供需要覆盖时查阅。

| 命令 | 参数 | 默认值 | 说明 |
|---|---|---|---|
| fetch | `--instruments` | 全部主标的 | 逗号分隔 |
| fetch | `--days` | 250 | 历史回看自然日 |
| fetch | `--refresh` | 关 | 强制绕过磁盘缓存 |
| quote | `--instruments` | 全部主标的 | 实时/最近收盘报价 |
| factors | `--instruments` | 全部主标的 | |
| analyze | `--horizons` | 1w,1m,3m,6m,1y | 预测周期 |
| analyze | `--mc-paths` | 2000 | Monte Carlo 路径数（快速试跑用 500） |
| analyze | `--no-save` | 关 | 不写预测存证 |
| analyze | `--pm-rationale` | 空 | 投研经理结论摘要 |
| history | `--span` | 200y | 长史回溯跨度 |
| history | `--live` | 关 | 拼接实时行情 |
| backtest | `--horizon` | 1m | 1w/1m/3m/6m/1y/all |
| backtest | `--models` | technical,ensemble | 回测模型 |
| backtest | `--folds` | 6 | walk-forward 折数（样本不足自动折减） |
| backtest | `--lookback` | 600 | 本地库+行情合并回看天数 |
| backtest | `--save` | 关 | 结果落库 |
| daily | `--days` | 400 | 行情回看天数（与缓存桶对齐） |
| daily | `--mc-paths` | 500 | 每日预测路径数（比 analyze 小，保证速度） |
| daily | `--show` | 8 | 复盘明细展示条数 |
| daily | `--status` | 关 | 只看状态不执行 |
| followup | `--no-auto` | 关 | 不自动复盘，只看统计 |
| report | `--format` | word | word/pdf/ppt |
| report | `--depth` | config(standard) | quick/standard/deep |
| report | `--out` | `~/.gold-advisor/outputs/` | 输出目录（必须在 skill 包外） |
| track | `--limit` | 20 | 最近存证条数 |

环境变量：`GOLD_ADVISOR_OUTPUT_DIR` / `CACHE_DIR` / `CACHE_TTL` / `STATE_DIR` /
`DB_PATH` / `CN_FONT` / `YF_TIMEOUT` / `OFFLINE=1`。

---

## 输出模板

回答用户时**按这个结构**，每节都要有实际数据，不确定的写"数据不足"而非省略：

1. **结论** — 方向、上涨概率、预期涨跌幅、P10~P90 区间、目标价区间、
   置信度、失效位（7 项齐全，缺一不可）
2. **数据状态** — 数据源、`as_of` 日期、`data_quality`；非 live 必须说明
3. **八因子** — 各因子得分与一句理由；数据缺失的因子标 ✗ 并说明
4. **模型票型** — 各周期 technical/arima/factor 的预期收益（可追溯）
5. **投研经理研判** — 理由、关键风险、少数派异议；判断层未启用则跳过
6. **操作视角** — 适合的仓位/节奏提示（不含具体投资建议措辞）
7. **风险与失效条件** — 什么情况下这个判断作废
8. **免责声明** — 概率参考非投资建议；1971 前官价与纸黄金代理口径说明

---

## 数据质量分级（贯穿全流程）

`fetch_history` / `fetch_quote` 的 `data_quality` 字段：

| 等级 | 含义 | 是否可作实盘参考 |
|---|---|---|
| `live` | 实时网络数据 | 是 |
| `local` | 本地 SQLite 价格库（daily 例行累积的真实历史） | 可，但非实时 |
| `cached` | 磁盘缓存（TTL 内） | 可，但非实时 |
| `stale` | 磁盘缓存（陈旧） | **需明确提示** |
| `mock` | 内置样例假数据 | **不可**，必须显著披露 |
| `none` | 无数据 | 不可 |

降级链：网络后端 → **本地价格库** → 陈旧磁盘缓存 → 样例假数据。
`daily` 跑得越久，本地库越完整，越不依赖外网。

---

## MCP 服务

`scripts/mcp_server.py` 把核心能力封装为 16 个 MCP 工具（含 v1.4.0 新增
`acquire_data` 与 `build_analysis_report`），供支持 Model Context
Protocol 的 agent 以工具形式调用；纯委托 gold_advisor 包，**零新增依赖**（除 mcp 运行时）。

```bash
python scripts/mcp_server.py check   # 自检（不依赖 mcp 包，验证工具数与模块可导入）
python scripts/mcp_server.py         # 以 stdio 协议启动
```

| 工具 | 作用 |
|---|---|
| list_instruments | 列出可分析标的（可按类别/仅主力过滤） |
| get_quote | 单标的最新报价（离线自动降级 sample） |
| get_history | 历史行情摘要（数据源+首尾+样本行，不返回整段大数组） |
| get_factor_scores | 八因子得分与信号 |
| analyze | 多标的完整预测（可传 horizons/mc_paths/save/pm_view_json） |
| analyze_long_history | 200 年长史统计 |
| hit_stats | 预测命中率统计（可按标的/周期） |
| recent_forecasts | 最近预测存证 |
| due_forecasts | 到期未复盘预测 |
| backtest | 多模型×多周期 walk-forward 回测矩阵 |
| followup | 跟进分析（自动复盘+校准） |
| daily_status | 只读每日状态（覆盖+到期+命中率，不联网） |
| generate_report | 生成 Word/PDF/PPT 报告（产物写用户目录，不入包） |
| get_config_summary | 生效配置（凭证字段全部脱敏） |
| acquire_data | v1.4.0 获取数据（api/database/file/web 四类来源） |
| build_analysis_report | v1.4.0 生成四段式纯文本分析报告 |

约束：底层脚本的 print 输出一律被 `_silent()` 吞掉，只回传结构化 JSON；任何
异常转 `{error, hint, ok:false}` 不崩溃；get_config_summary 对 token/key/secret
等字段以 `***REDACTED***` 脱敏，绝不外泄明文凭证。

---

## 参考文件

| 文件 | 内容 |
|---|---|
| `references/cli-reference.md` | 全部 CLI 子命令与参数详解 |
| `references/data-quality.md` | 数据源清单、降级链、质量分级与披露话术 |
| `references/factors.md` | 八因子定义、方向、标定锚点 |
| `references/forecast-methods.md` | 技术/ARIMA/GARCH/MC 建模细节与已知边界 |
| `references/analyst-judgment.md` | 投研经理判断框架（裁决层级/红线） |
| `references/knowledge-base.md` | 知识库适配器与同步用法 |
| `references/report-guide.md` | 报告结构与生成要点 |
| `references/daily-ops.md` | 每日例行/回测/跟进（Windows 定时任务示例） |
| `references/data-acquisition.md` | 获取数据：来源/方式/触发/参数/权限/限流/异常 |
| `references/analysis-report.md` | 分析报告：四段结构/输出格式/空数据处理 |
| `references/disclaimer.md` | 免责声明全文 |

---

## 故障排查

| 症状 | 处置 |
|---|---|
| `ModuleNotFoundError: pandas` | 当前 python 不是项目解释器 → 跑 Step 0 preflight |
| source=sample / quality=mock | 网络降级到内置 mock，**结论不可用于投资决策**；查 backend_errors |
| source=stale(...) | 当日缓存兜底，时间戳见 as_of |
| 东财限流/封IP | 内置1.2s节流+换主机+退避；改用新浪/腾讯报价与本地价格库 |
| yfinance 限流 | 该后端整条链失效；伦敦金改用新浪/腾讯实时报价 |
| akshare 报错 | 预期内（pandas3 兼容），自动走东财直连或本地库 |
| FRED/GPR/SPDR 拉不到 | 因子自动缺数据降权，data_coverage 会下降 |
| PDF 报 FontNotFound | 系统缺中文字体，设 `GOLD_ADVISOR_CN_FONT`；否则降级内置 CID 字体 |
| 上传报"不支持的文件类型: *.pyc" | 运行 `python clean_pyc.py`；用 `runtests.py` 跑测试（结束自动清理）；外部 `python -c import` 后会再生成，务必上传前清理 |
| 测试跑出 pyc 缓存 | 用 `runtests.py` 跑，别直接 pytest |
| 预测存证写不进 | 检查 GOLD_ADVISOR_DB_PATH 目录权限；store_error 字段有详情 |
| daily 数据入库为 0 | 看 source 是否 sample；`daily --status` 查覆盖 |
| 回测提示样本不足 | 长周期需要 td×2+90 根K线（1y 需 594+）；多跑几天 daily 累积本地库 |
| followup 无到期预测 | 预测未到 mature_at（1w 需 7 天后）；`track` 查最近存证 |
| 报告写进 skill 包被拒 | 输出目录必须在包外，用 `~/.gold-advisor/outputs/` |

---

## 数据源

全部免费无 Key：东财 push2（主）/ 新浪 hq（伦敦金实时报价）/ 腾讯 qt /
gold-api.com / yfinance / akshare / FRED / SPDR官方持仓 / GPR指数 /
随包200年长史与央行购金CSV，以及**本地 SQLite 价格库**（daily 累积）。
详见 `references/data-sources.md`。更新长史：编辑 scripts/build_long_history.py 后重跑。

---

## 版本更新日志

### v1.4.0 (2026-11-29)
- **新增核心功能「获取数据」**：`acquire-data` CLI / `acquire_data` MCP 工具，
  统一支持 api（行情后端或 JSON 接口）、database（本地价格库或只读 SQLite）、
  file（CSV/JSON）、web（网页文本抽取）四类来源；明确获取方式、触发条件、
  输入参数、权限白名单（来源类型/主机/路径）、频率限制（最小间隔/最大行数）
  与空数据/异常处理。独立于原 `fetch`，原链路零改动。
- **新增核心功能「生成分析报告」**：`analysis-report` CLI / `build_analysis_report`
  MCP 工具，固定四段结构（数据概览/关键指标/趋势与异常/结论与建议），
  支持 text / table / chart_description 三种**纯文本**输出（不产二进制）；
  空数据明确标注"数据不足"，不编造指标。独立于原 `report`（Word/PDF/PPT），
  可与「获取数据」串联调用（`--from-data` 语义内置）。
- 新增 `data_access` 配置项（默认值在 config.py，覆盖值在 config.yaml），
  权限与频率约束代码真实读取，非死键。
- 新增 `references/data-acquisition.md` 与 `references/analysis-report.md`。

### v1.3.0 (2026-10-20)
- **修复阻断缺陷**：`gold_cli.py report` 因 `build_report(format=)` 与形参
  `fmt` 不匹配而 100% 抛 TypeError（`daily --report` 静默失效）；同时
  `analyze_batch(pm_views=)` 与 `analyze_instrument(pm_view=)` 不匹配导致
  报告恒为空。两处均已修复并加回归测试。
- **数据层降级链重构**：新增本地 SQLite 价格库兜底层（网络→本地库→
  陈旧缓存→样例），引入 `data_quality` 分级（live/local/cached/stale/mock）
  贯穿行情→预测→CLI→报告；样例假数据强制披露。
- **新增报价后端**：新浪 hq（伦敦金现货 hf_XAU，实测可用）、腾讯 qt、
  gold-api.com——东财无现货 secid、yfinance 常被限流时的实时报价来源；
  注册表新增 `quote_backends` 字段。
- **新增 `scripts/preflight.py`**：一键探测解释器/依赖/数据源/本地库/字体，
  给出可直接执行的命令前缀。
- **量化修正**：因子数据全缺时不再让"幽灵零因子"稀释技术/ARIMA 信号；
  金银比分量不再拿目标自身 K 线冒充 GC；置信度的模型一致性改为**同周期
  跨模型**计算（原实现跨 1w~1y 混池，恒判"低"）；P10/P90 改为在对数空间
  合成（原来直接加到算术均值上，长周期系统性偏高）；`prob_adjust` 不再
  静默覆盖经理显式给出的 `final_direction`（冲突记 `direction_conflict`）。
- **因子标定**：政策利率按日频真实窗口取 3 个月变化（原按 3 期取却写
  "3个月"），标定锚点放宽（一次 FOMC 不再打满 ±50）；实际利率趋势窗口
  文案与实际窗口一致；技术面高点窗口随样本自适应。
- **安全**：知识库读回改用 `ast.literal_eval`（原 `eval` 存在代码执行
  风险）；`kb_cli list-targets` 凭证脱敏；MCP 脱敏关键字改正则边界匹配
  （原 `"api"` 子串误伤 `capital`）；知识库状态文件改原子写。
- **可靠性**：SQLite schema 版本化与自动迁移、连接不再泄漏、WAL 模式；
  报告导出原子落盘 + Word/PPT 逐块失败隔离 + PDF 中文字体 CID 兜底。
- **文档**：修正 25 处文档漂移（含 `gold_advisor.judgment` 模块名不存在、
  `--last` 参数不存在、`FLOMO_TOKEN` 凭证名错误、5 个 config 死键等）。

### v1.2.0 (2026-10-02)
- 新增 MCP Server `scripts/mcp_server.py`：14 个工具封装包 API。
- 修复回测 off-by-one；修复 merge_with_live 数据保护。

### v1.1.0 (2026-09-02)
- 每日例行 `daily`；回测增强（ensemble 级、5周期矩阵、折减、落库）；
  跟进分析 `followup`（自动复盘+命中率+概率校准）；price_store 模块。

### v1.0.0 (2026-09-02)
- 首发：12+主标的×5预测周期；八因子引擎；技术/ARIMA/GARCH/MC 分周期集成；
  投研经理判断层；SQLite 预测存证；200年长史；Word/PDF/PPT 报告；
  11类知识库适配器；walk-forward 回测；180+离线测试。

---

## FAQ

**Q: 金价会涨吗？** A: 跑 `analyze` 看输出——方向、概率、区间、失效位、
置信度五个数字一起看，缺一不可；投研经理判断层会给出理由与风险。

**Q: 200年前的数据能预测未来吗？** A: 不能，也不应该。1971年前是官价
时代，长史只回答"黄金长期购买力如何变化"这类背景问题。

**Q: 为什么和银行纸黄金报价有差？** A: 纸黄金是代理口径（XAU×USDCNY），
差异通常在成交价差与银行点差范围内，报告会标注。

**Q: 命中率多少才算可信？** A: 看方向命中率 ~55-60% + 盈亏比>1 即有正期望；
低于 50% 时应先怀疑数据或权重，再怀疑市场。

**Q: 数据源都被封了还能用吗？** A: 能，但质量下降。本地价格库（daily 累积）
提供真实历史，新浪/腾讯提供实时报价；只有连本地库都没有时才会退到样例
假数据——那时必须在回答里明确声明。

---

## 术语

- **P10/P50/P90**: 分布分位数——悲观/中性/乐观情形的涨跌幅。
- **失效位（invalidation）**: 价格触及后原方向逻辑作废的点位。
- **data_coverage**: 八因子数据完整度（平均置信度）。
- **data_quality**: 行情数据质量等级（live/local/cached/stale/mock）。
- **pm_view / dissent**: 投研经理结构化观点 / 少数派异议记录。
- **三态幂等**: 知识库同步的 未变跳过/变了更新/新建 策略（ima 为追加更新）。
