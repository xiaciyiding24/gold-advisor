# 知识库同步（knowledge-base）

支持 11 类目标：markdown / obsidian / sqlite / json / csv /
**ima（腾讯ima）** / **dify** / notion / yuque（语雀）/ siyuan（思源）/ flomo。

## 概念

- **目标（target）**：一个登记的知识库端点，`kb_cli.py add-target` 登记，
  状态存 `~/.gold-advisor/state/kb_state.json`（env GOLD_ADVISOR_STATE_DIR 可覆盖）。
- **载荷（bundle）**：每次分析产出的同步单元，含预测 JSON、因子表、
  摘要 Markdown。
- **幂等**：状态文件按「目标 × key」记录内容 hash 与远端 ID：
  未变跳过 / 变了更新 / 新建；ima 无更新接口 → 追加更新段（三态幂等）。
- **失败隔离**：多目标同步逐目标 try/except，单目标故障不影响其余，
  返回 (成功名单, 失败名单, 明细)。

## 同步内容

| what | 内容 | 用途 |
|---|---|---|
| forecast | 预测 JSON（含机器可读行 `<!-- gold-forecast: {...} -->`） | 复盘检索 |
| factors | 八因子表 + 总分 | 历史对比 |
| summary | 分析摘要 Markdown | 人读 |

只支持以上三项。`build_bundle` 只解析 forecast / factors / summary，
其余取值会被静默忽略——不要传 report / history。

## CLI

```
python scripts/kb_cli.py add-target ima1 --type ima --options token=xxx,lib=yyy
python scripts/kb_cli.py add-target ob --type obsidian --path D:\ObsidianVault\Gold
python scripts/kb_cli.py add-target dify1 --type dify --options api_key=xxx,url=yyy
python scripts/kb_cli.py list-targets
python scripts/kb_cli.py write --iid GC --what forecast,factors,summary
python scripts/kb_cli.py read --iid GC --target ob          # 读回最近预测
python scripts/kb_cli.py search "实际利率" --target ob       # 全文检索
python scripts/kb_cli.py compare --iid GC --target ob         # 与历史预测对比
python scripts/kb_cli.py remove-target ima1
```

## 凭证

全部走环境变量或 add-target --options，禁止硬编码：
`IMA_*`、`DIFY_API_KEY/DIFY_URL`、`NOTION_TOKEN`、`YUQUE_TOKEN`、
`SIYUAN_TOKEN`、`FLOMO_URL`（flomo 用的是官方 API 地址，不是 token）。

## ima 注意事项（历史坑）

- 订阅库正文(错误码220030)不可拉取，只写；
- 搜索接口不稳定，聚合多次结果并容错；
- limit ≤ 20；更新走 md5 幂等追加；20002 限频自动节流；100009 自动分块。
