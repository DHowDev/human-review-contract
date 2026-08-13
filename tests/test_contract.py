import json
import tempfile
import unittest
from pathlib import Path

from human_review_contract import (
    AuditMetadata, Decision, ExportBlocked, InvalidEvent, ReviewJournal,
)


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "review.jsonl"
        self.journal = ReviewJournal(self.path)
        self.audit = AuditMetadata("synthetic-generator", "2026-01-02T03:04:05Z", "demo-run-001")

    def add(self, item="item-1", output=None):
        value = {"label": "synthetic", "score": 0.75} if output is None else output
        return self.journal.add_original(item, value, self.audit)

    def test_accept_preserves_original_and_exports_it(self):
        digest = self.add()
        self.journal.decide("item-1", Decision.ACCEPT, reviewer="reviewer-a", reason="Checked fixture", decided_at="2026-01-02T04:00:00Z", decision_id="decision-1")
        output = self.root / "export.jsonl"
        summary = self.journal.export(output)
        record = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual({"exported": 1, "accepted": 1, "edited": 0, "rejected": 0}, summary)
        self.assertEqual("synthetic", record["output"]["label"])
        self.assertEqual(digest, record["review"]["original_sha256"])

    def test_edit_preserves_original_and_exposes_effective_copy(self):
        self.add(output={"value": 1})
        self.journal.decide("item-1", "edit", reviewer="reviewer-a", reason="Corrected synthetic value", edited_output={"value": 2}, decided_at="2026-01-02T04:00:00+00:00")
        state = self.journal.load()["item-1"]
        effective = state.effective_output
        effective["value"] = 999
        again = self.journal.load()["item-1"]
        self.assertEqual({"value": 1}, again.original_output)
        self.assertEqual({"value": 2}, again.effective_output)

    def test_reject_resolves_but_is_not_exported(self):
        self.add()
        self.journal.decide("item-1", "reject", reviewer="reviewer-a", reason="Not suitable", decided_at="2026-01-02T04:00:00Z")
        summary = self.journal.export(self.root / "export.jsonl")
        self.assertEqual(0, summary["exported"])
        self.assertEqual(1, summary["rejected"])

    def test_defer_is_unresolved_and_can_be_resumed(self):
        self.add()
        self.journal.decide("item-1", "defer", reviewer="reviewer-a", reason="Needs another look", decided_at="2026-01-02T04:00:00Z")
        resumed = ReviewJournal(self.path)
        self.assertEqual(["item-1"], resumed.unresolved_ids())
        resumed.decide("item-1", "accept", reviewer="reviewer-b", reason="Second review complete", decided_at="2026-01-03T04:00:00Z")
        self.assertEqual([], resumed.unresolved_ids())
        self.assertEqual(3, len(self.path.read_text(encoding="utf-8").splitlines()))

    def test_undecided_and_deferred_items_block_export_without_writing(self):
        self.add("undecided")
        self.add("deferred")
        self.journal.decide("deferred", "defer", reviewer="reviewer-a", reason="Wait", decided_at="2026-01-02T04:00:00Z")
        target = self.root / "must-not-exist.jsonl"
        with self.assertRaises(ExportBlocked) as raised:
            self.journal.export(target)
        self.assertEqual(("deferred", "undecided"), raised.exception.unresolved)
        self.assertFalse(target.exists())

    def test_duplicate_original_and_orphan_decision_fail(self):
        self.add()
        with self.assertRaises(InvalidEvent):
            self.add()
        with self.assertRaises(InvalidEvent):
            self.journal.decide("missing", "accept", reviewer="r", reason="reason")

    def test_edit_contract_is_explicit(self):
        self.add()
        with self.assertRaises(InvalidEvent):
            self.journal.decide("item-1", "edit", reviewer="r", reason="reason")
        with self.assertRaises(InvalidEvent):
            self.journal.decide("item-1", "accept", reviewer="r", reason="reason", edited_output={})

    def test_tampered_original_is_detected(self):
        self.add()
        event = json.loads(self.path.read_text(encoding="utf-8"))
        event["original_output"]["score"] = 0.99
        self.path.write_text(json.dumps(event) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(InvalidEvent, "original_sha256"):
            self.journal.load()

    def test_decision_is_bound_to_original_digest(self):
        self.add()
        self.journal.decide("item-1", "accept", reviewer="r", reason="reason", decided_at="2026-01-02T04:00:00Z")
        lines = self.path.read_text(encoding="utf-8").splitlines()
        decision = json.loads(lines[1])
        decision["original_sha256"] = "0" * 64
        self.path.write_text(lines[0] + "\n" + json.dumps(decision) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(InvalidEvent, "not bound"):
            self.journal.load()

    def test_unknown_fields_and_duplicate_decision_ids_fail_closed(self):
        self.add()
        self.journal.decide("item-1", "defer", reviewer="r", reason="reason", decision_id="same", decided_at="2026-01-02T04:00:00Z")
        with self.assertRaisesRegex(InvalidEvent, "duplicate decision_id"):
            self.journal.decide("item-1", "accept", reviewer="r", reason="reason", decision_id="same", decided_at="2026-01-02T05:00:00Z")
        lines = self.path.read_text(encoding="utf-8").splitlines()
        original = json.loads(lines[0]); original["surprise"] = True
        self.path.write_text(json.dumps(original) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(InvalidEvent, "extra"):
            self.journal.load()

    def test_non_json_and_naive_timestamps_are_rejected(self):
        with self.assertRaises(InvalidEvent):
            self.journal.add_original("item-1", {"bad": float("nan")}, self.audit)
        with self.assertRaises(InvalidEvent):
            self.journal.add_original("item-1", {}, AuditMetadata("p", "2026-01-01T00:00:00", "c"))

    def test_invalid_item_id_is_rejected(self):
        with self.assertRaises(InvalidEvent):
            self.journal.add_original("../escape", {}, self.audit)

    def test_representative_flow_does_not_open_network_socket(self):
        import socket
        from unittest.mock import patch

        with patch.object(socket, "socket", side_effect=AssertionError("network opened")):
            self.add()
            self.journal.decide(
                "item-1", "accept", reviewer="r", reason="offline check",
                decided_at="2026-01-02T04:00:00Z",
            )
            self.journal.export(self.root / "offline-export.jsonl")


if __name__ == "__main__":
    unittest.main()
