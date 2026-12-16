"""Offline unit tests for fillguard_cli/fillguard.py."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fillguard_cli import fillguard as fg


class FillGuardCliTests(unittest.TestCase):
    def test_build_envelope_uses_upside_friendly_defaults_and_string_i128(self):
        env = fg.build_envelope(
            pool="CPOOL",
            borrower="GBORROWER",
            auction_block=1000,
            max_ledger=1005,
            fill_percent=50,
            collateral_specs=["0:5000000000"],
            liability_specs=["1:2500000000"],
            tolerance_bps=200,
        )
        # Values must be JSON strings (required by Stellar CLI for i128)
        self.assertEqual(env["collateral_bounds"]["0"]["min"], "4900000000")
        self.assertEqual(env["collateral_bounds"]["0"]["max"], str(fg.OPEN_UPPER_BOUND))
        self.assertEqual(env["liability_bounds"]["1"]["min"], "0")
        self.assertEqual(env["liability_bounds"]["1"]["max"], "2550000000")

    def test_symmetric_mode_caps_both_sides_as_strings(self):
        env = fg.build_envelope(
            pool="CPOOL",
            borrower="GBORROWER",
            auction_block=1000,
            max_ledger=1005,
            fill_percent=50,
            collateral_specs=["0:5000000000"],
            liability_specs=["1:2500000000"],
            tolerance_bps=200,
            symmetric=True,
        )
        self.assertEqual(env["collateral_bounds"]["0"], {"min": "4900000000", "max": "5100000000"})
        self.assertEqual(env["liability_bounds"]["1"], {"min": "2450000000", "max": "2550000000"})

    def test_rejects_numeric_i128_bounds_and_invalid_percent(self):
        bad_env = {
            "pool": "CPOOL",
            "borrower": "GBORROWER",
            "expected_auction_block": 1000,
            "max_ledger": 1005,
            "fill_percent": 50,
            "collateral_bounds": {"0": {"min": 100, "max": 200}},  # int instead of str
            "liability_bounds": {},
        }
        with self.assertRaises(ValueError):
            fg.validate_envelope(bad_env)

        with self.assertRaises(ValueError):
            fg.build_envelope(
                pool="CPOOL",
                borrower="GBORROWER",
                auction_block=1000,
                max_ledger=1005,
                fill_percent=0,
                collateral_specs=["0:100"],
                liability_specs=[],
                tolerance_bps=0,
            )

    def test_send_dry_run_passes_send_no_and_string_encoded_envelope(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "env.json"
            env = fg.build_envelope(
                pool="CPOOL",
                borrower="GBORROWER",
                auction_block=1000,
                max_ledger=1005,
                fill_percent=50,
                collateral_specs=["0:500"],
                liability_specs=["1:250"],
                tolerance_bps=0,
            )
            p.write_text(json.dumps(env), encoding="utf-8")
            with patch.object(fg.subprocess, "run", return_value=MagicMock(returncode=0)) as mock_run:
                rc = fg.main([
                    "send",
                    "--source", "demo",
                    "--operator", "GOP",
                    "--envelope-file", str(p),
                    "--dry-run",
                ])
        self.assertEqual(rc, 0)
        cmd = mock_run.call_args.args[0]
        self.assertIn("--send=no", cmd)
        payload = json.loads(cmd[cmd.index("--envelope") + 1])
        self.assertIsInstance(payload["collateral_bounds"]["0"]["min"], str)


if __name__ == "__main__":
    unittest.main()
