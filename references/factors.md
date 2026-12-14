# 八类因子体系（factors）

评分口径：每因子 -100 ~ +100，**正 = 利多黄金**；缺数据子项自动剔除、
权重按置信度重归一。默认权重见 config.yaml `factors.weights`。

| # | 因子 | key | 默认权重 | 数据源 | 核心逻辑 |
|---|---|---|---|---|---|
| 1 | 实际利率 | real_rate | 0.22 | FRED DFII10 | 水平(60%)+3月趋势(40%)；黄金是无息资产，实际利率=机会成本 |
| 2 | 美元 | usd_dollar | 0.18 | 东财 100.DXY / yf | 20日动量(50%)+60日均线偏离(50%)，方向取反 |
| 3 | 地缘局势 | geopolitics | 0.10 | GPR 指数 + LLM事件 | GPR/12月均值(70%)+绝对水平(30%)；LLM事件定性以30%并入 |
| 4 | 资金流向 | fund_flow | 0.12 | SPDR持仓 + 沪金/COMEX | SPDR 20日变化(60%)+沪金-COMEX 20日相对强弱(40%) |
| 5 | 央行购金 | central_bank | 0.10 | 随包CSV(WGC口径) | 最新年净购金/前5年均值(60%)+500吨强周期加成(40%) |
| 6 | 政策事件 | policy_event | 0.08 | FRED DFF + LLM事件 | 政策利率3月变化(50%)+事件定性(50%) |
| 7 | 技术面 | technical | 0.12 | 标的自身K线 | 均线趋势(40)+20日动量(30)+RSI修正(15)+250日高点邻近(15) |
| 8 | 关联资产 | correlated_assets | 0.08 | VIX/SPX/金银比/WTI | VIX水平(35)+美股risk-off(25)+金银比(20)+原油通胀信号(20) |

## 置信度规则

- 每因子输出 confidence ∈ [0,1]：数据完整度高→0.8-0.9，部分缺失→0.4-0.6。
- 引擎汇总：`weighted = Σ(score × weight × confidence) / Σ(weight × confidence)`，
  缺数据因子自然零权重。
- `data_coverage` = 平均置信度；报告必须展示覆盖率，<0.5 时投研经理应降级结论。

## 定性事件接口

LLM 研判（见 analyst-judgment.md）产出的事件列表通过 ctx 注入：
```python
ctx = {"events": [{"event": "中东冲突升级", "impact": 50}],
       "policy_events": [{"event": "美联储放鸽", "impact": 30}]}
engine.score_all("GC", ctx=ctx)
```
impact 取值 -100~+100（对金价的方向与强度）。
