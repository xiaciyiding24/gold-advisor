# gold-advisor 黄金投资分析 v1.4.0

<a id="top"></a>

![封面：黄金投资 分析顾问 — Gold Advisor](assets/cover.png)

> **中文** · 黄金投资分析：伦敦金、COMEX、沪金、黄金 ETF 多标的多周期趋势与概率预测，回溯 200 年，免 Key 数据
>
> **English** · Gold investment advisor: trend and probability forecasts across XAU, COMEX, SGE gold and gold ETFs, multiple horizons, 200-year history, key-free data

**Start here / 从这里开始** · [⚡ Quickstart / 30 秒上手](#quickstart) · [English](#english) · [Download ZIP / 下载](https://github.com/xiaciyiding24/gold-advisor/releases/latest/download/gold-advisor.zip) · [All 30 Skills / 全部合集](https://github.com/xiaciyiding24/xiaciyiding24)

**中文** · [English](#english)

---

<!-- quickstart:start -->
## ⚡ 30 秒上手 · 30-second quickstart

**1. 让 Agent 自己装（推荐）**：把本仓库链接发给支持 `SKILL.md` 的 Agent（Claude Code / Codex / WorkBuddy 等），直接说：

> 帮我安装这个 Skill：https://github.com/xiaciyiding24/gold-advisor。阅读 SKILL.md 后，用 gold-advisor 分析当前黄金走势，给我未来 1 个月的概率区间。

**Let your Agent install it (English)**: send this repo URL to a `SKILL.md`-compatible Agent and say:

> Install this skill: https://github.com/xiaciyiding24/gold-advisor. Read SKILL.md and help me with my first task.

**2. 下载 ZIP / Download ZIP**

[![Download ZIP](https://img.shields.io/badge/Download_ZIP-2ea44f?style=for-the-badge&logo=github&logoColor=white)](https://github.com/xiaciyiding24/gold-advisor/releases/latest/download/gold-advisor.zip) [![All 30 Skills](https://img.shields.io/badge/All_30_Skills-0969da?style=for-the-badge&logo=github&logoColor=white)](https://github.com/xiaciyiding24/xiaciyiding24)

⭐ [喜欢就点个 Star / Star this repo](https://github.com/xiaciyiding24/gold-advisor/stargazers) — 你的 Star 会帮助更多人发现这个 Skill。/ Your star helps more people discover it.

解压后，把仓库根目录（`SKILL.md` 所在处）放进 Agent 的 Skills 目录；也可以从命令行安装：

```bash
# 一条命令安装（推荐，自动识别 SKILL.md）/ one-command install via skills CLI
npx skills@latest add xiaciyiding24/gold-advisor
# 或者 / or clone the repo
git clone https://github.com/xiaciyiding24/gold-advisor.git
```

**English**: unzip the download and put the repository root (where `SKILL.md` lives) into your Agent’s skills directory, or run the git clone command above.

**环境 / Requires**：Python · see requirements.txt · [完整说明 / Docs ↓](#english) · [回到顶部 / Top ↑](#top)
<!-- quickstart:end -->

---
多标的 × 多周期（回溯最长 **200 年** + 预测 **1周/1月/3月/半年/1年**）的黄金
投资分析 ZCode skill：八类因子量化 → 技术/ARIMA/GARCH/MonteCarlo 分周期集成 →
**投研经理判断层** → Word/PDF/PPT 报告 → 11 类知识库双向同步 → **每日例行 +
回测 + 跟进分析**跟踪闭环 → **MCP Server**（16 个工具，供 agent 直接调用）。

## 能力总览

| 能力 | 说明 |
|---|---|
| 标的 | 伦敦金XAU、COMEX黄金GC、沪金、上金所Au9999、纸黄金(代理)、黄金ETF×3、SPDR GLD、黄金股指数/ETF、GDX（可在 config 增删） |
| 周期 | 历史：1周~200年（金本位/布雷顿森林/自由浮动时代标注+通胀调整）；预测：1w/1m/3m/6m/1y |
| 因子 | 实际利率(TIPS)、美元DXY、地缘GPR、资金流向(SPDR持仓/境内外价差)、央行购金、政策事件、技术面、关联资产 |
| 预测 | 方向+上涨概率+P10/P50/P90区间+目标价+失效位+置信度；每周期模型票型可追溯 |
| 判断 | 投研经理框架（references/analyst-judgment.md）：因子矛盾裁决、事件日历、方向否决、少数派异议留痕 |
| 报告 | Word/PDF/PPT × quick/standard/deep；中文字体防乱码四层防线；图表单图失败隔离 |
| 知识库 | ima/dify/Obsidian/语雀/思源/flomo/notion/markdown/sqlite/json/csv；幂等+失败隔离；读回检索与历史对比 |
| 每日例行 | `daily`：行情累积 SQLite（历史自动增长）+ 到期预测自动复盘 + 当日新预测 + 跟踪总览 |
| 回测 | ensemble级 walk-forward × 5周期矩阵；folds 自动折减；`--save` 落库跨日对比 |
| 跟进分析 | `followup`：自动复盘 + 分标的/分周期命中率 + 概率校准（预测胜率 vs 实际上涨率） |
| **获取数据**（v1.4.0） | `acquire-data`：独立入口，api（行情后端/JSON接口）、database（本地库/只读SQLite）、file（CSV/JSON）、web（网页文本）四类来源；统一参数、权限白名单、最小间隔限流、空数据/异常结构化返回，不改动原 `fetch` |
| **分析报告**（v1.4.0） | `analysis-report`：四段式（数据概览/关键指标/趋势与异常/结论与建议），text/table/chart_description 三种纯文本格式；不产二进制，独立于原 `report` |
| MCP | `scripts/mcp_server.py`：16 个工具（行情/因子/预测/长史/回测/存证/跟进/日状/报告/配置 + 新增 `acquire_data`/`build_analysis_report`），stdio 协议、离线降级、stdout 静默、配置脱敏 |
| **数据降级链** | 历史行情：标的注册表后端（东财/yfinance/akshare）→ **本地 SQLite 价格库**（`daily` 例行累积的真实历史）→ 陈旧磁盘缓存 → sample mock；实时报价：东财 → **新浪/腾讯/gold-api** → yfinance → 本地库末值 → sample |
| **数据质量分级** | 每份行情带 `data_quality` 标记：`live`（实时）/ `local`（本地价格库）/ `cached`（新鲜缓存）/ `stale`（陈旧缓存）/ `mock`（内置假数据，**不可用于投资决策**）/ `none`（无数据）；`stale` 及以下必须在输出中显式披露 |

## 快速开始

以下命令假定 `python` 已指向**装了依赖的 Python 3.11**——Windows 上先跑
一次环境探测确认（见「环境」一节）。

```bash
cd "D:\claude 开发\skill of me\gold-advisor"

# 环境自检（探测解释器/依赖/数据源/路径；退出码 0=可用）
python scripts/preflight.py

# 每日例行（数据累积+自动复盘+当日新预测，建议每天跑一次）
python scripts/gold_cli.py daily
python scripts/gold_cli.py daily --status        # 只看状态

# 完整分析（5周期预测+存证；离线自动降级 sample）
python scripts/gold_cli.py analyze --instruments GC,XAU

# 跟进分析（自动复盘+命中率+概率校准）
python scripts/gold_cli.py followup

# 多周期回测（结果落库）
python scripts/gold_cli.py backtest --horizon all --models technical,ensemble --save

# 200年长史
python scripts/gold_cli.py history --span 200y

# 深度 PPT 报告
python scripts/gold_cli.py report --format ppt --depth deep --instruments GC

# v1.4.0 新增：获取数据（四类来源）+ 生成分析报告（纯文本）
python scripts/gold_cli.py acquire-data --capabilities
python scripts/gold_cli.py acquire-data --source-type file --path ./quotes.csv
python scripts/gold_cli.py analysis-report --source-type api --instrument GC --format table

# 知识库（先登记目标）
python scripts/kb_cli.py add-target ob --type obsidian --path "D:\ObsidianVault\黄金"
python scripts/kb_cli.py write --iid GC --target ob
python scripts/kb_cli.py read --iid GC --target ob

# MCP Server（供支持 MCP 的 agent 以工具形式调用；先自检）
python scripts/mcp_server.py check          # 不依赖 mcp 包的自检
python scripts/mcp_server.py                # 以 stdio 协议启动
```

Windows 定时每日执行见 references/daily-ops.md（schtasks 示例）。

## 目录

```
SKILL.md                 ZCode skill 主文档（工作流/CLI/FAQ）
config.yaml              权重/周期/输出等全部可调参数
references/              data-sources / factors / forecast-methods /
                         analyst-judgment(判断框架) / knowledge-base /
                         report-guide / daily-ops(每日/回测/跟进) /
                         data-acquisition(获取数据) / analysis-report(分析报告) / disclaimer
agents/gold-advisor.md   agent 人格与工作流（plugin.json 指定的入口）
scripts/gold_cli.py      分析主入口（fetch/quote/factors/analyze/history/
                         daily/followup/backtest/track/report +
                         acquire-data/analysis-report）
scripts/kb_cli.py        知识库入口（add-target/write/read/search/compare）
scripts/mcp_server.py    MCP Server（16 工具，stdio 协议，供 agent 直接调用）
scripts/build_long_history.py  长史与央行数据重建（追加新年份后重跑）
scripts/make_samples.py  离线 mock 重建
gold_advisor/            核心包（**扁平模块，无子包目录**）：
                           config.py / errors.py / instruments.py / pipeline.py
                           data_*.py      取数（prices 降级链 / price_store 本地库 /
                                          cache / em_push2 / sina / yf / ak / fred /
                                          gpr / spdr / long_history / sample_loader）
                           factors_*.py   八因子引擎（engine / base / usd_dollar /
                                          real_rate / geopolitics / policy_event /
                                          fund_flow / central_bank / technical /
                                          correlated_assets）
                           models_*.py    4 模型集成与回测（ensemble / horizons /
                                          arima_model / garch_model / monte_carlo /
                                          technical_model / backtest）
                           judgment_judgment.py   投研经理判断层（build_review_brief /
                                          finalize）
                           reports_*.py   文档 IR 与三端导出（builder / document /
                                          charts / word / pdf / ppt / fonts）
                           kb_*.py        知识库（sync / adapters / reader / render /
                                          forecast_store / followup / http / ima_client）
data/                    随包200年长史CSV + 央行购金CSV
tests/                   289 离线测试（runtests.py 入口）
sample/                  离线 mock 行情（测试降级层）
```

## 环境

### ⚠️ 先确认解释器（Windows 必读）

本机（以及很多 Windows 环境）的 `python` 命令可能指向 **LibreOffice 等捆绑的
自带 Python**——那套解释器**没有装任何项目依赖**，直接跑会以
`ModuleNotFoundError: No module named 'pandas'` 崩掉，而报错完全指不到
真正的原因。

**推荐做法：先跑一次环境探测**（它会列出候选解释器、逐个检查依赖，并给出
可直接执行的命令前缀）：

```bash
python scripts/preflight.py              # 人类可读报告
python scripts/preflight.py --json       # 机器可读（供 agent 解析）
python scripts/preflight.py --check      # 只看退出码：0=可用 / 1=不可用
```

**手工探测**（两条命令一起看，缺一不可）：

```bash
python -V
python -c "import pandas, numpy, statsmodels; print('deps OK')"
```

第二条报错 = 当前 `python` 不是本项目要用的解释器。Windows 上改用
`py -3.11`，或直接写绝对路径：

```bash
py -3.11 -c "import pandas; print('deps OK')"
# 或
& 'C:\Users\11736\AppData\Local\Programs\Python\Python311\python.exe' -c "import pandas; print('deps OK')"
```

### 依赖与数据源

- Python 3.11（分析链路依赖已装齐：pandas/numpy/scipy/statsmodels/arch/
  matplotlib/yfinance/akshare/python-docx/pptx/reportlab/PyYAML；
  **MCP Server 额外需要 `mcp`**——未装时 `scripts/mcp_server.py check`
  仍可自检，只是起不了服务）
- 全部数据源免费无 Key（东财push2/新浪/腾讯/gold-api/yfinance/akshare/
  FRED/SPDR/GPR/随包CSV）
- 路径环境变量：`GOLD_ADVISOR_OUTPUT_DIR` / `GOLD_ADVISOR_CACHE_DIR` /
  `GOLD_ADVISOR_STATE_DIR` / `GOLD_ADVISOR_DB_PATH` /
  `GOLD_ADVISOR_CN_FONT` / `GOLD_ADVISOR_OFFLINE`
- 缓存与超时环境变量：`GOLD_ADVISOR_CACHE_TTL`（行情磁盘缓存 TTL 秒，
  默认 600）、`GOLD_ADVISOR_YF_TIMEOUT`（yfinance 硬超时秒，默认 45）
- 输出统一写 `~/.gold-advisor/outputs/`（防二进制入包被拒）

## 测试

```bash
python runtests.py            # 离线全量（289）
python runtests.py -k daily   # 按关键字
```

必须经 `runtests.py`（防 pyc 缓存污染，测试结束自动清理），且须用装了依赖的
Python 3.11（见「环境」一节）。

## 上传前必做（二进制零容忍）

平台禁止上传二进制文件，`.pyc`/`__pycache__` 会导致整包被拒。入口脚本虽已
设置 `dont_write_bytecode`，但外部 `python -c "import ..."` 与 `__init__.py`
自身仍会写 pyc，因此上传前必须清理：

```bash
python clean_pyc.py            # 一键清理所有 pyc/__pycache__/.pytest_cache
python clean_pyc.py --check    # 守门检查：有残留退出码 1
```

`runtests.py` 在测试结束后会自动清理；若期间又跑了 CLI/MCP 或 `python -c`
验证，请再次执行 `python clean_pyc.py`。

## 免责

预测为概率参考而非投资建议；1971年前金价为官价不构成预测依据；
纸黄金为代理口径。全文见 references/disclaimer.md。
## English

**Gold investment analysis advisor.** Multi-asset (London XAU, COMEX GC, SGE gold, Au9999, bank paper-gold proxies, gold ETFs like 518880 and GLD, gold-miner indices/ETFs, GDX) × multi-horizon trend and probability forecasts, with up to 200 years of history for long-cycle context. Free data sources, no API key.

<p align="right"><sub><a href="#top">↑ 中文 / Back to top</a></sub></p>

---



## 使用边界 / Usage boundaries

- **中文**：请先阅读 `SKILL.md` 与仓库内的 `references/`；核验输入、来源、假设与输出，再用于实际决策。涉及外部发送、提交、付款、投资或隐私数据时，最终操作由用户确认。
- **English**: Read `SKILL.md` and the repository references first. Verify inputs, sources, assumptions and outputs before acting. For external messages, submissions, payments, investments or private data, the user should make the final decision.

## License / 许可

MIT License © 2026 xiaciyiding24 · 可自由使用、复制、修改、合并、发布、分发、再许可及销售，须保留版权与许可声明。见 [LICENSE](LICENSE)。

<p align="right"><sub><a href="#top">↑ 中文 / Back to top</a></sub></p>
