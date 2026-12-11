"""Construct the 34-slot billing scenario used by the storage-fee tests.

布局：借用区间 340 分钟 = 34 个十分钟格；闭馆时刻在第 32 格结束处，
即白天 32 格、夜里 2 格。白天末格（index 31）与夜里首格（index 32）断测，
其余 32 格各有十个整分读数，后半段另加五个半分钟多报读数。
"""
from datetime import datetime, timedelta, timezone

from domain import humidity_features

SLOT = 600
MINUTE = 60
TOTAL_SLOTS = 34
DAY_SLOTS = 32
OUTAGE_DAY = 31
OUTAGE_NIGHT = 32
CST = timezone(timedelta(hours=8))
START = datetime(2026, 12, 12, 9, 0, tzinfo=CST)


def iso(moment):
    return moment.isoformat()


def build_loan(conn, *, ref='loan-bill', cabinet='cabinet-bill', logger='logger-bill',
               contract='contract-bill', roster='roster-bill'):
    from domain import cabinets, loans, loggers, rosters, schemas
    start, stop = START, START + timedelta(minutes=TOTAL_SLOTS * 10)
    closed = START + timedelta(minutes=DAY_SLOTS * 10)
    cabinets.apply(conn, {
        'ref': cabinet, 'room': '临江二厅', 'material': '陶瓷',
        'floor_rh': 40, 'ceil_rh': 70, 'isolated': True,
    }, 'operator')
    loggers.apply(conn, {
        'ref': logger, 'serial': 'RH-BILL-01', 'protocol': 2,
        'scale_bp': 10000, 'offset_bp': 0,
    }, 'operator')
    loans.apply(conn, {
        'ref': ref, 'caretaker': '借展班组', 'start': iso(start), 'stop': iso(stop),
        'active': True, 'closed_at': iso(closed), 'cabinets': cabinet, 'loggers': logger,
    }, 'operator')
    schemas.apply(conn, {
        'ref': contract, 'request_version': 2, 'expiry_minutes': 30,
        'quorum': 1, 'loans': ref,
    }, 'operator')
    rosters.apply(conn, {
        'ref': roster, 'reviewer': '结费组', 'alternate_rh': 50,
        'max_disagreement_bp': 10000, 'schemas': contract, 'cabinets': cabinet,
    }, 'operator')
    return {'ref': ref, 'start': int(start.timestamp()), 'closed_at': int(closed.timestamp()),
            'stop': int(stop.timestamp())}


def add_samples(conn, loan_ref, pattern, *, extra_half_minutes=True,
                outage=(OUTAGE_DAY, OUTAGE_NIGHT), id_prefix='bill'):
    """pattern: 长度 34 的列表，每项给出该格十个整分读数（基点）；断测格给 []。"""
    loan = conn.execute('SELECT revision FROM loans_current WHERE ref=?', (loan_ref,)).fetchone()
    revision = loan['revision']
    rows = []
    serial = 0
    for index, values in enumerate(pattern):
        if index in outage:
            continue
        slot_start = int(START.timestamp()) + index * SLOT
        for minute, basis in enumerate(values):
            serial += 1
            rows.append((f'{id_prefix}-{serial}', loan_ref, revision, slot_start + minute * MINUTE, basis))
        if extra_half_minutes:
            # 后半段（第 6..10 个整分）每到半分钟多报一笔，全部是非整分读数。
            for minute in range(5, 10):
                serial += 1
                rows.append((f'{id_prefix}-{serial}', loan_ref, revision,
                             slot_start + minute * MINUTE + 30, basis))
    conn.executemany('INSERT OR IGNORE INTO humidity_samples VALUES (?,?,?,?,?)', rows)
    return len(rows)


def fiftytwo_fiftysix_pattern():
    """前五个整分 52%、后五个 56%：整分均值恰好 54%，照收；半分钟多报不改变结论。"""
    pattern = []
    for index in range(TOTAL_SLOTS):
        if index in (OUTAGE_DAY, OUTAGE_NIGHT):
            pattern.append([])
        else:
            pattern.append([5200] * 5 + [5600] * 5)
    return pattern


def backfill_outage(conn, loan_ref, day_values, night_values, *, offset_serial=100000):
    loan = conn.execute('SELECT revision FROM loans_current WHERE ref=?', (loan_ref,)).fetchone()
    base = int(START.timestamp())
    rows = []
    serial = offset_serial
    for index, values in ((OUTAGE_DAY, day_values), (OUTAGE_NIGHT, night_values)):
        slot_start = base + index * SLOT
        for minute, basis in enumerate(values):
            serial += 1
            rows.append((f'bill-fill-{serial}', loan_ref, loan['revision'],
                         slot_start + minute * MINUTE, basis))
    conn.executemany('INSERT OR IGNORE INTO humidity_samples VALUES (?,?,?,?,?)', rows)
    return len(rows)
