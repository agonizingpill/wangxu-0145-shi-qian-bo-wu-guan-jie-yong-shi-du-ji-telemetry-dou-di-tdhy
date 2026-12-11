"""湿度计跨柜借用单 · 湿签 · 博物馆借用湿度计遥测兜底。"""
from datetime import datetime
from domain.contract import require_text, require_int, require_bool
from domain import cabinets as cabinets_module
from domain import loggers as loggers_module
from runtime.errors import BusinessError


def derive(conn, caretaker, start, stop, active, cabinets, loggers):
    try:
        start_at, stop_at = datetime.fromisoformat(start),datetime.fromisoformat(stop)
        if start_at.utcoffset() is None or stop_at.utcoffset() is None or not 0 < (stop_at-start_at).total_seconds() <= 7*86400:
            raise ValueError('loan interval')
    except ValueError:
        raise BusinessError('Logger loan needs an ordered zoned interval at most one week',code='domain_rejection') from None
    return {'first_at':int(start_at.timestamp()),'last_at':int(stop_at.timestamp()),'loan_state':'current' if active else 'returned'}


def current(conn, reference):
    return conn.execute(
        "SELECT * FROM loans_current WHERE ref=?",
        (reference,),
    ).fetchone()


def read_live(conn, reference):
    row = current(conn, reference)
    if row is None or row["withdrawn"]:
        return None
    cabinets = cabinets_module.read_live(conn, row["cabinets_ref"])
    if cabinets is None or cabinets["revision"] != row["cabinets_revision"]:
        return None
    loggers = loggers_module.read_live(conn, row["loggers_ref"])
    if loggers is None or loggers["revision"] != row["loggers_revision"]:
        return None
    return dict(row)


def apply(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    expect = require_int(body, "expected_revision", 0, 1000000000, default=0)
    source = require_text(body, "source", limit=80, default=role)
    old = current(conn, reference)
    observed = old["revision"] if old else 0
    if expect != observed:
        raise BusinessError("Revision changed since last inspection", code="stale_revision")
    if old and old["withdrawn"]:
        raise BusinessError("Withdrawn references are closed", code="withdrawn")
    caretaker = require_text(body, 'caretaker')
    start = require_text(body, 'start')
    stop = require_text(body, 'stop')
    active = require_bool(body, 'active')
    cabinets = cabinets_module.read_live(conn, require_text(body, 'cabinets', limit=80))
    if cabinets is None:
        raise BusinessError("Unavailable cabinets reference", code="stale_reference")
    loggers = loggers_module.read_live(conn, require_text(body, 'loggers', limit=80))
    if loggers is None:
        raise BusinessError("Unavailable loggers reference", code="stale_reference")
    outcome = derive(conn, caretaker, start, stop, active, cabinets, loggers)
    record = {
        'caretaker': caretaker,
        'start': start,
        'stop': stop,
        'active': active,
        'cabinets_ref': cabinets["ref"],
        'cabinets_revision': cabinets["revision"],
        'loggers_ref': loggers["ref"],
        'loggers_revision': loggers["revision"],
        **outcome,
    }
    save(conn, reference, observed + 1, 0, source, observed or None, record)
    return dict(current(conn, reference))


def save(conn, reference, revision, withdrawn, source, prior, record):
    conn.execute(
        "INSERT INTO loans_revisions (ref, revision, withdrawn, source, prior, caretaker, start, stop, active, first_at, last_at, loan_state, cabinets_ref, cabinets_revision, loggers_ref, loggers_revision) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (reference, revision, withdrawn, source, prior, *(record[k] for k in (
            'caretaker',
            'start',
            'stop',
            'active',
            'first_at',
            'last_at',
            'loan_state',
            'cabinets_ref',
            'cabinets_revision',
            'loggers_ref',
            'loggers_revision',
        ))),
    )


def inspect(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    row = current(conn, reference)
    if row is None:
        raise BusinessError("Reference does not exist", 404, code="not_found")
    active = read_live(conn, reference)
    if active is None and role == "viewer":
        return {"ref": reference, "revision": row["revision"], "status": "unavailable"}
    return {**dict(row), "status": "current" if active is not None else "unavailable"}


def history(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    prior_to = require_int(body, "before_revision", 1, 1000000001, default=1000000001)
    maximum = require_int(body, "limit", 1, 100, default=25)
    rows = conn.execute(
        "SELECT * FROM loans_revisions WHERE ref=? AND revision<? ORDER BY revision DESC LIMIT ?",
        (reference, prior_to, maximum),
    ).fetchall()
    if not rows and current(conn, reference) is None:
        raise BusinessError("Reference does not exist", 404, code="not_found")
    return {"ref": reference, "revisions": [dict(row) for row in rows]}


def withdraw(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    expect = require_int(body, "expected_revision", 1, 1000000000)
    reason = require_text(body, "reason", limit=80)
    old = current(conn, reference)
    if old is None:
        raise BusinessError("Reference does not exist", 404, code="not_found")
    if old["revision"] != expect:
        raise BusinessError("Revision changed since last inspection", code="stale_revision")
    if old["withdrawn"]:
        return {"ref": reference, "revision": expect, "status": "withdrawn"}
    save(conn, reference, expect + 1, 1, reason, expect, old)
    return {"ref": reference, "revision": expect + 1, "status": "withdrawn"}


def available(conn, body, role):
    cursor = require_text(body, "after", limit=80, default="", allow_empty=True)
    maximum = require_int(body, "limit", 1, 100, default=25)
    candidates = conn.execute(
        "SELECT ref FROM loans_current WHERE ref>? AND withdrawn=0 ORDER BY ref",
        (cursor,),
    )
    entries = []
    for candidate in candidates:
        row = read_live(conn, candidate["ref"])
        if row is not None:
            entries.append(row)
            if len(entries) >= maximum:
                break
    return {"entries": entries, "after": entries[-1]["ref"] if len(entries) == maximum else None}
