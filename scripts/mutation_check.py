#!/usr/bin/env python3
"""Run the 19 mutants (M01-M19) of the fill guard and log each execution.

Each mutant is a single exact-string replacement inside
``contracts/fill-guard/src/lib.rs``. The script applies one mutant at a time,
runs the offline workspace test suite, records the failing tests, and restores the
original file, verifying its SHA-256 once at the end of the run (and in a
``finally`` block if the run aborts).

No network access is used: the test run sets ``CARGO_NET_OFFLINE=true`` and
passes ``--offline`` to cargo.

Usage:
    python3 scripts/mutation_check.py [--report PATH] [--json PATH]

Exit code is 0 only when every mutant is killed by a real test failure.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "contracts" / "fill-guard" / "src" / "lib.rs"
DEFAULT_REPORT = ROOT / "docs" / "mutation_run_log.md"


@dataclass(frozen=True)
class Mutant:
    ident: str
    description: str
    old: str
    new: str


MUTANTS: tuple[Mutant, ...] = (
    Mutant(
        "M01_remove_operator_auth",
        "drop operator.require_auth()",
        "        operator.require_auth();",
        "        // mutation: operator auth removed",
    ),
    Mutant(
        "M02_allow_zero_percent",
        "accept fill_percent == 0",
        "        if envelope.fill_percent == 0 || envelope.fill_percent > 100 {",
        "        if envelope.fill_percent > 100 {",
    ),
    Mutant(
        "M03_allow_101_percent",
        "raise the percent ceiling to 1000",
        "        if envelope.fill_percent == 0 || envelope.fill_percent > 100 {",
        "        if envelope.fill_percent == 0 || envelope.fill_percent > 1000 {",
    ),
    Mutant(
        "M04_bypass_expiry",
        "ignore max_ledger",
        "        if env.ledger().sequence() > envelope.max_ledger {",
        "        if false {",
    ),
    Mutant(
        "M05_bypass_auction_block",
        "ignore the expected auction block",
        "        if auction.block != envelope.expected_auction_block {",
        "        if false {",
    ),
    Mutant(
        "M06_wrong_request_type",
        "submit a non-fill request type",
        "                request_type: REQUEST_TYPE_FILL_USER_LIQ,\n"
        "                address: envelope.borrower.clone(),",
        "                request_type: REQUEST_TYPE_FILL_USER_LIQ + 1,\n"
        "                address: envelope.borrower.clone(),",
    ),
    Mutant(
        "M07_remove_positive_min_check",
        "stop requiring a positive collateral minimum",
        "    if require_positive_min && !has_positive_min {",
        "    if false && require_positive_min && !has_positive_min {",
    ),
    Mutant(
        "M08_remove_delta_min_check",
        "drop the lower delta bound",
        "        if delta < bound.min || delta > bound.max {",
        "        if delta > bound.max {",
    ),
    Mutant(
        "M09_remove_delta_max_check",
        "drop the upper delta bound",
        "        if delta < bound.min || delta > bound.max {",
        "        if delta < bound.min {",
    ),
    Mutant(
        "M10_remove_after_only_check",
        "skip the after-only (new key) check",
        "        if a < bound.min || a > bound.max {",
        "        if false {",
    ),
    Mutant(
        "M11_skip_supply_validation",
        "compare supply against itself",
        "            &before.supply,\n            &after.supply,",
        "            &before.supply,\n            &before.supply,",
    ),
    Mutant(
        "M12_delta_max_off_by_one",
        "allow one unit above the upper delta bound",
        "        if delta < bound.min || delta > bound.max {",
        "        if delta < bound.min || delta > bound.max.saturating_add(1) {",
    ),
    Mutant(
        "M13_skip_bounds_inversion_check",
        "accept a bound where min > max",
        "        if b.min > b.max {",
        "        if false {",
    ),
    Mutant(
        "M14_overflow_becomes_zero_delta",
        "treat an unrepresentable delta as zero",
        "        let delta = a\n"
        "            .checked_sub(b)\n"
        "            .unwrap_or_else(|| panic_with_error!(env, GuardError::ArithmeticOverflow));",
        "        let delta = a.checked_sub(b).unwrap_or(0);",
    ),
    Mutant(
        "M15_overflow_saturates",
        "saturate an unrepresentable delta instead of failing closed",
        "        let delta = a\n"
        "            .checked_sub(b)\n"
        "            .unwrap_or_else(|| panic_with_error!(env, GuardError::ArithmeticOverflow));",
        "        let delta = a.saturating_sub(b);",
    ),
    Mutant(
        "M16_skip_absent_reserve_check",
        "skip Loop 3: absent reserve bound check in check_delta_map",
        "    for (k, bound) in bounds.iter() {\n"
        "        if before.contains_key(k) || after.contains_key(k) {\n"
        "            continue;\n"
        "        }\n"
        "        if 0 < bound.min || 0 > bound.max {\n"
        "            panic_with_error!(env, err);\n"
        "        }\n"
        "    }",
        "    // mutation: skip absent reserve bound check (Loop 3)\n"
        "    for (k, bound) in bounds.iter() {\n"
        "        if before.contains_key(k) || after.contains_key(k) {\n"
        "            continue;\n"
        "        }\n"
        "        // mutation: condition always false\n"
        "        if false {\n"
        "            panic_with_error!(env, err);\n"
        "        }\n"
        "    }",
    ),
    Mutant(
        "M17_drop_absent_reserve_max_check",
        "keep only the min>0 half of the Loop 3 absent-reserve check",
        "        if 0 < bound.min || 0 > bound.max {\n"
        "            panic_with_error!(env, err);\n"
        "        }",
        "        // mutation: drop the max<0 half of Loop 3\n"
        "        if 0 < bound.min {\n"
        "            panic_with_error!(env, err);\n"
        "        }",
    ),
    Mutant(
        "M18_skip_liability_bounds_validation",
        "skip validate_bounds_map on liability_bounds",
        "        validate_bounds_map(&env, &envelope.liability_bounds, false);",
        "        // mutation: liability bounds validation skipped",
    ),
    Mutant(
        "M19_skip_guarded_fill_event",
        "skip publishing the successful guarded-fill event",
        "        .publish(&env);",
        "        ; // mutation: guarded-fill event emission skipped",
    ),
)

FAILED_TEST = re.compile(r"^\s{4}([a-z0-9_:]+)\s*$", re.MULTILINE)
TEST_FAILED_LINE = re.compile(r"^test (\S+) \.\.\. FAILED$", re.MULTILINE)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_suite() -> tuple[int, str, list[str]]:
    env = dict(os.environ)
    env["CARGO_NET_OFFLINE"] = "true"
    env.setdefault("PATH", "")
    cargo_bin = Path.home() / ".cargo" / "bin"
    if cargo_bin.is_dir():
        env["PATH"] = f"{cargo_bin}{os.pathsep}{env['PATH']}"
    proc = subprocess.run(
        ["cargo", "test", "--workspace", "--offline"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    output = proc.stdout + proc.stderr
    failed = sorted(set(TEST_FAILED_LINE.findall(output)))
    if not failed:
        # Fallback: the summary block lists bare test names under "failures:".
        block = output.split("\nfailures:\n", 1)
        if len(block) == 2:
            head = block[1].split("\ntest result:", 1)[0]
            failed = sorted(
                {name for name in FAILED_TEST.findall(head) if "::" in name}
            )
    return proc.returncode, output, failed


def classify(exit_code: int, failed: list[str], output: str) -> str:
    if exit_code == 0:
        return "SURVIVED"
    if failed:
        return "KILLED"
    if "error[" in output or "error: could not compile" in output:
        return "COMPILE_ERROR"
    return "KILLED_NO_TEST_NAME"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args()

    original = TARGET.read_text()
    original_hash = sha256(TARGET)
    print(f"baseline sha256={original_hash}", flush=True)

    baseline_code, baseline_output, baseline_failed = run_suite()
    if baseline_code != 0:
        print("baseline suite is not green; aborting", file=sys.stderr)
        print(baseline_output[-4000:], file=sys.stderr)
        return 2

    results: list[dict[str, object]] = []
    all_killed = True
    try:
        for mutant in MUTANTS:
            occurrences = original.count(mutant.old)
            if occurrences != 1:
                raise SystemExit(
                    f"{mutant.ident}: expected 1 occurrence, found {occurrences}"
                )
            TARGET.write_text(original.replace(mutant.old, mutant.new, 1))
            code, output, failed = run_suite()
            status = classify(code, failed, output)
            if status != "KILLED":
                all_killed = False
            results.append(
                {
                    "mutant": mutant.ident,
                    "description": mutant.description,
                    "old": mutant.old,
                    "new": mutant.new,
                    "exit_code": code,
                    "status": status,
                    "failing_tests": failed,
                }
            )
            print(f"{mutant.ident}: {status} {failed}", flush=True)
    finally:
        TARGET.write_text(original)
        restored_hash = sha256(TARGET)
        print(f"restored sha256={restored_hash}", flush=True)
        if restored_hash != original_hash:
            raise SystemExit("restore failed: sha256 mismatch")

    killed = sum(1 for r in results if r["status"] == "KILLED")
    lines = [
        f"# Mutation run log — `blend_fill_guard` (generated {datetime.date.today().isoformat()})",
        "",
        "- Generated by `blend_fill_guard/scripts/mutation_check.py`; every mutant is one",
        "  exact-string replacement in `contracts/fill-guard/src/lib.rs`, applied alone,",
        "  tested offline, then reverted and hash-verified.",
        f"- Baseline (unmutated) suite: green, source sha256 `{original_hash}`.",
        f"- Result: **{killed}/{len(results)} killed**.",
        "- Command per mutant: `CARGO_NET_OFFLINE=true cargo test --workspace --offline`.",
        "- A mutant counts as killed only when the suite fails with at least one named test.",
        "- The filename `mutation_run_log.md` is stable; the header date and source hash",
        "  reflect the date and tree of this generation run.",
        "",
        "| Mutant | Change | Status | Failing tests |",
        "|---|---|---|---|",
    ]
    for row in results:
        change = row["description"].replace("|", "\\|")
        tests = ", ".join(f"`{t}`" for t in row["failing_tests"]) or "—"
        lines.append(f"| `{row['mutant']}` | {change} | **{row['status']}** | {tests} |")
    lines += ["", "## Exact replacements", ""]
    for row in results:
        lines += [
            f"### `{row['mutant']}`",
            "",
            "```diff",
            "-" + str(row["old"]).replace("\n", "\n-"),
            "+" + str(row["new"]).replace("\n", "\n+"),
            "```",
            "",
        ]
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text("\n".join(lines) + "\n")
    print(f"report written: {args.report}", flush=True)

    if args.json:
        args.json.write_text(json.dumps(results, indent=2) + "\n")
        print(f"json written: {args.json}", flush=True)

    return 0 if all_killed else 1


if __name__ == "__main__":
    sys.exit(main())
