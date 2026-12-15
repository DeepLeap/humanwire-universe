"""Regression checks for the archived Commons comparison (no model calls)."""

import hashlib
import tempfile
import unittest
from pathlib import Path

from check_pairs import audit, check_files, compare, passed


class RecountTests(unittest.TestCase):
    def test_archived_results(self):
        report = audit()
        self.assertEqual(sum(report["sha256"].values()), 81)
        qwen = report["models"]["qwen25_32b"]
        self.assertEqual(
            [qwen[k] for k in ("both_passed", "gained", "lost", "both_failed")],
            [40, 7, 7, 6],
        )
        self.assertEqual(
            report["total"],
            {
                "no_hint": 217,
                "hint": 243,
                "clean_guide": 275,
                "offline_replay": 279,
                "gained": 42,
                "lost": 16,
            },
        )

    def test_order_is_irrelevant_and_replay_uses_only_failures(self):
        def arm(keys, good):
            return {
                "per_task": [{"task_id": key, "passed": key in good} for key in keys]
            }

        row = compare(
            {
                "no_memory": arm("abcd", "ab"),
                "look_at_me_pointer": arm("cadb", "ac"),
                "clean_long_tutorial": arm("dbca", "cd"),
            },
            set("abcd"),
        )
        self.assertEqual(row["gained_ids"], ["c"])
        self.assertEqual(row["lost_ids"], ["b"])
        self.assertEqual(row["offline_replay"], 3)

    def test_missing_duplicate_and_non_boolean_results_fail(self):
        for ids, flag in [("a", True), ("aa", True), ("ab", "false")]:
            rows = [{"task_id": key, "passed": flag} for key in ids]
            with self.assertRaises(ValueError):
                passed(rows, {"a", "b"})

    def test_line_endings_reported_and_content_changes_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            file = root / "example.txt"
            file.write_bytes(b"record\r\n")
            entries = [
                {"path": file.name, "sha256": hashlib.sha256(b"record\n").hexdigest()}
            ]
            self.assertEqual(
                check_files(root, entries), {"exact": 0, "line_endings_only": 1}
            )
            self.assertEqual(file.read_bytes(), b"record\r\n")
            with self.assertRaises(ValueError):
                check_files(root, entries * 2)
            file.write_bytes(b"changed\n")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                check_files(root, entries)


if __name__ == "__main__":
    unittest.main()
