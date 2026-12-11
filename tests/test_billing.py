"""借展柜保管费结费：整分均值、断测暂收、补齐结清、幂等与查询性能。"""
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from domain import billing
from runtime.errors import BusinessError
from runtime.storage import transaction
from tests import billing_scenario as scenario
from tests.billing_scenario import (
    OUTAGE_DAY, OUTAGE_NIGHT, TOTAL_SLOTS, fiftytwo_fiftysix_pattern,
)


class BillingCase(unittest.TestCase):
    def setUp(self):
        self.directory = self.enterContext(TemporaryDirectory())
        self.path = Path(self.directory) / 'billing.sqlite3'
        with transaction(self.path) as conn:
            scenario.build_loan(conn)

    def open(self):
        return transaction(self.path)

    def seed_standard(self, **kwargs):
        with self.open() as conn:
            scenario.add_samples(conn, 'loan-bill', fiftytwo_fiftysix_pattern(), **kwargs)

    def slot(self, summary, index):
        return next(slot for slot in summary['slots'] if slot['slot_index'] == index)


class ProvisionalBillTests(BillingCase):
    def setUp(self):
        super().setUp()
        self.seed_standard()

    def test_whole_minute_average_is_54_and_extra_half_minutes_are_ignored(self):
        with self.open() as conn:
            summary = billing.post_storage_bill(conn, {'loan': 'loan-bill'}, 'operator')
        normal = self.slot(summary, 0)
        self.assertEqual(normal['whole_minutes'], 10)
        self.assertEqual(normal['extra_readings'], 5)
        self.assertEqual(normal['average_rh_percent'], 54.0)
        self.assertEqual(normal['decision'], 'charged')
        # 半分钟多报共 32 格 × 5 = 160 笔，全部留在台账的 extra_readings 里。
        self.assertEqual(sum(s['extra_readings'] for s in summary['slots']), 160)

    def test_average_above_54_waives_the_slot(self):
        with self.open() as conn:
            scenario.build_loan(conn, ref='loan-humid', cabinet='cabinet-humid',
                                logger='logger-humid', contract='contract-humid',
                                roster='roster-humid')
            pattern = []
            for index in range(TOTAL_SLOTS):
                pattern.append([] if index in (OUTAGE_DAY, OUTAGE_NIGHT) else [5500] * 10)
            scenario.add_samples(conn, 'loan-humid', pattern, id_prefix='humid')
            summary = billing.post_storage_bill(conn, {'loan': 'loan-humid'}, 'operator')
        slot0 = next(slot for slot in summary['slots'] if slot['slot_index'] == 0)
        self.assertEqual(slot0['average_rh_percent'], 55.0)
        self.assertEqual(slot0['decision'], 'waived')
        self.assertEqual(slot0['amount_cents'], 0)

    def test_outage_pair_provisionally_holds_day_fee_and_waives_night_fee(self):
        with self.open() as conn:
            summary = billing.post_storage_bill(conn, {'loan': 'loan-bill'}, 'operator')
        day_slot = self.slot(summary, OUTAGE_DAY)
        night_slot = self.slot(summary, OUTAGE_NIGHT)
        self.assertEqual(day_slot['phase'], 'day')
        self.assertEqual((day_slot['decision'], day_slot['amount_cents']),
                         ('provisional_charge', 200))
        self.assertEqual(night_slot['phase'], 'night')
        self.assertEqual((night_slot['decision'], night_slot['amount_cents']),
                         ('provisional_waive', 0))
        # 白天 32 格 × 200（含暂收的断测白天格）+ 正常夜格 33 照收 600；断测夜格暂免。
        self.assertEqual(summary['provisional_total_cents'], 32 * 200 + 600)
        self.assertEqual(summary['state'], 'provisional')
        posting = summary['postings'][0]
        self.assertEqual((posting['stage'], posting['kind'], posting['amount_cents']),
                         ('provisional', 'charge', 32 * 200 + 600))

    def test_every_slot_carries_its_own_amount(self):
        with self.open() as conn:
            summary = billing.post_storage_bill(conn, {'loan': 'loan-bill'}, 'operator')
        self.assertEqual(len(summary['slots']), TOTAL_SLOTS)
        self.assertEqual([s['tariff_cents'] for s in summary['slots'] if s['phase'] == 'day'],
                         [200] * 32)
        self.assertEqual([s['tariff_cents'] for s in summary['slots'] if s['phase'] == 'night'],
                         [600] * 2)

    def test_reposting_is_idempotent_and_does_not_duplicate_charge(self):
        with self.open() as conn:
            first = billing.post_storage_bill(conn, {'loan': 'loan-bill'}, 'operator')
            second = billing.post_storage_bill(conn, {'loan': 'loan-bill'}, 'operator')
            postings = conn.execute(
                'SELECT COUNT(*) AS n FROM billing_postings WHERE loan=?', ('loan-bill',)).fetchone()
        self.assertEqual(second['provisional_total_cents'], first['provisional_total_cents'])
        self.assertEqual(postings['n'], 1)

    def test_partial_slot_is_rejected(self):
        # 删掉一格的一个整分读数，制造 9/10 的不完整格。
        with self.open() as conn:
            stamp = scenario.START.timestamp() + 9 * 60
            conn.execute('DELETE FROM humidity_samples WHERE loan=? AND observed_at=?',
                         ('loan-bill', stamp))
            with self.assertRaises(BusinessError) as failure:
                billing.post_storage_bill(conn, {'loan': 'loan-bill'}, 'operator')
        self.assertEqual(failure.exception.code, 'incomplete_slot_readings')

    def test_outage_pair_must_straddle_closing(self):
        # 让夜里首格也有读数，只留白天末格断测，断测集合不再是相邻对。
        with self.open() as conn:
            scenario.backfill_outage(conn, 'loan-bill', [], [5200] * 10)
            with self.assertRaises(BusinessError) as failure:
                billing.post_storage_bill(conn, {'loan': 'loan-bill'}, 'operator')
        self.assertEqual(failure.exception.code, 'unexpected_outage_set')


