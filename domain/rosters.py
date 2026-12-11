"""馆方保守读数值班配置 · 湿签 · 博物馆借用湿度计遥测兜底。"""

from domain.contract import require_text, require_int
from domain import schemas as schemas_module
from domain import cabinets as cabinets_module
from runtime.errors import BusinessError


def derive(conn, reviewer, alternate_rh, max_disagreement_bp, schemas, cabinets):
    if len(reviewer)<2:
        raise BusinessError('A conservation roster needs an accountable reviewer',code='domain_rejection')
    inside = cabinets['floor_rh']<=alternate_rh<=cabinets['ceil_rh']
    if schemas['loans_ref'] and inside:
        return {'conservative_rh':alternate_rh,'route':'live_checked'}
    return {'conservative_rh':cabinets['baseline'],'route':'manual'}


def current(conn, reference):
    return conn.execute(
        "SELECT * FROM rosters_current WHERE ref=?",
        (reference,),
    ).fetchone()


def read_live(conn, reference):
    row = current(conn, reference)
    if row is None or row["withdrawn"]:
        return None
    schemas = schemas_module.read_live(conn, row["schemas_ref"])
    if schemas is None or schemas["revision"] != row["schemas_revision"]:
        return None
    cabinets = cabinets_module.read_live(conn, row["cabinets_ref"])
    if cabinets is None or cabinets["revision"] != row["cabinets_revision"]:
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
    reviewer = require_text(body, 'reviewer')
    alternate_rh = require_int(body, 'alternate_rh', 0, 100)
    max_disagreement_bp = require_int(body, 'max_disagreement_bp', 0, 10000)
    schemas = schemas_module.read_live(conn, require_text(body, 'schemas', limit=80))
    if schemas is None:
        raise BusinessError("Unavailable schemas reference", code="stale_reference")
    cabinets = cabinets_module.read_live(conn, require_text(body, 'cabinets', limit=80))
    if cabinets is None:
        raise BusinessError("Unavailable cabinets reference", code="stale_reference")
    outcome = derive(conn, reviewer, alternate_rh, max_disagreement_bp, schemas, cabinets)
    record = {
        'reviewer': reviewer,
        'alternate_rh': alternate_rh,
        'max_disagreement_bp': max_disagreement_bp,
        'schemas_ref': schemas["ref"],
        'schemas_revision': schemas["revision"],
        'cabinets_ref': cabinets["ref"],
        'cabinets_revision': cabinets["revision"],
        **outcome,
    }
    save(conn, reference, observed + 1, 0, source, observed or None, record)
    return dict(current(conn, reference))


def save(conn, reference, revision, withdrawn, source, prior, record):
    conn.execute(
        "INSERT INTO rosters_revisions (ref, revision, withdrawn, source, prior, reviewer, alternate_rh, max_disagreement_bp, conservative_rh, route, schemas_ref, schemas_revision, cabinets_ref, cabinets_revision) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (reference, revision, withdrawn, source, prior, *(record[k] for k in (
            'reviewer',
            'alternate_rh',
            'max_disagreement_bp',
            'conservative_rh',
            'route',
            'schemas_ref',
            'schemas_revision',
            'cabinets_ref',
            'cabinets_revision',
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
        "SELECT * FROM rosters_revisions WHERE ref=? AND revision<? ORDER BY revision DESC LIMIT ?",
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
        "SELECT ref FROM rosters_current WHERE ref>? AND withdrawn=0 ORDER BY ref",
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
