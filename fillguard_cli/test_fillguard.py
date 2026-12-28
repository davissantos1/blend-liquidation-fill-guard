"""Offline unit tests for fillguard_cli/fillguard.py."""
from __future__ import annotations

import json
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fillguard_cli import fillguard as fg


class FillGuardCliTests(unittest.TestCase):
    def _valid_envelope(self):
        return {
            "pool": "CPOOL",
            "borrower": "GBORROWER",
            "expected_auction_block": 1000,
            "max_ledger": 1005,
            "fill_percent": 50,
            "collateral_bounds": {"0": {"min": "1", "max": str(fg.OPEN_UPPER_BOUND)}},
            "liability_bounds": {},
        }

    def test_rejects_u32_overflow_for_block_ledger_and_reserve(self):
        cases = (
            ("expected_auction_block", 2**32),
            ("max_ledger", 2**32),
        )
        for field, value in cases:
            with self.subTest(field=field):
                envelope = self._valid_envelope()
                envelope[field] = value
                if field == "expected_auction_block":
                    envelope["max_ledger"] = value
                with self.assertRaises(ValueError):
                    fg.validate_envelope(envelope)

        envelope = self._valid_envelope()
        envelope["collateral_bounds"] = {str(2**32): {"min": "1", "max": "2"}}
        with self.assertRaises(ValueError):
            fg.validate_envelope(envelope)

    def test_rejects_i128_overflow_for_bounds(self):
        for field, value in (("min", str(-(2**127) - 1)), ("max", str(2**127))):
            with self.subTest(field=field):
                envelope = self._valid_envelope()
                envelope["collateral_bounds"]["0"][field] = value
                with self.assertRaises(ValueError):
                    fg.validate_envelope(envelope)

    def test_rejects_noncanonical_reserve_keys_and_i128_strings(self):
        for key in ("00", "+0", " 0 ", "0\n"):
            with self.subTest(key=key):
                envelope = self._valid_envelope()
                envelope["collateral_bounds"] = {key: {"min": "1", "max": "2"}}
                with self.assertRaises(ValueError):
                    fg.validate_envelope(envelope)

        for value in ("+1", "1_000", " 1 ", "1\n"):
            with self.subTest(value=value):
                envelope = self._valid_envelope()
                envelope["collateral_bounds"]["0"]["min"] = value
                with self.assertRaises(ValueError):
                    fg.validate_envelope(envelope)

    def test_rejects_duplicate_json_keys_in_send_file(self):
        duplicate_key_json = (
            '{"pool":"CPOOL","borrower":"GBORROWER",'
            '"expected_auction_block":1000,"max_ledger":1005,"fill_percent":50,'
            '"collateral_bounds":{"0":{"min":"1","max":"2","max":"3"}},'
            '"liability_bounds":{}}'
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "envelope.json"
            path.write_text(duplicate_key_json, encoding="utf-8")
            with (
                patch.object(fg.subprocess, "run") as mock_run,
                contextlib.redirect_stderr(io.StringIO()),
            ):
                rc = fg.main(
                    [
                        "send",
                        "--source",
                        "demo",
                        "--operator",
                        "GOP",
                        "--envelope-file",
                        str(path),
                    ]
                )
        self.assertEqual(rc, 2)
        mock_run.assert_not_called()

    def test_rejects_invalid_envelope_field_types_and_unknown_keys(self):
        cases = []
        envelope = self._valid_envelope()
        envelope["pool"] = None
        cases.append(envelope)
        envelope = self._valid_envelope()
        envelope["borrower"] = " "
        cases.append(envelope)
        envelope = self._valid_envelope()
        envelope["unexpected"] = "value"
        cases.append(envelope)
        envelope = self._valid_envelope()
        envelope["collateral_bounds"]["0"]["unexpected"] = "value"
        cases.append(envelope)
        for invalid in cases:
            with self.subTest(envelope=invalid):
                with self.assertRaises(ValueError):
                    fg.validate_envelope(invalid)

    def test_build_envelope_rejects_duplicate_collateral_reserve_indices(self):
        with self.assertRaises(ValueError):
            fg.build_envelope(
                pool="CPOOL", borrower="GBORROWER", auction_block=1000, max_ledger=1005,
                fill_percent=50, collateral_specs=["0:100", "0:200"], liability_specs=[],
                tolerance_bps=0,
            )

    def test_build_envelope_rejects_duplicate_liability_reserve_indices(self):
        with self.assertRaises(ValueError):
            fg.build_envelope(
                pool="CPOOL", borrower="GBORROWER", auction_block=1000, max_ledger=1005,
                fill_percent=50, collateral_specs=["0:100"], liability_specs=["1:100", "1:200"],
                tolerance_bps=0,
            )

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

    def test_send_default_uses_send_no_and_string_encoded_envelope(self):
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
                ])
        self.assertEqual(rc, 0)
        cmd = mock_run.call_args.args[0]
        self.assertIn("--send=no", cmd)
        payload = json.loads(cmd[cmd.index("--envelope") + 1])
        self.assertIsInstance(payload["collateral_bounds"]["0"]["min"], str)

    def test_send_broadcast_flag_omits_send_no(self):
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
                    "--broadcast",
                ])
        self.assertEqual(rc, 0)
        cmd = mock_run.call_args.args[0]
        self.assertNotIn("--send=no", cmd)
        # --broadcast is the only path that can omit --send=no.

    def test_collateral_ceiling_large_expected_stays_open_at_i128_max(self):
        # When expected >= OPEN_UPPER_BOUND (10^18) the upside-friendly ceiling must stay open
        # (i128 max), never collapse to a tight expected + margin cap that rejects better fills.
        large_expected = 2 * fg.OPEN_UPPER_BOUND  # 2 * 10^18
        env = fg.build_envelope(
            pool="CPOOL",
            borrower="GBORROWER",
            auction_block=1000,
            max_ledger=1005,
            fill_percent=50,
            collateral_specs=[f"0:{large_expected}"],
            liability_specs=[],
            tolerance_bps=200,  # 2% tolerance
        )
        self.assertEqual(int(env["collateral_bounds"]["0"]["max"]), fg.I128_MAX)
        # And min should be expected - margin (with floor of 1)
        min_val = int(env["collateral_bounds"]["0"]["min"])
        expected_minus_margin = large_expected - (large_expected * 200) // 10000
        self.assertEqual(min_val, expected_minus_margin)

    def test_collateral_open_ceiling_above_open_upper_bound_zero_tolerance(self):
        # tolerance 0 with a huge expected value must still accept a strictly better fill.
        large_expected = 2 * fg.OPEN_UPPER_BOUND
        bounds = fg.apply_bps_tolerance(large_expected, 0, kind="collateral")
        self.assertEqual(bounds["max"], str(fg.I128_MAX))
        self.assertEqual(bounds["min"], str(large_expected))

    def test_collateral_open_ceiling_below_open_upper_bound_has_full_headroom(self):
        # Just below OPEN_UPPER_BOUND there is no 200x Dutch-auction headroom left, so the
        # ceiling must open to i128 max rather than cap at OPEN_UPPER_BOUND or expected+margin.
        just_below = fg.OPEN_UPPER_BOUND - 1
        for tol in (0, 200):
            with self.subTest(tolerance_bps=tol):
                bounds = fg.apply_bps_tolerance(just_below, tol, kind="collateral")
                self.assertEqual(bounds["max"], str(fg.I128_MAX))
        # Standard small amounts keep the documented OPEN_UPPER_BOUND ceiling.
        small = fg.apply_bps_tolerance(5_000_000_000, 200, kind="collateral")
        self.assertEqual(small["max"], str(fg.OPEN_UPPER_BOUND))
        # At exactly OPEN_UPPER_BOUND / 200 the bound still leaves 200x headroom.
        boundary = fg.apply_bps_tolerance(fg.OPEN_UPPER_BOUND // 200, 200, kind="collateral")
        self.assertEqual(boundary["max"], str(fg.OPEN_UPPER_BOUND))

    def test_apply_bps_tolerance_rejects_expected_above_i128_max(self):
        # An expected delta that cannot be represented as i128 must fail closed, not be
        # silently clamped into a bound range that validates.
        with self.assertRaises(ValueError):
            fg.apply_bps_tolerance(fg.I128_MAX + 10, 200, kind="collateral")
        with self.assertRaises(ValueError):
            fg.apply_bps_tolerance(fg.I128_MAX + 10, 200, kind="liability")

    def test_symmetric_and_liability_bounds_clamp_near_i128_max(self):
        # expected + margin may exceed i128 max; every branch must clamp instead of
        # emitting an unrepresentable bound.
        near_max = fg.I128_MAX - 5
        collateral = fg.apply_bps_tolerance(near_max, 200, kind="collateral", symmetric=True)
        liability = fg.apply_bps_tolerance(near_max, 200, kind="liability", symmetric=True)
        self.assertEqual(collateral["max"], str(fg.I128_MAX))
        self.assertEqual(liability["max"], str(fg.I128_MAX))

    def test_build_stellar_invoke_cmd_rejects_unknown_send_value(self):
        # Only "yes"/"no" are meaningful; anything else must not silently mean broadcast.
        env = fg.build_envelope(
            pool="CPOOL",
            borrower="GBORROWER",
            auction_block=1000,
            max_ledger=1005,
            fill_percent=50,
            collateral_specs=["0:500"],
            liability_specs=[],
            tolerance_bps=0,
        )
        for bad in ("false", "", "simulate", "YES"):
            with self.subTest(send=bad):
                with self.assertRaises(ValueError):
                    fg.build_stellar_invoke_cmd(
                        contract_id="CTEST", source="demo", operator="GOP",
                        envelope=env, send=bad,
                    )

    def test_collateral_ceiling_clamps_to_i128_max(self):
        # expected + margin above I128_MAX must clamp to I128_MAX, never overflow the string range.
        near_max = fg.I128_MAX - 5
        env = fg.build_envelope(
            pool="CPOOL",
            borrower="GBORROWER",
            auction_block=1000,
            max_ledger=1005,
            fill_percent=50,
            collateral_specs=[f"0:{near_max}"],
            liability_specs=[],
            tolerance_bps=200,
        )
        self.assertEqual(env["collateral_bounds"]["0"]["max"], str(fg.I128_MAX))
        margin = (near_max * 200) // fg.BPS_DENOM
        self.assertEqual(env["collateral_bounds"]["0"]["min"], str(near_max - margin))

    def test_send_explicit_broadcast_is_the_only_path_without_send_no(self):
        for extra, expect_send_no in (
            ([], True),
            (["--broadcast"], False),
        ):
            with self.subTest(extra=extra), tempfile.TemporaryDirectory() as tmp:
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
                argv = ["send", "--source", "demo", "--operator", "GOP", "--envelope-file", str(p), *extra]
                with patch.object(fg.subprocess, "run", return_value=MagicMock(returncode=0)) as mock_run:
                    rc = fg.main(argv)
                self.assertEqual(rc, 0)
                cmd = mock_run.call_args.args[0]
                self.assertIn("guarded_fill", cmd)
                if expect_send_no:
                    self.assertIn("--send=no", cmd)
                else:
                    self.assertNotIn("--send=no", cmd)


if __name__ == "__main__":
    unittest.main()
