"""Business and revision contract for 馆方保守读数值班配置."""
from domain import rosters
from runtime.errors import BusinessError
from tests.support import BusinessCase


class RostersTests(BusinessCase):
    kind = 'rosters'

    def test_seeded_record_applies_domain_rules(self):
        row = rosters.inspect(self.conn, {"ref": self.payload["ref"]}, "viewer")
        self.assertEqual(row["status"], "current")
        self.assertEqual(row["revision"], 1)
        for field, expected in {'conservative_rh': 55, 'route': 'live_checked'}.items():
            self.assertEqual(row[field], expected, field)

    def test_dirty_input_domain_branch(self):
        value = rosters.apply(self.conn, {**self.payload, **{'alternate_rh': 90}, "ref": "dirty"}, "operator")
        for field, expected in {'conservative_rh': 51, 'route': 'manual'}.items():
            self.assertEqual(value[field], expected)

    def test_rejects_field_of_wrong_type(self):
        payload = {**self.payload, "ref": "wrong-type", 'reviewer': None}
        with self.assertRaises(BusinessError) as failure:
            rosters.apply(self.conn, payload, "operator")
        self.assertEqual(failure.exception.status, 400)
        self.assertIsNone(rosters.current(self.conn, "wrong-type"))

    def test_stale_editor_does_not_replace_current_revision(self):
        with self.assertRaises(BusinessError) as failure:
            rosters.apply(self.conn, self.payload, "operator")
        self.assertEqual(failure.exception.code, "stale_revision")
        self.assertEqual(rosters.current(self.conn, self.payload["ref"])["revision"], 1)

    def test_revision_chain_retains_source_and_paginates(self):
        ref = self.payload["ref"]
        row = rosters.apply(self.conn, {**self.payload, "expected_revision": 1, "source": "proof review"}, "operator")
        self.assertEqual((row["revision"], row["prior"], row["source"]), (2, 1, "proof review"))
        history = rosters.history(self.conn, {"ref": ref, "before_revision": 2, "limit": 1}, "operator")
        self.assertEqual([previous["revision"] for previous in history["revisions"]], [1])
        entries = rosters.available(self.conn, {"limit": 1}, "viewer")
        self.assertEqual(entries["after"], ref)
        self.assertFalse(rosters.available(self.conn, {"after": ref}, "viewer")["entries"])

    def test_withdrawal_closes_reference_and_erases_public_fields(self):
        ref = self.payload["ref"]
        result = rosters.withdraw(self.conn, {"ref": ref, "expected_revision": 1, "reason": "source withdrawn"}, "admin")
        self.assertEqual(result["revision"], 2)
        self.assertEqual(rosters.inspect(self.conn, {"ref": ref}, "viewer")["status"], "unavailable")
        self.assertEqual(rosters.available(self.conn, {}, "viewer")["entries"], [])
        with self.assertRaises(BusinessError) as failure:
            rosters.apply(self.conn, {**self.payload, "expected_revision": 2}, "operator")
        self.assertEqual(failure.exception.code, "withdrawn")

    def test_stale_parent_hides_derived_record(self):
        from domain import schemas
        reference = self.payload['schemas']
        schemas.withdraw(self.conn, {"ref": reference, "expected_revision": 1, "reason": "field correction"}, "admin")
        inspected = rosters.inspect(self.conn, {"ref": self.payload["ref"]}, "viewer")
        self.assertEqual(inspected, {"ref": self.payload["ref"], "revision": 1, "status": "unavailable"})
        self.assertEqual(rosters.available(self.conn, {}, "viewer")["entries"], [])

    def test_live_domain_outcome(self):
        from domain import humidity_features

        result = humidity_features.online(self.conn, {'roster': 'preservation-jade', 'read_version': 2, 'as_of': '2026-12-10T09:35:00+08:00'}, "viewer")
        for field, expected in {'status': 'projected', 'percent_rh': 51.0, 'quorum_observed': 2}.items():
            self.assertEqual(result[field], expected, field)

    def test_live_dirty_request(self):
        from domain import humidity_features

        result = humidity_features.online(self.conn, {'roster': 'preservation-jade', 'read_version': 1, 'as_of': '2026-12-10T09:35:00+08:00'}, "viewer")
        for field, expected in {'status': 'fallback', 'reason': 'contract_version_mismatch', 'percent_rh': 55}.items():
            self.assertEqual(result[field], expected, field)

    def test_source_change_for_live_command(self):
        from domain import humidity_features
        from domain.seed import MODULES, samples

        first_name = next(iter(MODULES))
        source = MODULES[first_name]
        reference = samples()[first_name]["ref"]
        source.withdraw(self.conn, {"ref": reference, "expected_revision": 1, "reason": "retracted"}, "admin")
        result = humidity_features.online(self.conn, {'roster': 'preservation-jade', 'read_version': 2, 'as_of': '2026-12-10T09:35:00+08:00'}, "viewer")
        self.assertNotEqual(result, {'status': 'projected', 'percent_rh': 51.0, 'quorum_observed': 2})
        self.assertNotEqual(result['status'], 'projected')

    def test_ambiguous_assignment_forces_manual_review_and_refuses_telemetry(self):
        from domain import cabinets, humidity_features, loans
        from domain.seed import samples
        source=samples()
        cabinets.apply(self.conn,{**source['cabinets'],'ref':'cabinet-other'},'operator')
        loans.apply(self.conn,{**source['loans'],'ref':'loan-other','cabinets':'cabinet-other'},'operator')
        query={'roster':'preservation-jade','read_version':2,'as_of':'2026-12-10T09:35:00+08:00'}
        self.assertEqual(humidity_features.online(self.conn,query,'viewer')['reason'],'ambiguous_or_inactive_assignment')
        request={'sample':'shared','roster':'preservation-jade','cabinet':'cabinet-jade','logger':'logger-09',
                 'unit':'bp','value':5100,'observed_at':'2026-12-10T09:10:00+08:00'}
        with self.assertRaises(BusinessError) as error:
            humidity_features.ingest(self.conn,request,'operator')
        self.assertEqual(error.exception.code,'loan_mismatch')

    def test_future_sample_cannot_rescue_quorum_and_duplicate_cannot_add_to_it(self):
        from domain import humidity_features
        request={'sample':'future-reading','roster':'preservation-jade','cabinet':'cabinet-jade','logger':'logger-09',
                 'unit':'bp','value':9000,'observed_at':'2026-12-10T09:45:00+08:00'}
        self.assertEqual(humidity_features.ingest(self.conn,request,'operator')['status'],'recorded')
        self.assertEqual(humidity_features.ingest(self.conn,request,'operator')['status'],'duplicate')
        query={'roster':'preservation-jade','read_version':2,'as_of':'2026-12-10T09:15:00+08:00'}
        result=humidity_features.online(self.conn,query,'viewer')
        self.assertEqual((result['reason'],result['quorum_observed']),('insufficient_current_telemetry',1))
        with self.assertRaises(BusinessError) as error:
            humidity_features.ingest(self.conn,{**request,'observed_at':'2026-12-10T09:45:00'},'operator')
        self.assertEqual(error.exception.code,'invalid_sample_time')
