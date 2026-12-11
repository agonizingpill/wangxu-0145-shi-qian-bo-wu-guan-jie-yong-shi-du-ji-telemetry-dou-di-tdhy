"""借展柜保管费结费 · 十分钟一格 · 湿签。

每格只认十个整分（observed_at 落在整分钟边界）读数，半分钟等非整分读数一律剔除，
不参与平均。整分平均湿度（基点）超过 FREEZE_AVG_BP 即免收保管费。
跨闭馆的断测对（白天末格 + 夜里首格）先暂收价格更低的白天格、夜里格免收，
等两格整分读数补齐后再按实测结清，多退少补。
金额一律以整数“分”存储，避免浮点误差。
"""
from domain import loans as loans_module
from domain.contract import require_int, require_text
from runtime.errors import BusinessError

SLOT_SECONDS = 600
MINUTE_SECONDS = 60
WHOLE_MINUTES_PER_SLOT = 10
DAY_TARIFF_CENTS = 200
NIGHT_TARIFF_CENTS = 600
FREEZE_AVG_BP = 5400
TARIFF = {'day': DAY_TARIFF_CENTS, 'night': NIGHT_TARIFF_CENTS}


def _loan(conn, reference):
    loan = loans_module.current(conn, reference)
    if loan is None or loan['withdrawn']:
        raise BusinessError('Loan does not exist or is withdrawn', 404, code='not_found')
    if loan['closed_at'] is None:
        raise BusinessError('Loan needs a closing time before billing', code='missing_closing_time')
    return loan


def _slot_phase(starts_at, closed_at):
    return 'day' if starts_at < closed_at else 'night'


def _collect_slots(conn, loan):
    """读取全部样本并按格聚合，整分读数与非整分读数分开计数。"""
    first_at, last_at = loan['first_at'], loan['last_at']
    count = (last_at - first_at) // SLOT_SECONDS
    rows = conn.execute(
        '''SELECT observed_at, basis_points FROM humidity_samples
           WHERE loan=? AND loan_revision=? AND observed_at>=? AND observed_at<?
           ORDER BY observed_at''',
        (loan['ref'], loan['revision'], first_at, last_at),
    ).fetchall()
    slots = []
    for index in range(count):
        starts_at = first_at + index * SLOT_SECONDS
        whole, extra = {}, 0
        for row in rows:
            if not starts_at <= row['observed_at'] < starts_at + SLOT_SECONDS:
                continue
            if row['observed_at'] % MINUTE_SECONDS == 0:
                whole[row['observed_at']] = row['basis_points']
            else:
                extra += 1
        slots.append({
            'slot_index': index,
            'starts_at': starts_at,
            'phase': _slot_phase(starts_at, loan['closed_at']),
            'whole': whole,
            'extra_readings': extra,
        })
    return slots


def _evaluate(slot):
    """按整分读数给出单格金额与判定；不完整的格返回 None 等待补齐。"""
    minutes = len(slot['whole'])
    if minutes == 0:
        return None
    if minutes != WHOLE_MINUTES_PER_SLOT:
        raise BusinessError(
            f"Slot {slot['slot_index']} only has {minutes} whole-minute readings",
            code='incomplete_slot_readings')
    average_bp = sum(slot['whole'].values()) // WHOLE_MINUTES_PER_SLOT
    tariff = TARIFF[slot['phase']]
    charged = average_bp <= FREEZE_AVG_BP
    return {
        'whole_minutes': minutes,
        'average_bp': average_bp,
        'tariff_cents': tariff,
        'amount_cents': tariff if charged else 0,
        'decision': 'charged' if charged else 'waived',
    }


def _check_outage_pair(outages, loan):
    """断测必须正好是跨过闭馆的相邻两格：白天最后一格与夜里第一格。"""
    if len(outages) != 2:
        raise BusinessError('Billing expects exactly two outage slots across closing',
                            code='unexpected_outage_set')
    day_slot, night_slot = outages
    if (day_slot['phase'] != 'day' or night_slot['phase'] != 'night'
            or night_slot['slot_index'] != day_slot['slot_index'] + 1):
        raise BusinessError('Outage pair must be the last day slot and first night slot',
                            code='outage_not_across_closing')
    expected_day_start = loan['closed_at'] - SLOT_SECONDS
    if day_slot['starts_at'] != expected_day_start:
        raise BusinessError('Outage pair must straddle the recorded closing time',
                            code='outage_not_across_closing')


def compute_provisional(conn, loan):
    slots = _collect_slots(conn, loan)
    records, outages, total = [], [], 0
    for slot in slots:
        result = _evaluate(slot)
        if result is None:
            outages.append(slot)
            continue
        total += result['amount_cents']
        records.append({
            'loan': loan['ref'], 'slot_index': slot['slot_index'], 'phase': slot['phase'],
            'starts_at': slot['starts_at'], 'state': 'provisional',
            'extra_readings': slot['extra_readings'], **result,
        })
    _check_outage_pair(outages, loan)
    # 结费系统决定：暂收价格更低的白天格（2 元），夜里格（6 元）先免收。
    day_slot, night_slot = outages
    provisional = [
        {'loan': loan['ref'], 'slot_index': day_slot['slot_index'], 'phase': 'day',
         'starts_at': day_slot['starts_at'], 'whole_minutes': 0, 'extra_readings': day_slot['extra_readings'],
         'average_bp': None, 'tariff_cents': DAY_TARIFF_CENTS, 'amount_cents': DAY_TARIFF_CENTS,
         'decision': 'provisional_charge', 'state': 'provisional'},
        {'loan': loan['ref'], 'slot_index': night_slot['slot_index'], 'phase': 'night',
         'starts_at': night_slot['starts_at'], 'whole_minutes': 0, 'extra_readings': night_slot['extra_readings'],
         'average_bp': None, 'tariff_cents': NIGHT_TARIFF_CENTS, 'amount_cents': 0,
         'decision': 'provisional_waive', 'state': 'provisional'},
    ]
    total += DAY_TARIFF_CENTS
    records.extend(provisional)
    records.sort(key=lambda item: item['slot_index'])
    return records, total


