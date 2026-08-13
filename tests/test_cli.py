import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from human_review_contract.cli import main


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "source.json"
        self.source.write_text('{"message":"synthetic only"}\n', encoding="utf-8")
        self.journal = self.root / "review.jsonl"

    def run_cli(self, args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main(args)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_full_cli_lifecycle_and_export_block_exit_code(self):
        base = ["--journal", str(self.journal)]
        code, out, err = self.run_cli(["add", *base, "--item", "demo", "--input", str(self.source), "--producer", "fixture", "--produced-at", "2026-01-02T03:04:05Z", "--correlation-id", "run-1"])
        self.assertEqual((0, ""), (code, err)); self.assertEqual("added", json.loads(out)["status"])
        code, _, err = self.run_cli(["export", *base, "--output", str(self.root / "export.jsonl")])
        self.assertEqual(3, code); self.assertEqual("export_blocked", json.loads(err)["error"])
        code, _, err = self.run_cli(["decide", *base, "--item", "demo", "--decision", "accept", "--reviewer", "person", "--reason", "Reviewed", "--decided-at", "2026-01-02T04:00:00Z"])
        self.assertEqual((0, ""), (code, err))
        code, out, err = self.run_cli(["status", *base])
        self.assertEqual((0, ""), (code, err)); self.assertTrue(json.loads(out)["export_ready"])
        code, out, err = self.run_cli(["export", *base, "--output", str(self.root / "export.jsonl")])
        self.assertEqual((0, ""), (code, err)); self.assertEqual(1, json.loads(out)["exported"])

    def test_bad_edit_is_exit_two(self):
        self.run_cli(["add", "--journal", str(self.journal), "--item", "demo", "--input", str(self.source), "--producer", "fixture", "--produced-at", "2026-01-02T03:04:05Z", "--correlation-id", "run-1"])
        code, _, err = self.run_cli(["decide", "--journal", str(self.journal), "--item", "demo", "--decision", "edit", "--reviewer", "person", "--reason", "Needs edit"])
        self.assertEqual(2, code); self.assertEqual("invalid_event", json.loads(err)["error"])


if __name__ == "__main__":
    unittest.main()
