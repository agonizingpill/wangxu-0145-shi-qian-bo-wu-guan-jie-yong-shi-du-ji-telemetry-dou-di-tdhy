# 请求字段和参照关系

- `display-cabinet` 读取 room, material, floor_rh, ceil_rh, isolated，关联 无外部记录。示例请求 `{"ref": "cabinet-jade", "room": "临江一厅", "material": "漆木", "floor_rh": 45, "ceil_rh": 57, "isolated": true}`。
- `humidity-logger` 读取 serial, protocol, scale_bp, offset_bp，关联 无外部记录。示例请求 `{"ref": "logger-09", "serial": "RH-M-09", "protocol": 2, "scale_bp": 10000, "offset_bp": 50}`。
- `logger-loan` 读取 caretaker, start, stop, active，关联 cabinets, loggers。示例请求 `{"ref": "loan-jade", "caretaker": "临江藏品组", "start": "2026-12-10T09:00:00+08:00", "stop": "2026-12-11T09:00:00+08:00", "active": true, "cabinets": "cabinet-jade", "loggers": "logger-09"}`。
- `rh-contract` 读取 request_version, expiry_minutes, quorum，关联 loans。示例请求 `{"ref": "contract-jade", "request_version": 2, "expiry_minutes": 30, "quorum": 2, "loans": "loan-jade"}`。
- `rh-roster` 读取 reviewer, alternate_rh, max_disagreement_bp，关联 schemas, cabinets。示例请求 `{"ref": "preservation-jade", "reviewer": "古材组", "alternate_rh": 55, "max_disagreement_bp": 450, "schemas": "contract-jade", "cabinets": "cabinet-jade"}`。