def compute_final(conn, loan):
    slots = _collect_slots(conn, loan)
    if any(len(slot['whole']) == 0 for slot in slots):
        raise BusinessError('Outage readings must be backfilled before final settlement',
                            code='outage_still_open')
    records, total = [], 0
    for slot in slots:
        result = _evaluate(slot)
        total += result['amount_cents']
        records.append({
            'loan': loan['ref'], 'slot_index': slot['slot_index'], 'phase': slot['phase'],
            'starts_at': slot['starts_at'], 'state': 'final',
            'extra_readings': slot['extra_readings'], **result,
        })
    return records, total


def _save_slots(conn, records):
    conn.execute('DELETE FROM billing_slots WHERE loan=?', (records[0]['loan'],))
    conn.executemany(
        '''INSERT INTO billing_slots (loan, slot_index, phase, starts_at, whole_minutes,
               extra_readings, average_bp, tariff_cents, amount_cents, decision, state)
           VALUES (:loan,:slot_index,:phase,:starts_at,:whole_minutes,:extra_readings,
               :average_bp,:tariff_cents,:amount_cents,:decision,:state)''',
        records,
    )


def _slot_payload(row):
    return {
        'slot_index': row['slot_index'], 'phase': row['phase'], 'starts_at': row['starts_at'],
        'whole_minutes': row['whole_minutes'], 'extra_readings': row['extra_readings'],
        'average_rh_percent': (row['average_bp'] / 100.0) if row['average_bp'] is not None else None,
        'tariff_cents': row['tariff_cents'], 'amount_cents': row['amount_cents'],
        'decision': row['decision'], 'state': row['state'],
    }


def _postings(conn, reference):
    return [dict(row) for row in conn.execute(
        'SELECT stage, kind, amount_cents, balance_after_cents FROM billing_postings '
        'WHERE loan=? ORDER BY id', (reference,))]


def _summary(conn, reference):
    rows = conn.execute('SELECT * FROM billing_slots WHERE loan=? ORDER BY slot_index', (reference,)).fetchall()
    provisional = conn.execute(
        'SELECT balance_after_cents FROM billing_postings WHERE loan=? AND stage=?',
        (reference, 'provisional')).fetchone()
    final = conn.execute(
        'SELECT balance_after_cents FROM billing_postings WHERE loan=? AND stage=?',
        (reference, 'final')).fetchone()
    provisional_total = provisional['balance_after_cents'] if provisional else 0
    final_total = final['balance_after_cents'] if final else 0
    return {
        'loan': reference,
        'currency': 'CNY_cents',
        'state': 'final' if final is not None else 'provisional',
        'provisional_total_cents': provisional_total,
        'final_total_cents': final_total,
        'slots': [_slot_payload(row) for row in rows],
        'postings': _postings(conn, reference),
    }


def post_storage_bill(conn, body, role):
    reference = require_text(body, 'loan', limit=80)
    loan = _loan(conn, reference)
    existing = conn.execute(
        'SELECT 1 FROM billing_postings WHERE loan=? AND stage=?', (reference, 'provisional')).fetchone()
    if existing:
        return _summary(conn, reference)
    records, total = compute_provisional(conn, loan)
    _save_slots(conn, records)
    conn.execute(
        'INSERT INTO billing_postings (loan, stage, kind, amount_cents, balance_after_cents) '
        'VALUES (?,?,?,?,?)', (reference, 'provisional', 'charge', total, total))
    return _summary(conn, reference)


def settle_storage_bill(conn, body, role):
    reference = require_text(body, 'loan', limit=80)
    loan = _loan(conn, reference)
    already = conn.execute(
        'SELECT 1 FROM billing_postings WHERE loan=? AND stage=?', (reference, 'final')).fetchone()
    if already:
        return _summary(conn, reference)
    provisional_row = conn.execute(
        'SELECT balance_after_cents FROM billing_postings WHERE loan=? AND stage=?',
        (reference, 'provisional')).fetchone()
    if provisional_row is None:
        raise BusinessError('Post the provisional storage bill before settling', code='bill_not_posted')
    provisional_total = provisional_row['balance_after_cents']
    records, final_total = compute_final(conn, loan)
    _save_slots(conn, records)
    delta = final_total - provisional_total
    if delta < 0:
        kind, amount = 'refund', -delta
    elif delta > 0:
        kind, amount = 'top_up', delta
    else:
        kind, amount = 'refund', 0
    conn.execute(
        'INSERT INTO billing_postings (loan, stage, kind, amount_cents, balance_after_cents) '
        'VALUES (?,?,?,?,?)', (reference, 'final', kind, amount, final_total))
    summary = _summary(conn, reference)
    summary['net_adjustment_cents'] = delta
    summary['adjustment_kind'] = 'none' if delta == 0 else kind
    return summary


def inspect_storage_bill(conn, body, role):
    reference = require_text(body, 'loan', limit=80)
    if loans_module.current(conn, reference) is None:
        raise BusinessError('Loan does not exist', 404, code='not_found')
    if not conn.execute('SELECT 1 FROM billing_slots WHERE loan=? LIMIT 1', (reference,)).fetchone():
        raise BusinessError('No storage bill has been posted for this loan', 404, code='bill_not_found')
    return _summary(conn, reference)