class SettlementTests(BillingCase):
    def setUp(self):
        super().setUp()
        self.seed_standard()
        with self.open() as conn:
            billing.post_storage_bill(conn, {'loan': 'loan-bill'}, 'operator')

    def test_settle_before_backfill_is_refused(self):
        with self.open() as conn:
            with self.assertRaises(BusinessError) as failure:
                billing.settle_storage_bill(conn, {'loan': 'loan-bill'}, 'operator')
        self.assertEqual(failure.exception.code, 'outage_still_open')

    def test_backfill_then_refund_when_both_outages_are_too_humid(self):
        with self.open() as conn:
            scenario.backfill_outage(conn, 'loan-bill', [5600] * 10, [5600] * 10)
            summary = billing.settle_storage_bill(conn, {'loan': 'loan-bill'}, 'operator')
        day_slot, night_slot = self.slot(summary, OUTAGE_DAY), self.slot(summary, OUTAGE_NIGHT)
        self.assertEqual((day_slot['state'], day_slot['decision'], day_slot['amount_cents']),
                         ('final', 'waived', 0))
        self.assertEqual((night_slot['state'], night_slot['decision'], night_slot['amount_cents']),
                         ('final', 'waived', 0))
        # 暂收 7000，两格断测实测都超湿免收：退还白天暂收 200，夜格本就未收。
        self.assertEqual(summary['final_total_cents'], 31 * 200 + 600)
        self.assertEqual(summary['net_adjustment_cents'], -200)
        self.assertEqual(summary['adjustment_kind'], 'refund')
        self.assertEqual(summary['postings'][-1]['kind'], 'refund')
        self.assertEqual(summary['postings'][-1]['amount_cents'], 200)

    def test_backfill_then_top_up_when_night_slot_is_charged(self):
        with self.open() as conn:
            scenario.backfill_outage(conn, 'loan-bill', [5200] * 10, [5200] * 10)
            summary = billing.settle_storage_bill(conn, {'loan': 'loan-bill'}, 'operator')
        day_slot, night_slot = self.slot(summary, OUTAGE_DAY), self.slot(summary, OUTAGE_NIGHT)
        self.assertEqual(day_slot['amount_cents'], 200)
        self.assertEqual(night_slot['amount_cents'], 600)
        # 白天断测格仍收 200（与暂收一致），夜里断测格补收 600。
        self.assertEqual(summary['final_total_cents'], 32 * 200 + 2 * 600)
        self.assertEqual(summary['net_adjustment_cents'], 600)
        self.assertEqual(summary['adjustment_kind'], 'top_up')
        self.assertEqual(summary['state'], 'final')

    def test_zero_delta_when_backfill_matches_provisional_hold(self):
        with self.open() as conn:
            scenario.backfill_outage(conn, 'loan-bill', [5200] * 10, [5600] * 10)
            summary = billing.settle_storage_bill(conn, {'loan': 'loan-bill'}, 'operator')
        self.assertEqual(summary['net_adjustment_cents'], 0)
        self.assertEqual(summary['adjustment_kind'], 'none')
        self.assertEqual(summary['final_total_cents'], summary['provisional_total_cents'])

    def test_concurrent_settlements_apply_one_adjustment(self):
        with self.open() as conn:
            scenario.backfill_outage(conn, 'loan-bill', [5200] * 10, [5200] * 10)
        outcomes, errors = [], []

        def worker():
            try:
                with self.open() as conn:
                    outcomes.append(billing.settle_storage_bill(conn, {'loan': 'loan-bill'}, 'operator'))
            except BusinessError as error:
                errors.append(error.code)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        with self.open() as conn:
            postings = conn.execute(
                'SELECT stage, COUNT(*) AS n FROM billing_postings WHERE loan=? GROUP BY stage',
                ('loan-bill',)).fetchall()
        counts = {row['stage']: row['n'] for row in postings}
        self.assertEqual(counts, {'provisional': 1, 'final': 1})
        self.assertEqual(len(outcomes) + len(errors), 2)
        # 两个线程看到的最终金额一致，补收只发生一次。
        self.assertTrue(all(o['final_total_cents'] == 32 * 200 + 2 * 600 for o in outcomes))

    def test_repeated_settlement_returns_same_ledger(self):
        with self.open() as conn:
            scenario.backfill_outage(conn, 'loan-bill', [5200] * 10, [5200] * 10)
            first = billing.settle_storage_bill(conn, {'loan': 'loan-bill'}, 'operator')
            second = billing.settle_storage_bill(conn, {'loan': 'loan-bill'}, 'operator')
            postings = conn.execute('SELECT * FROM billing_postings WHERE loan=?', ('loan-bill',)).fetchall()
        self.assertEqual(second['final_total_cents'], first['final_total_cents'])
        self.assertEqual(len(postings), 2)


