import datetime
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout

import control_evidence_map as cem

TODAY = datetime.date(2026, 12, 21)


def control(cid, title="control"):
    return {"id": cid, "title": title}


def evidence(eid, covers, collected="2026-11-01", validity_days=None):
    item = {"id": eid, "covers": covers, "collected": collected}
    if validity_days is not None:
        item["validity_days"] = validity_days
    return item


def checks(findings):
    return [f["check"] for f in findings]


class Coverage(unittest.TestCase):
    def test_fully_covered_has_no_findings(self):
        findings, covered = cem.check([control("A")], [evidence("E1", ["A"])], TODAY)
        self.assertEqual(findings, [])
        self.assertEqual(covered["A"], ["E1"])

    def test_control_without_evidence(self):
        findings, _ = cem.check([control("A"), control("B")], [evidence("E1", ["A"])], TODAY)
        self.assertEqual(checks(findings), ["control-without-evidence"])
        self.assertEqual(findings[0]["control"], "B")
        self.assertEqual(findings[0]["severity"], "high")

    def test_unknown_control_reference(self):
        findings, _ = cem.check([control("A")], [evidence("E1", ["A", "TYPO-1"])], TODAY)
        self.assertEqual(checks(findings), ["unknown-control-reference"])
        self.assertEqual(findings[0]["severity"], "medium")

    def test_evidence_covers_nothing(self):
        findings, _ = cem.check([control("A")], [evidence("E1", []), evidence("E2", ["A"])], TODAY)
        self.assertEqual(checks(findings), ["evidence-covers-nothing"])

    def test_string_covers_accepted(self):
        findings, covered = cem.check([control("A")], [{"id": "E1", "covers": "A", "collected": "2026-11-01"}], TODAY)
        self.assertEqual(findings, [])
        self.assertEqual(covered["A"], ["E1"])

    def test_duplicate_control_id(self):
        findings, _ = cem.check([control("A"), control("A")], [evidence("E1", ["A"])], TODAY)
        self.assertEqual(checks(findings), ["duplicate-control-id"])

    def test_control_without_id(self):
        findings, _ = cem.check([{"title": "no id"}], [], TODAY)
        self.assertIn("control-without-id", checks(findings))


class Freshness(unittest.TestCase):
    def test_stale_evidence(self):
        findings, _ = cem.check([control("A")], [evidence("E1", ["A"], "2025-01-01")], TODAY)
        self.assertEqual(checks(findings), ["stale-evidence"])
        self.assertEqual(findings[0]["severity"], "high")

    def test_fresh_evidence_inside_default_window(self):
        findings, _ = cem.check([control("A")], [evidence("E1", ["A"], "2026-06-01")], TODAY)
        self.assertEqual(findings, [])

    def test_custom_validity_window(self):
        findings, _ = cem.check([control("A")], [evidence("E1", ["A"], "2026-11-01", validity_days=10)], TODAY)
        self.assertEqual(checks(findings), ["stale-evidence"])

    def test_default_window_override_from_cli(self):
        findings, _ = cem.check([control("A")], [evidence("E1", ["A"], "2026-11-01")], TODAY, default_validity_days=7)
        self.assertEqual(checks(findings), ["stale-evidence"])

    def test_missing_date(self):
        findings, _ = cem.check([control("A")], [{"id": "E1", "covers": ["A"]}], TODAY)
        self.assertEqual(checks(findings), ["evidence-without-date"])

    def test_unreadable_date(self):
        findings, _ = cem.check([control("A")], [evidence("E1", ["A"], "last week")], TODAY)
        self.assertEqual(checks(findings), ["evidence-without-date"])

    def test_future_date(self):
        findings, _ = cem.check([control("A")], [evidence("E1", ["A"], "2027-01-01")], TODAY)
        self.assertEqual(checks(findings), ["evidence-dated-in-future"])

    def test_zero_validity_falls_back_to_default(self):
        findings, _ = cem.check([control("A")], [evidence("E1", ["A"], "2026-11-01", validity_days=0)], TODAY)
        self.assertEqual(findings, [])


class Ordering(unittest.TestCase):
    def test_high_before_medium_before_low(self):
        controls = [control("A")]
        items = [
            evidence("E1", ["A", "MISSING"]),
            evidence("E2", [], "2026-11-01"),
            {"id": "E3", "covers": ["A"]},
        ]
        findings, _ = cem.check(controls, items, TODAY)
        severities = [f["severity"] for f in findings]
        self.assertEqual(severities, ["medium", "medium", "low"])

    def test_summary_counts(self):
        findings, _ = cem.check([control("A"), control("B")], [evidence("E1", ["A"])], TODAY)
        self.assertEqual(cem.summarize(findings)["high"], 1)


class Loading(unittest.TestCase):
    def write(self, payload):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        handle.write(json.dumps(payload))
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    def test_loads_lists(self):
        path = self.write({"controls": [], "evidence": []})
        self.assertEqual(cem.load_input(path), ([], []))

    def test_missing_evidence_key(self):
        path = self.write({"controls": []})
        with self.assertRaises(ValueError):
            cem.load_input(path)

    def test_non_object(self):
        path = self.write([1])
        with self.assertRaises(ValueError):
            cem.load_input(path)


class CommandLine(unittest.TestCase):
    def setUp(self):
        payload = {
            "controls": [control("A"), control("B")],
            "evidence": [evidence("E1", ["A"])],
        }
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        handle.write(json.dumps(payload))
        handle.close()
        self.path = handle.name
        self.addCleanup(os.unlink, self.path)

    def test_exit_one_on_missing_evidence(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cem.main([self.path, "--as-of", "2026-12-21"]), 1)

    def test_fail_on_never(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cem.main([self.path, "--as-of", "2026-12-21", "--fail-on", "never"]), 0)

    def test_json_output(self):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            cem.main([self.path, "--as-of", "2026-12-21", "--json", "--fail-on", "never"])
        payload = json.loads(buffer.getvalue())
        self.assertEqual(payload["controls"], 2)
        self.assertEqual(payload["controls_with_evidence"], 1)
        self.assertEqual(payload["as_of"], "2026-12-21")

    def test_bad_as_of_exits_two(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cem.main([self.path, "--as-of", "21/12/2026"]), 2)

    def test_missing_file_exits_two(self):
        self.assertEqual(cem.main(["/nonexistent/controls.json"]), 2)


if __name__ == "__main__":
    unittest.main()
