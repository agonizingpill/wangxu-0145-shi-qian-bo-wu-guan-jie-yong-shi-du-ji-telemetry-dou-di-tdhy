# 请求字段和参照关系

- `display-cabinet` 读取 room, material, floor_rh, ceil_rh, isolated，关联 无外部记录。示例请求 `{"ref": "cabinet-jade", "room": "临江一厅", "material": "漆木", "floor_rh": 45, "ceil_rh": 57, "isolated": true}`。
- `humidity-logger` 读取 serial, protocol, scale_bp, offset_bp，关联 无外部记录。示例请求 `{"ref": "logger-09", "serial": "RH-M-09", "protocol": 2, "scale_bp": 10000, "offset_bp": 50}`。
- `logger-loan` 读取 caretaker, start, stop, active，关联 cabinets, loggers。可选 `closed_at`（带时区闭馆时刻）必须落在借用区间内并与十分钟格边界对齐，结费命令据此划分白天/夜价格。示例请求 `{"ref": "loan-jade", "caretaker": "临江藏品组", "start": "2026-12-10T09:00:00+08:00", "stop": "2026-12-11T09:00:00+08:00", "active": true, "cabinets": "cabinet-jade", "loggers": "logger-09"}`。
- `rh-contract` 读取 request_version, expiry_minutes, quorum，关联 loans。示例请求 `{"ref": "contract-jade", "request_version": 2, "expiry_minutes": 30, "quorum": 2, "loans": "loan-jade"}`。
- `rh-roster` 读取 reviewer, alternate_rh, max_disagreement_bp，关联 schemas, cabinets。示例请求 `{"ref": "preservation-jade", "reviewer": "古材组", "alternate_rh": 55, "max_disagreement_bp": 450, "schemas": "contract-jade", "cabinets": "cabinet-jade"}`。

## 借展柜保管费结费

保管费按十分钟一格计算，白天格 200 分、夜价格 600 分。每格只认十个整分读数（`observed_at` 落在整分钟边界）的算术平均；半分钟等非整分读数只在 `extra_readings` 计数，绝不参与平均。整分均值（基点，整除）不超过 5400（54%）照收，超过即免收该格。

- `post-storage-bill`（operator/admin）读取 `loan`。对完整格按实测出账；跨闭馆的断测对（白天最后一格与夜里第一格）先暂收价格更低的白天格 200 分、夜里格暂免，并写入 `provisional` 台账。重复提交不会重复扣款。
- `settle-storage-bill`（operator/admin）读取 `loan`。断测两格的整分读数补齐后按实测重算：比暂收多则 `top_up` 补收、少则 `refund` 退还、相等记 0 金额的 `refund`（`adjustment_kind=none`）。未补齐时拒绝结清。
- `inspect-storage-bill`（所有角色）读取 `loan`，按借单号回查每格金额、暂收/最终总额与资金台账。

示例请求：`{"loan": "loan-bill"}`。返回的每格含 `slot_index`、`phase`、`whole_minutes`、`extra_readings`、`average_rh_percent`（断测暂收时为 `null`）、`tariff_cents`、`amount_cents`、`decision`、`state`。