class QueryPerformanceTests(BillingCase):
    def test_64_consecutive_full_bill_queries_at_least_61_under_8ms(self):
        self.seed_standard()
        with self.open() as conn:
            billing.post_storage_bill(conn, {'loan': 'loan-bill'}, 'operator')
            billing.inspect_storage_bill(conn, {'loan': 'loan-bill'}, 'viewer')  # 预热
            latencies = []
            for _ in range(64):
                start = perf_counter()
                summary = billing.inspect_storage_bill(conn, {'loan': 'loan-bill'}, 'viewer')
                latencies.append((perf_counter() - start) * 1000.0)
        self.assertEqual(len(summary['slots']), TOTAL_SLOTS)
        within = sum(1 for value in latencies if value < 8.0)
        self.assertGreaterEqual(within, 61, f'only {within}/64 queries under 8ms: {[round(x,2) for x in latencies]}')

    def test_query_uses_indexed_single_table_lookup(self):
        self.seed_standard()
        with self.open() as conn:
            billing.post_storage_bill(conn, {'loan': 'loan-bill'}, 'operator')
            plan = conn.execute(
                'EXPLAIN QUERY PLAN SELECT * FROM billing_slots WHERE loan=? ORDER BY slot_index',
                ('loan-bill',)).fetchall()
        self.assertTrue(any('billing_slots_loan' in row['detail'] for row in plan))


class DispatchWiringTests(BillingCase):
    def test_idempotency_key_replays_settlement_without_double_adjustment(self):
        from runtime import dispatch
        self.seed_standard()
        dispatch.invoke('post-storage-bill', {'loan': 'loan-bill'}, 'operator', self.path, 'key-post')
        with self.open() as conn:
            scenario.backfill_outage(conn, 'loan-bill', [5200] * 10, [5200] * 10)
        first = dispatch.invoke('settle-storage-bill', {'loan': 'loan-bill'}, 'operator', self.path, 'key-settle')
        second = dispatch.invoke('settle-storage-bill', {'loan': 'loan-bill'}, 'operator', self.path, 'key-settle')
        # 断线重试：同一幂等键回放同一结果。
        self.assertEqual(second['final_total_cents'], first['final_total_cents'])
        with self.open() as conn:
            self.assertEqual(conn.execute(
                'SELECT COUNT(*) AS n FROM billing_postings WHERE loan=? AND stage=?',
                ('loan-bill', 'final')).fetchone()['n'], 1)
        inspected = dispatch.invoke('inspect-storage-bill', {'loan': 'loan-bill'}, 'viewer', self.path)
        self.assertEqual(inspected['final_total_cents'], 32 * 200 + 2 * 600)
        self.assertEqual(inspected['provisional_total_cents'], 32 * 200 + 600)

    def test_viewer_cannot_post_or_settle(self):
        from runtime import dispatch
        self.seed_standard()
        for command in ('post-storage-bill', 'settle-storage-bill'):
            with self.assertRaises(BusinessError) as failure:
                dispatch.invoke(command, {'loan': 'loan-bill'}, 'viewer', self.path)
            self.assertEqual(failure.exception.status, 403)


if __name__ == '__main__':
    unittest.main()
