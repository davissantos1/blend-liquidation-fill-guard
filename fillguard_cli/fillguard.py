#!/usr/bin/env python3
"""fillguard CLI — build, validate, simulate and send Blend Liquidation Fill Guard envelopes.

Zero external dependencies (Python standard library only).
All collateral and liability bounds are in Blend position shares (7 decimals) and encoded as
JSON strings as required by Stellar CLI for Soroban i128 arguments.
Default slippage tolerance is one-sided (upside-friendly): collateral has a floor and an open
ceiling (10^18 shares), while liability has a floor of 0 and a ceiling, so fills that improve
as block_dif advances are NOT falsely reverted.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

DEFAULT_CONTRACT_ID = "CA4V2WKTDEFE2DDBN67VTEO2DBLLCXMPPZPY4KR7QRGNOC4JIEHFXUFD"
BPS_DENOM = 10_000
OPEN_UPPER_BOUND = 10**18  # 100 billion 7-decimal shares; fits safely in i128


def parse_reserve_amount(spec: str) -> tuple[int, int]:
    """Parse '<reserve_index>:<expected_shares_delta>' into (int, int)."""
    if ":" not in spec:
        raise ValueError(f"Expected '<reserve_idx>:<shares_amount>', got {spec!r}")
    idx_s, amt_s = spec.split(":", 1)
    idx = int(idx_s.strip())
    amt = int(amt_s.strip())
    if idx < 0:
        raise ValueError(f"Reserve index must be >= 0, got {idx}")
    if amt < 0:
        raise ValueError(f"Expected share delta must be >= 0, got {amt}")
    return idx, amt


def apply_bps_tolerance(
    expected: int,
    tolerance_bps: int,
    *,
    kind: str,
    symmetric: bool = False,
) -> dict[str, str]:
    """Compute inclusive [min, max] Blend position share bounds as Stellar-CLI i128 strings.

    Default (`symmetric=False`) is upside-friendly:
    - collateral: min = expected * (1 - tol), max = OPEN_UPPER_BOUND (accepts better fills)
    - liability:  min = 0, max = expected * (1 + tol) (accepts lower debt assumed)
    """
    if expected < 0:
        raise ValueError("expected share delta must be >= 0")
    if tolerance_bps < 0 or tolerance_bps > BPS_DENOM:
        raise ValueError(f"tolerance_bps must be in 0..={BPS_DENOM}, got {tolerance_bps}")
    margin = (expected * tolerance_bps) // BPS_DENOM
    if kind == "collateral":
        low = max(1, expected - margin) if expected > 0 else 0
        high = (expected + margin) if symmetric else max(expected, OPEN_UPPER_BOUND)
    elif kind == "liability":
        low = max(0, expected - margin) if symmetric else 0
        high = expected + margin
    else:
        raise ValueError(f"Unknown bound kind: {kind!r}")
    return {"min": str(low), "max": str(high)}


def _parse_i128_str(val: Any, label: str) -> int:
    if not isinstance(val, str) or not val.strip():
        raise ValueError(f"{label} must be an i128 integer encoded as a JSON string for Stellar CLI")
    try:
        return int(val)
    except ValueError as exc:
        raise ValueError(f"{label} is not a valid integer string: {val!r}") from exc


def validate_envelope(envelope: dict[str, Any]) -> None:
    """Fail-closed validation mirroring BlendLiquidationFillGuard invariants + Stellar CLI string i128 encoding."""
    required = {
        "pool",
        "borrower",
        "expected_auction_block",
        "max_ledger",
        "fill_percent",
        "collateral_bounds",
        "liability_bounds",
    }
    missing = required - set(envelope.keys())
    if missing:
        raise ValueError(f"Missing envelope fields: {sorted(missing)}")
    pct = envelope["fill_percent"]
    if not isinstance(pct, int) or isinstance(pct, bool) or pct < 1 or pct > 100:
        raise ValueError("fill_percent must be an integer in 1..=100")
    for field in ("expected_auction_block", "max_ledger"):
        v = envelope[field]
        if not isinstance(v, int) or isinstance(v, bool) or v < 0:
            raise ValueError(f"{field} must be a non-negative integer")
    if envelope["max_ledger"] < envelope["expected_auction_block"]:
        raise ValueError("max_ledger must be >= expected_auction_block")

    has_positive_col = False
    for map_name, require_pos in (("collateral_bounds", True), ("liability_bounds", False)):
        bounds = envelope[map_name]
        if not isinstance(bounds, dict):
            raise ValueError(f"{map_name} must be an object mapping reserve index to {{min, max}}")
        for key, bound in bounds.items():
            idx = int(key)
            if idx < 0:
                raise ValueError(f"{map_name} reserve index must be >= 0")
            if not isinstance(bound, dict) or "min" not in bound or "max" not in bound:
                raise ValueError(f"{map_name}[{key}] must have min and max")
            bmin = _parse_i128_str(bound["min"], f"{map_name}[{key}].min")
            bmax = _parse_i128_str(bound["max"], f"{map_name}[{key}].max")
            if bmin > bmax:
                raise ValueError(f"{map_name}[{key}] invalid bounds: min={bmin}, max={bmax}")
            if require_pos and bmin > 0:
                has_positive_col = True
    if not has_positive_col:
        raise ValueError("collateral_bounds must contain at least one reserve with min > 0")


def build_envelope(
    *,
    pool: str,
    borrower: str,
    auction_block: int,
    max_ledger: int,
    fill_percent: int,
    collateral_specs: list[str],
    liability_specs: list[str],
    tolerance_bps: int,
    symmetric: bool = False,
) -> dict[str, Any]:
    col_bounds: dict[str, dict[str, str]] = {}
    for spec in collateral_specs:
        idx, amt = parse_reserve_amount(spec)
        col_bounds[str(idx)] = apply_bps_tolerance(amt, tolerance_bps, kind="collateral", symmetric=symmetric)
    liab_bounds: dict[str, dict[str, str]] = {}
    for spec in liability_specs:
        idx, amt = parse_reserve_amount(spec)
        liab_bounds[str(idx)] = apply_bps_tolerance(amt, tolerance_bps, kind="liability", symmetric=symmetric)

    envelope = {
        "borrower": borrower,
        "collateral_bounds": col_bounds,
        "expected_auction_block": auction_block,
        "fill_percent": fill_percent,
        "liability_bounds": liab_bounds,
        "max_ledger": max_ledger,
        "pool": pool,
    }
    validate_envelope(envelope)
    return envelope


def build_stellar_invoke_cmd(
    *,
    contract_id: str,
    source: str,
    operator: str,
    envelope: dict[str, Any],
    network: str = "testnet",
    dry_run: bool = True,
) -> list[str]:
    validate_envelope(envelope)
    cmd = [
        "stellar",
        "contract",
        "invoke",
        "--id",
        contract_id,
        "--source-account",
        source,
        "--network",
        network,
    ]
    if dry_run:
        cmd.append("--send=no")
    cmd.extend([
        "--",
        "guarded_fill",
        "--operator",
        operator,
        "--envelope",
        json.dumps(envelope, separators=(",", ":"), sort_keys=True),
    ])
    return cmd


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fillguard", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser(
        "build-envelope",
        help="Compute and validate a FillEnvelope JSON from simulated Blend position share deltas (7 decimals)",
    )
    p_build.add_argument("--pool", required=True)
    p_build.add_argument("--borrower", required=True)
    p_build.add_argument("--auction-block", type=int, required=True)
    p_build.add_argument("--max-ledger", type=int, required=True)
    p_build.add_argument("--fill-percent", type=int, required=True)
    p_build.add_argument("--collateral", action="append", default=[], help="Expected collateral share delta '<idx>:<shares>'")
    p_build.add_argument("--liability", action="append", default=[], help="Expected liability share delta '<idx>:<shares>'")
    p_build.add_argument("--tolerance-bps", type=int, default=200, help="One-sided slippage tolerance in bps (default 200 = 2%%)")
    p_build.add_argument("--symmetric", action="store_true", help="Also cap upside (tight collateral max and liability min)")
    p_build.add_argument("--out", type=Path, help="Optional file path to write the envelope JSON")

    p_send = sub.add_parser("send", help="Validate an envelope and simulate or submit guarded_fill via Stellar CLI")
    p_send.add_argument("--contract-id", default=DEFAULT_CONTRACT_ID)
    p_send.add_argument("--source", required=True, help="Stellar CLI key alias or public address (for --dry-run)")
    p_send.add_argument("--operator", required=True, help="Operator Stellar address")
    p_send.add_argument("--envelope-file", type=Path, required=True)
    p_send.add_argument("--network", default="testnet")
    p_send.add_argument("--dry-run", action="store_true", help="Simulate only (--send=no)")

    args = parser.parse_args(argv)

    if args.command == "build-envelope":
        try:
            env = build_envelope(
                pool=args.pool,
                borrower=args.borrower,
                auction_block=args.auction_block,
                max_ledger=args.max_ledger,
                fill_percent=args.fill_percent,
                collateral_specs=args.collateral,
                liability_specs=args.liability,
                tolerance_bps=args.tolerance_bps,
                symmetric=args.symmetric,
            )
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        rendered = json.dumps(env, indent=2, sort_keys=True)
        if args.out:
            args.out.write_text(rendered + "\n", encoding="utf-8")
        print(rendered)
        return 0

    if args.command == "send":
        try:
            env = json.loads(args.envelope_file.read_text(encoding="utf-8"))
            cmd = build_stellar_invoke_cmd(
                contract_id=args.contract_id,
                source=args.source,
                operator=args.operator,
                envelope=env,
                network=args.network,
                dry_run=args.dry_run,
            )
        except (OSError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        res = subprocess.run(cmd)
        return res.returncode

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
