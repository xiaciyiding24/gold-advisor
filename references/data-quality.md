# 数据源、降级链与数据质量分级

> 对应版本：gold-advisor v1.3.0 ｜ 核心实现：`gold_advisor/data_prices.py`、
> `gold_advisor/instruments.py`、`gold_advisor/data_sina_client.py`

## 一、为什么要关心数据质量

黄金分析的结论全部建立在行情数据上。数据被限流、被封 IP、降级到假数据时，
**模型照样会输出一个看起来很专业的方向和概率**——这是最危险的失败模式。

v1.3.0 起，所有行情接口都返回 `data_quality` 字段，任何低于 `live` 的数据
都必须在对用户的输出中显式披露。

## 二、数据质量分级

| 等级 | 含义 | 可否作实盘参考 | 披露话术 |
|---|---|---|---|
| `live` | 实时网络数据 | 可以 | 无需披露 |
| `local` | 本地 SQLite 价格库（daily 例行累积的真实历史） | 可以，但非实时 | "数据来自本地价格库，非实时行情" |
| `cached` | 磁盘缓存（TTL 内，默认 600s） | 可以，但非实时 | 无需强制披露 |
| `stale` | 磁盘缓存（TTL 外，陈旧兜底） | **需明确提示** | "数据来自陈旧缓存，非最新行情" |
| `mock` | 内置样例假数据（`sample/` 目录） | **不可** | "数据为内置样例假数据，结论不可用于投资决策" |
| `none` | 无任何数据 | 不可 | "无有效行情数据" |

程序化获取：`gold_advisor.data_prices.quality_warning(quality, source)`
返回可直接展示的披露语句（无需披露时返回空串）。

## 三、历史行情的降级链

```
网络后端链（按标的注册表顺序）
   ↓ 全部失败
本地 SQLite 价格库（daily_prices 表，daily 例行累积）
   ↓ 无覆盖
陈旧磁盘缓存（TTL 外）
   ↓ 无缓存
内置样例假数据（sample/hist_<IID>.json）
```

关键设计：**本地价格库是唯一"越用越完整"的资产**。外网被封、源被限流时，
只要 `daily` 跑过若干天，真实历史依然可用；反之样例假数据是最后兜底，
必须在输出中显著标注。

配置开关：`config.yaml` → `data_source.use_local_store`（默认 `true`）。

### 各标的后端链

| 标的 | 历史后端 | 实时报价后端 |
|---|---|---|
| GC（COMEX黄金） | em:101.GC00Y → yf:GC=F | em → sina:hf_GC → tencent:hf_GC → yf |
| XAU（伦敦金现货） | yf:XAUUSD=X | **sina:hf_XAU → tencent:hf_XAU → goldapi:XAU** → yf |
| SHFE_AU（沪金主连） | em:113.aum | em |
| SGE_AU9999（上金所） | ak_sge | — |
| PAPER_GOLD（纸黄金） | 代理合成：XAU×USDCNY | 同 XAU |
| ETF_518880 / 159937 / 159934 | em:1.xxxxx → ak_etf | em |
| GLD / GDX | yf | yf |
| 辅助序列 DXY/VIX/SPX/SILVER/WTI/USDCNY | em → yf | em → yf |

> 东财没有伦敦金现货的 secid，yfinance 的 `XAUUSD=X` 常被 IP 级限流，
> 因此 XAU 的**实时报价**主源是新浪/腾讯/gold-api（三者实测均可用，
> 免费无 Key）。新浪/腾讯/gold-api **只提供实时报价、没有日K历史**，
> 所以它们只进报价链、不进历史链。

注册表字段 `quote_backends` 为可选：未声明时实时报价回落到 `backends`。

## 四、实时报价接口（新浪 / 腾讯 / gold-api）

| 后端 | 地址 | 编码 | 备注 |
|---|---|---|---|
| sina | `https://hq.sinajs.cn/list=hf_XAU` | GBK | 需 Referer `finance.sina.com.cn` |
| tencent | `https://qt.gtimg.cn/q=hf_XAU` | GBK | 需 Referer `gu.qq.com` |
| goldapi | `https://api.gold-api.com/price/XAU` | UTF-8 JSON | 仅现价，无昨收/OHLC |

新浪/腾讯的 `hf_` 行情字段位（已用最高/最低/昨收/开盘四项交叉校验）：

```
0 当前价 | 4 最高 | 5 最低 | 6 时间 | 7 昨收 | 8 开盘 | 12 日期 | 13 名称
```

支持的新浪符号：`hf_XAU`（伦敦金现货）、`hf_GC`（纽约黄金）、
`hf_SI`（纽约白银）、`hf_CL`（原油）。

## 五、其它免费数据源

| 源 | 用途 | 状态 |
|---|---|---|
| 东财 push2 | COMEX/沪金/ETF/板块/DXY/VIX/标普/白银/原油 | 免费无 Key，**易被限流**（内置 1.2s 节流 + 多主机轮换 + 退避） |
| yfinance | XAU/GC=F/GLD/GDX/DXY/VIX | 免费无 Key，**常被 IP 级限流** |
| akshare | 上金所 Au9999（`spot_hist_sge`） | 免费，pandas 3.x 下部分接口失效（已做降级） |
| FRED | DFII10（实际利率）、DFF（政策利率） | 免费无 Key，月频/日频 |
| SPDR 官网 | GLD 持仓量 | 免费无 Key |
| GPR 指数 | 地缘局势 | 免费无 Key |
| 随包 CSV | 200 年长史 + 央行购金 | 离线可用 |

## 六、限流与封 IP 时的处置

| 症状 | 处置 |
|---|---|
| 东财返回空（`em 无数据`） | 等待几分钟（内置退避已生效）；期间用新浪/腾讯报价 + 本地库 |
| yfinance `YFRateLimitError` | 整条 yf 链失效；XAU 报价改走新浪/腾讯 |
| akshare 抛 `ValueError: Expected object or value` | pandas 3.x 兼容问题，预期内；自动走东财直连 |
| FRED/SPDR/GPR 拉不到 | 因子自动降权，`data_coverage` 下降，结论以技术面为主 |
| 全部数据源不可用 | 先查 `daily --status` 看本地库覆盖；本地库也空时只能跑样例模式 |

## 七、排查命令

```bash
# 一键体检（解释器/依赖/数据源/本地库/字体）
python scripts/preflight.py

# 看某个标的的实际来源与错误
python scripts/gold_cli.py fetch --instruments XAU --refresh

# 看本地价格库覆盖
python scripts/gold_cli.py daily --status
```

`fetch` 输出里的 `backend_errors` 会逐条列出每个后端的失败原因，
`source` 字段形如 `em:101.GC00Y` / `local_store` / `stale(em:...)` / `sample`。

## 八、口径红线

1. **不得**把 `source=sample` 的分析结论当作对用户的投资判断输出。
2. **不得**把 `stale` / `local` 数据说成"实时行情"。
3. 报告正文必须包含 `data_quality` 与 `as_of`；低于 `live` 时附加披露语句。
4. 纸黄金为代理口径（XAU×USDCNY），与银行实际报价存在点差差异，报告需标注。
5. 1971 年前金价为官价，长史模块只用于通胀调整背景分析，不作预测依据。
