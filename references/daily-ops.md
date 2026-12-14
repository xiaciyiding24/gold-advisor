# 每日例行、回测与跟进分析（daily-ops）

v1.1.0 新增的运转层：把一次性分析工具升级为每日跟踪系统。

## 每日例行（daily）

```
python scripts/gold_cli.py daily                        # 全部主标的
python scripts/gold_cli.py daily --instruments GC,XAU   # 指定标的
python scripts/gold_cli.py daily --status               # 只看状态
python scripts/gold_cli.py daily --no-analyze --markdown
python scripts/gold_cli.py daily --report --report-format ppt
```

一次 daily 依次做五件事：
1. **数据获取并累积**：拉行情（默认回看400日）合并进 SQLite
   `daily_prices` 表（本地库随每日运转自动增长，回测可用的历史
   越来越长）；
2. **跟进复盘**：自动用最新价复盘所有到期预测（每标的只拉一次价）；
3. **当日新预测**：跑完整分析并存证（喂给未来的跟踪闭环）；
4. **跟踪质量总览**：命中率（总体+分周期）；
5. 可选：跟进分析 markdown 落盘 / quick 报告。

Windows 定时（每天 08:30，可选）：
```
schtasks /Create /SC DAILY /TN GoldAdvisorDaily /ST 08:30 ^
  /TR "\"C:\...\Python311\python.exe\" \"D:\claude 开发\skill of me\gold-advisor\scripts\gold_cli.py\" daily"
```
或在 ZCode 里让我建一个每日自动化也可以。

## 回测（backtest）

```
python scripts/gold_cli.py backtest --instruments GC --horizon all \
    --models technical,ensemble,arima --folds 6 --save
```

- 数据源：本地价格库 × 最新行情合并（`--lookback 600`）；
- walk-forward：滚动训练 → 预测 → 与实现对比，输出方向命中率+MAE；
- **folds 自动折减**：样本不足的长周期自动减少折数（<2 折报"样本不足"），
  260 根K线跑 `1y` 会提示不足——这是诚实的样本约束，不是bug；
- `--save` 落库 `backtest_stats` 表，跨日对比模型稳定性。

### 方法论边界（诚实约束）

- **ensemble 回测 = 技术 + ARIMA(fast) 按周期权重重归一**。八因子
  观点需要逐日的历史宏观截面（当时的TIPS/DXY/GPR/持仓），无法在
  仅有价格序列的前提下重放，因此不参与回测——实盘命中率由
  forecast_store 跟踪闭环度量（这才是因子观点的"回测"）。
- ARIMA 回测用单阶 (1,1,1) 提速（正式预测仍按 AIC 三阶选优）。
- 回测命中率解读：方向命中 ~55-60% + 区间宽度合理即有正期望；
  低于 50% 先怀疑数据/权重，再怀疑市场。

## 跟进分析（followup）

```
python scripts/gold_cli.py followup              # 自动复盘+统计+校准
python scripts/gold_cli.py followup --no-auto    # 只看统计
python scripts/gold_cli.py followup --markdown   # 落盘 markdown
python scripts/gold_cli.py track --stats         # 纯命中率 JSON
```

三层度量：
1. **方向命中率**：总体/分周期/分标的（`hit_stats`）；
2. **概率校准（calibration）**：按预测胜率分桶（<45%/45~55%/
   55~65%/≥65%），对比「预测均值 vs 实际上涨率」——校准良好的
   预测应满足两者接近；系统性偏离说明概率标定需要修正（例如
   模型说 65% 的组实际只有 50% 上涨 → 过度自信，应压缩概率）；
3. **预测 vs 实现的平均收益差**（MAE 口径的实盘版）。

跟进分析 markdown 可直接同步知识库：
```
python scripts/kb_cli.py write --iid GC   # 摘要含最新预测
```

## 数据库表一览（gold_history.db）

| 表 | 用途 | 写入方 |
|---|---|---|
| daily_prices | 每日行情累积（PK: iid+date） | daily / backtest |
| forecasts | 每次预测快照（5周期×行） | analyze / daily |
| outcomes | 到期复盘结果 | track --resolve / followup |
| backtest_stats | 回测矩阵历史 | backtest --save |
