# 借展柜保管费结费

借展柜按十分钟一格计保管费，馆员在借用登记里直接给借单结费，并按借单号回查每格金额。

## 计费口径

1. 借用区间必须按十分钟（600 秒）整格对齐；`logger-loan` 的可选字段 `closed_at` 记录闭馆时刻，同样要求落在格边界上。闭馆之前的格为白天格（200 分/格），闭馆及之后的格为夜价格（600 分/格）。
2. 每格只认**十个整分读数**：`humidity_samples.observed_at` 能被 60 整除的样本。落在半分钟等非整分位置的多报读数不参与平均，只在该格的 `extra_readings` 里计数留痕。
3. 整分均值按基点算术平均后整除（100 bp = 1%）。均值不超过 5400 bp（54%，含等于）照收该格，超过 54% 免收该格。
   - 例：前五个整分 52%、后五个 56%，整分均值为 54%，照收；后半段每格五个半分钟多报读数（56%）被剔除，不会把结果推到 56%。
4. 非断测格必须凑齐十个整分读数，只有 1–9 个时返回 `incomplete_slot_readings`，要求先补登，不允许按部分读数出账。

## 跨闭馆断测的暂收与结清

断测正好跨过闭馆时，白天最后一格与夜里第一格都没有读数。馆方持除湿机用电签单要收夜班费，借展方持同格柜门结露证据要免夜班费，双方约定由结费系统决定：

- `post-storage-bill` 暂收**价格更低**的白天格（200 分，`provisional_charge`），夜里格暂免（`provisional_waive`，0 分），其余各格按实测出账。断测集合不是相邻的“白天末格 + 夜里首格”时拒绝出账（`unexpected_outage_set` / `outage_not_across_closing`）。
- 馆员通过 `record-humidity-sample` 补登晚到的测湿记录后，`settle-storage-bill` 按两格实测重算整张单：
  - 最终额低于暂收额 → `refund` 退还差额；
  - 高于暂收额 → `top_up` 补收差额；
  - 相等 → 0 金额调整，`adjustment_kind=none`。
  断测读数未补齐时返回 `outage_still_open`，不允许结清。

## 幂等与并发

- 所有金额以整数“分”（`*_cents`）存储，避免浮点误差。
- 每笔资金动作写入 `billing_postings`，同一借单的 `provisional`、`final` 阶段各只有一条（`UNIQUE(loan, stage)`）。重复提交结费命令直接回放既有台账，不重复扣款或退款。
- HTTP 客户端可携带 `Idempotency-Key`：断线后用同一键重试，返回首次结果；同键配不同请求体会被拒绝。
- 写事务以 `BEGIN IMMEDIATE` 取锁，两人同时结清时只有一人能写入 final 台账，另一人收到约束冲突后可重新查询到同一结果。

## 查询性能

`inspect-storage-bill` 只走 `billing_slots` 与 `billing_postings` 的借单号索引。一张记满 32 格实测加两格断测（共 34 格）的借单，连续查询 64 次至少 61 次在 8 毫秒内返回（见 `tests/test_billing.py::QueryPerformanceTests`，以临时 SQLite 文件实测）。

## 命令一览

| 命令 | 角色 | 输入 | 关键结果 |
|---|---|---|---|
| `post-storage-bill` | operator/admin | `{"loan": "..."}` | 各格金额、`provisional_total_cents`、暂收台账 |
| `settle-storage-bill` | operator/admin | `{"loan": "..."}` | `final_total_cents`、`net_adjustment_cents`、`adjustment_kind` |
| `inspect-storage-bill` | 全部角色 | `{"loan": "..."}` | 每格金额与全部资金台账 |
