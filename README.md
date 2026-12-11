# 湿签 · 博物馆借用湿度计遥测兜底

临江博物馆把便携湿度记录器借给展陈班组。值班员按出借区间和校对版本读取展柜特征，并据确认读数或保守兜底决定人工复核。

## 工作台命令

| 操作 | HTTP / CLI 命令 | 主输入 | 结果字段 |
|---|---|---|---|
| 展柜保存口径 | `display-cabinet` | room, material, floor_rh, ceil_rh, isolated | baseline, conservancy |
| 借用湿度记录器档案 | `humidity-logger` | serial, protocol, scale_bp, offset_bp | format, calibration |
| 湿度计跨柜借用单 | `logger-loan` | caretaker, start, stop, active | first_at, last_at, loan_state |
| 在线特征契约 | `rh-contract` | request_version, expiry_minutes, quorum | source_protocol, value_origin |
| 馆方保守读数值班配置 | `rh-roster` | reviewer, alternate_rh, max_disagreement_bp | conservative_rh, route |

首次启动需要 Python 3.11.2，无需安装依赖。数据库默认写到 `data/service.sqlite3`。

```sh
python3 -m app seed
python3 -m app demo
python3 -m app commands --role operator
python3 -m app call inspect-rh-roster --body '{"ref": "preservation-jade"}' 
python3 -m unittest
pytest -q
docker compose up -d --build --wait
```

HTTP 的 `POST /session` 接收 `role` 与 `password`，业务指令由 `POST /commands/<命令>` 执行。观测、操作、管理角色的本地开发密码依次为 `viewer-demo`、`operator-demo`、`admin-demo`。

每个业务命令都有 `inspect-`、`history-`、`withdraw-` 和 `list-` 对应入口。首次登记使用 0 版；更新携带 `expected_revision`。查询会逐层核对发布或撤回记录。只有管理角色可撤回记录，历史读取限于操作和管理角色。

运行说明见 [HTTP 命令](docs/http.md)、[持久化](docs/persistence.md)、[业务操作](docs/workflow.md)。采用 MIT 许可证。


## 在线接口

按设备协议换算并校准湿度，班组每次读取只使用本展柜、本借用版及当前时点窗口的样本。样本不足、借用冲突、值差过大及协议不兼容均返回人工复核。

```sh
python3 -m app call read-cabinet-humidity --body '{"roster": "preservation-jade", "read_version": 2, "as_of": "2026-12-10T09:35:00+08:00"}'
```

确认数据的在线传播时，查询 `inspect-rh` 可读取持久化回执。

## 保管费结费

借展柜按十分钟一格结保管费：每格只认十个整分读数的平均湿度，54% 及以下照收（白天 2 元、夜里 6 元），超过免收；半分钟多报读数不参与平均。跨闭馆的断测对先暂收低价格的白天格、夜里格免收，读数补齐后再按实测多退少补。

```sh
python3 -m app call post-storage-bill --body '{"loan": "loan-bill"}' --role operator
python3 -m app call settle-storage-bill --body '{"loan": "loan-bill"}' --role operator --request-key settle-1
python3 -m app call inspect-storage-bill --body '{"loan": "loan-bill"}'
```

结费口径、断测暂收规则与幂等保证见 [保管费结费](docs/billing.md)。
