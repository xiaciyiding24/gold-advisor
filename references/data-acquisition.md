# 数据获取功能详解（v1.4.0）

实现：`gold_advisor/data_acquire.py`；CLI：`gold_cli.py acquire-data`；
MCP：`acquire_data`。本功能是独立入口，不修改原 `fetch_history` / `fetch_quote`。

## 1. 来源类型与获取方式

| 来源 | 方式 | 说明 | 触发条件 |
|---|---|---|---|
| api | market_backend | 内置行情后端链（东财 push2 → 新浪/腾讯 → yfinance → akshare → 本地库 → 缓存 → sample） | "拉数据/取行情/从API获取"，或指定标的与天数 |
| api | http_get_json | 任意返回 JSON 的公开接口（GET） | 用户给出接口 URL |
| database | local_price_store | daily 例行累积的本地 SQLite 价格库 | "从本地库/数据库取历史" |
| database | sqlite_query | 只读 SELECT 查询任意 SQLite 文件 | 用户给出 `.db`/`.sqlite` 路径与 SQL |
| file | read_csv | UTF-8 CSV，首行表头 | "从文件导入/读这个 CSV" |
| file | read_json | JSON 数组或 `{rows/data/items}` 包装 | "读这个 JSON" |
| web | http_get_text | 抓取网页并抽取纯文本正文（去脚本/样式/标签） | "抓网页/从网页提取信息" |

查看机器可读清单：`python scripts/gold_cli.py acquire-data --capabilities`。

## 2. 输入参数

`source_type`、`method`、`instrument`、`kind`、`days`、`refresh`、`url`、
`path`、`sql`、`capabilities`、`json`（详见 SKILL.md 参数表）。
MCP 工具签名同名，返回值即统一结果结构。

## 3. 统一返回结构

```json
{
  "ok": true,
  "source_type": "api",
  "source": "market_backend:GC",
  "method": "market_backend",
  "rows": [{"date": "2026-01-02", "close": 2650.0}],
  "columns": ["close", "date"],
  "row_count": 250,
  "data_quality": "live",
  "as_of": "2026-11-29",
  "warnings": [],
  "errors": [],
  "empty_reason": "",
  "meta": {"instrument": "GC", "name": "COMEX黄金"}
}
```

`data_quality` 沿用 live/local/cached/stale/mock/none；低于 live 必须在回答中
显著披露（见 `data-quality.md`）。

## 4. 异常与空数据处理

| 场景 | 结果 |
|---|---|
| 接口返回非 JSON / 无行 | `ok=false` + `empty_reason`，`errors` 写解析错误 |
| 文件不存在 / 非 UTF-8 / 二进制 | `ok=false` + 明确错误；二进制直接拒绝 |
| SQL 非 SELECT / SQLite 打不开 | `ok=false` + "仅允许只读 SELECT" / 错误信息 |
| 主机不在白名单 | `ok=false` + `empty_reason` 写明主机被拦截 |
| 网页空内容 / 无正文 | `ok=false` + `empty_reason` |
| 后端全失败 | 委托原链路的 `backend_errors` 原样透传，不吞错 |

原则：**空就是空**，不返回占位数字、不编造行情。

## 5. 权限与频率限制

配置项位于 `config.yaml: data_access`（`config.py:_DEFAULTS` 有同名默认值，
代码真实读取，非死键）：

- `enabled_source_types`：可整体关停某类来源；
- `allowed_hosts`：HTTP/网页主机白名单（后缀匹配），空=不限制；
- `allowed_roots`：本地文件路径白名单，空=不额外限制，但始终禁止 skill 包内文件；
- `min_interval_sec`：同主机/路径最小间隔（模块级 monotonic 计时），
  与东财 1.2s / 新浪 0.4s 等后端自带节流**叠加**；
- `max_rows`：单次返回行数上限；`web_text_chars`：网页正文截断长度。

## 6. 与现有功能衔接

```
acquire-data (新，独立) ──api.market_backend──> data_prices.fetch_history (原)
                       ──database.local_store──> data_price_store.get_history (原)
                       └─> rows ──> analysis-report (新) / 手工分析
fetch / analyze / daily / report (原流程) 完全不受影响
```
