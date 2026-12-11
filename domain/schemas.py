"""在线特征契约 · 湿签 · 博物馆借用湿度计遥测兜底。"""

from domain.contract import require_text, require_int
from domain import loans as loans_module
from runtime.errors import BusinessError


def derive(conn, request_version, expiry_minutes, quorum, loans):
    logger = conn.execute('SELECT protocol,format FROM loggers_current WHERE ref=?',(loans['loggers_ref'],)).fetchone()
    if request_version < logger['protocol'] or expiry_minutes > 180:
        raise BusinessError('Online reader cannot consume loan recorder contract',code='domain_rejection')
    return {'source_protocol':logger['protocol'],'value_origin':logger['format']}


def current(conn, reference):
    return conn.execute(
        "SELECT * FROM schemas_current WHERE ref=?",
        (reference,),
    ).fetchone()


def read_live(conn, reference):
    row = current(conn, reference)
    if row is None or row["withdrawn"]:
        return None
    loans = loans_module.read_live(conn, row["loans_ref"])
    if loans is None or loans["revision"] != row["loans_revision"]:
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
    request_version = require_int(body, 'request_version', 1, 3)
    expiry_minutes = require_int(body, 'expiry_minutes', 1, 1440)
    quorum = require_int(body, 'quorum', 1, 50)
    loans = loans_module.read_live(conn, require_text(body, 'loans', limit=80))
    if loans is None:
        raise BusinessError("Unavailable loans reference", code="stale_reference")
    outcome = derive(conn, request_version, expiry_minutes, quorum, loans)
    record = {
        'request_version': request_version,
        'expiry_minutes': expiry_minutes,
        'quorum': quorum,
        'loans_ref': loans["ref"],
        'loans_revision': loans["revision"],
        **outcome,
    }
    save(conn, reference, observed + 1, 0, source, observed or None, record)
    return dict(current(conn, reference))


def save(conn, reference, revision, withdrawn, source, prior, record):
    conn.execute(
        "INSERT INTO schemas_revisions (ref, revision, withdrawn, source, prior, request_version, expiry_minutes, quorum, source_protocol, value_origin, loans_ref, loans_revision) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (reference, revision, withdrawn, source, prior, *(record[k] for k in (
            'request_version',
            'expiry_minutes',
            'quorum',
            'source_protocol',
            'value_origin',
            'loans_ref',
            'loans_revision',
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
        "SELECT * FROM schemas_revisions WHERE ref=? AND revision<? ORDER BY revision DESC LIMIT ?",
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
        "SELECT ref FROM schemas_current WHERE ref>? AND withdrawn=0 ORDER BY ref",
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
