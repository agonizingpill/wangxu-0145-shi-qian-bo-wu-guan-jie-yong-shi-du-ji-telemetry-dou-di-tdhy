"""Install stable fixtures and replay the actual command handlers."""
import json
from pathlib import Path

from domain import cabinets, loggers, loans, schemas, rosters
from domain import humidity_features
from runtime.errors import BusinessError

DATA = Path(__file__).resolve().parents[1] / "fixtures" / "desk.json"
MODULES = {
    'cabinets': cabinets,
    'loggers': loggers,
    'loans': loans,
    'schemas': schemas,
    'rosters': rosters,
}


def samples():
    return json.loads(DATA.read_text(encoding="utf-8"))


def seed(conn):
    source = samples()
    for key, module in MODULES.items():
        record = source[key]
        if module.current(conn, record["ref"]) is None:
            module.apply(conn, record, "operator")
    loan = loans.read_live(conn,'loan-jade')
    if loan is not None and loan['revision']==1:
        conn.executemany('INSERT OR IGNORE INTO humidity_samples VALUES (?,?,?,?,?)', [
            ('reading-12','loan-jade',1,humidity_features.epoch('2026-12-10T09:10:00+08:00'),5000),
            ('reading-34','loan-jade',1,humidity_features.epoch('2026-12-10T09:25:00+08:00'),5200),
        ])
    return {"examples": len(source), "desk": 'preservation-jade'}


def demo(conn):
    source = samples()
    target = source['rosters']["ref"]
    online = humidity_features.online(conn, {'roster': 'preservation-jade', 'read_version': 2, 'as_of': '2026-12-10T09:35:00+08:00'}, 'viewer')
    clean = rosters.inspect(conn, {"ref": target}, "viewer")
    changed = {**source['rosters'], **{'alternate_rh': 90}, "ref": "correction-example"}
    dirty = rosters.apply(conn, changed, "operator")
    reference = source['cabinets']["ref"]
    stop = cabinets.withdraw(conn, {"ref": reference, "expected_revision": 1, "reason": "source change"}, "admin")
    now = rosters.inspect(conn, {"ref": target}, "viewer")
    return {"online": online, "result": clean, "dirty": dirty, "source_revision": stop, "current_view": now}
