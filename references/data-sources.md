# 数据源说明（data-sources）

全部为免费公开渠道，无 Key。优先级降级链见 instruments.py。

| 标的/序列 | 主通道 | 备用通道 | 备注 |
|---|---|---|---|
| COMEX黄金 GC | 东财 push2 101.GC00Y | yfinance GC=F | 实测可用（2026-09） |
| 伦敦金 XAU | yfinance XAUUSD=X | 新浪/腾讯/gold-api（仅实时报价） | 现货报价 |
| 沪金主连 | 东财 113.aum | — | SHFE 黄金期货 |
| SGE Au9999 | akshare spot_hist_sge | — | 接口慢，配长TTL缓存 |
| 纸黄金 | **代理**: XAU×USDCNY / Au9999 | — | 各行已停新开办、无公开行情接口，报告强制标注代理口径 |
| 黄金ETF 518880/159937/159934 | 东财 push2 | akshare fund_etf_hist_em | 可在 config 增删 |
| SPDR GLD | yfinance + 官方持仓CSV | — | 持仓=资金流向因子 |
| 黄金股指数 | 东财板块 90.BK1047 | — | 代理申万/中证黄金产业 |
| 黄金股ETF | 东财 1.159562 | — | config 可增删 |
| GDX 全球金矿股 | yfinance | — | 国际黄金股代理 |
| DXY/VIX/SPX/白银/WTI | 东财 push2 | yfinance | 辅助序列 |
| USDCNY | yfinance CNY=X | 东财 133.USDCNH | 纸黄金代理用 |
| 实际利率 DFII10 / 联邦基金 DFF / CPI | FRED CSV (fredgraph.csv) | — | 免费、无需注册 |
| GPR 地缘指数 | policyuncertainty.com CSV | — | 月度 |
| 200年长史 | 随包 data/gold_long_history_1800.csv | scripts/build_long_history.py 重建 | 1800-2024 年度+来源+时代标注 |
| 央行购金 | 随包 data/central_bank_gold.csv | 同上 | WGC口径年度净购买+主要持有国 |

## 工程约定

- 限流：东财全局节流 ≥1.2s + 多主机轮换 + 指数退避重试 3 次。
- 缓存：行情 TTL 600s（GOLD_ADVISOR_CACHE_TTL 可覆盖）；FRED/SPDR 12h；GPR 7天。
  **缓存键按标准桶归一**（60/120/400/600/1000）：因子层(280)、模型层(280)、
  daily(400)、analyze(250) 等不同调用点共享同一次网络拉取，避免重复出网。
- **外层重试分层**：东财/akshare 后端内部已带重试与多主机轮换，
  外层只补 1 次尝试；yfinance 2 次——避免「外层×内层」重试相乘
  把单后端拖到数分钟。
- **yfinance 硬超时**：线程级 45s（GOLD_ADVISOR_YF_TIMEOUT 可调）——
  部分网络下 Yahoo 请求会长时间挂起，必须兜底后降级。
- **实时价交叉守门**（fetch_quote consistency_check）：
  实时价 vs 锚点（新鲜K线→陈旧K线→本地价格库）分级判定——
  |dev|>25% 拒绝并以锚点替代（source 标 quote_rejected）；
  10~25% 放行标 suspicious；≤10% 放行；无锚点标 unverified。
  背景：东财实时与K线接口对同一 secid 偶发口径背离（2026-09-02 实测
  GC00Y 一度背离 57%，后确认为数据更新时差），守门确保复盘 realized
  与预测基价不被单源坏数据污染。
- **降级链（历史行情）**：标的注册表后端（东财/yfinance/akshare）→
  **本地 SQLite 价格库**（`daily` 例行累积的真实历史，优先于假数据）→
  陈旧磁盘缓存（stale 标记）→ sample mock。本地库这一层可用
  `data_source.use_local_store: false` 关闭。
- **降级链（实时报价）**：东财 → 新浪 → 腾讯 → gold-api → yfinance →
  本地价格库末值 → sample mock。新浪/腾讯/gold-api 只提供实时报价、
  没有日K历史，所以只进报价链，不进历史链。
- 每一层都会写 `data_quality` 标记（live/local/cached/stale/mock/none）；
  `stale` 与 `mock` 的结论不可用于投资决策，必须显式披露。
  环境变量 `GOLD_ADVISOR_OFFLINE=1` 强制离线（测试用）。
- akshare 对 pandas 3.x 兼容性存疑——国内行情以**东财直连为主**，akshare 仅备选。
- 更新长史/央行数据：编辑 scripts/build_long_history.py 末尾字典后重跑。
