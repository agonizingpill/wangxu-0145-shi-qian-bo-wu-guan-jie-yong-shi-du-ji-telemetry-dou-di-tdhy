# 业务操作路径

临江博物馆把便携湿度记录器借给展陈班组。值班员按出借区间和校对版本读取展柜特征，并据确认读数或保守兜底决定人工复核。

| 接续来源 | 操作 | 可核验结果 |
|---|---|---|
| 上游登记 | `display-cabinet` | `{"baseline": 51, "conservancy": "strict"}` |
| 上游登记 | `humidity-logger` | `{"format": "basis_points", "calibration": "RH-M-09/v2"}` |
| cabinets、loggers | `logger-loan` | `{"loan_state": "current", "first_at": 1796864400, "last_at": 1796950800}` |
| loans | `rh-contract` | `{"source_protocol": 2, "value_origin": "basis_points"}` |
| schemas、cabinets | `rh-roster` | `{"conservative_rh": 55, "route": "live_checked"}` |

先执行 `python3 -m app demo`。示例会在临时数据库内重放当前结果、传入脏输入、撤回源记录、重新读取下游结果。`fixtures/desk.json` 可作为真实输入格式示例。


`record-humidity-sample` 提交样本标识 `sample`、`roster`、`logger`、`cabinet`、`unit`、`value` 和带时区的 `observed_at`。协议 1/2/3 分别使用 `pct`、`bp`、`ppm`。读到 `fallback` 时查看 `reason` 并现场复核展柜。

## 借单结费

`logger-loan` 可携带 `closed_at` 登记闭馆时刻。读数齐备后由 operator/admin 执行 `post-storage-bill` 出暂收账：整分均值 54% 及以下的格照收，超过的格免收；跨闭馆断测的白天末格暂收 2 元、夜里首格暂免。馆员补登晚到读数后执行 `settle-storage-bill` 结清，系统给出补收或退还金额，全部资金动作可经 `inspect-storage-bill` 按借单号回查。详见 [保管费结费](billing.md)。
