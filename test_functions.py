from __future__ import annotations
import os
import tempfile
import unittest
from datetime import datetime
from functions import (
    ValidationError,
    append_voucher_log,
    compute_voucher,
    compute_zones_travelled,
)

class TestTicketingCore(unittest.TestCase):
    def test_compute_zones_travelled_same_zone(self) -> None:
        # Same start/destination = 1 zone travelled
        self.assertEqual(compute_zones_travelled(1, 1), 1)

    def test_compute_zones_travelled_across_zones(self) -> None:
        # Cross-zone trips (direction should not matter)
        self.assertEqual(compute_zones_travelled(1, 3), 3)
        self.assertEqual(compute_zones_travelled(3, 1), 3)
        self.assertEqual(compute_zones_travelled(2, 3), 2)

    def test_compute_voucher_totals(self) -> None:
        # Voucher totals should match fare * zones * passenger count
        issued_at = datetime(2026, 1, 1, 12, 0, 0)
        voucher = compute_voucher(
            start_zone=1,
            dest_zone=3,
            counts={"adult": 1, "child": 2, "senior": 0, "student": 1},
            issued_at=issued_at,
            voucher_id="test123",
        )

        self.assertEqual(voucher.voucher_id, "test123")
        self.assertEqual(voucher.issued_at, issued_at)
        self.assertEqual(voucher.zones_travelled, 3)
        self.assertEqual(voucher.total_passengers, 4)

        totals = {line.category: line.total_cents for line in voucher.lines}
        self.assertEqual(totals["adult"], 2105 * 3 * 1)
        self.assertEqual(totals["child"], 1410 * 3 * 2)
        self.assertEqual(totals["senior"], 1025 * 3 * 0)
        self.assertEqual(totals["student"], 1750 * 3 * 1)

        expected_total = (2105 + 1410 * 2 + 1750) * 3
        self.assertEqual(voucher.total_cents, expected_total)

    def test_compute_voucher_rejects_zero_passengers(self) -> None:
        # Must have at least one passenger
        with self.assertRaises(ValidationError):
            compute_voucher(
                start_zone=1,
                dest_zone=1,
                counts={"adult": 0, "child": 0, "senior": 0, "student": 0},
            )

    def test_compute_voucher_rejects_negative_counts(self) -> None:
        # Negative passenger counts are not allowed
        with self.assertRaises(ValidationError):
            compute_voucher(
                start_zone=1,
                dest_zone=1,
                counts={"adult": -1, "child": 0, "senior": 0, "student": 0},
            )

    def test_append_voucher_log_writes_csv(self) -> None:
        # Log should create a CSV with header and one row
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "voucher_log.csv")
            voucher = compute_voucher(
                start_zone=1,
                dest_zone=2,
                counts={"adult": 1, "child": 0, "senior": 0, "student": 0},
                issued_at=datetime(2026, 1, 1, 12, 0, 0),
                voucher_id="abc",
            )
            append_voucher_log(path, voucher)
            self.assertTrue(os.path.exists(path))
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("voucher_id", content)
            self.assertIn("abc", content)


if __name__ == "__main__":
    unittest.main()
