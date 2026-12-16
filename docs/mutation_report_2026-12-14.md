# N3 Mutation Report — `blend_fill_guard` (2026-12-14)

- Critical set: **11/11 mutants killed (100.0%)** — `M01`–`M11`.
- Hardening set: **2/2 mutants killed** — `M12` (upper delta bound off by one) and
  `M13` (bounds `min > max` accepted).
- Overflow set: **2/2 mutants killed** — `M14` (unrepresentable delta silently becomes
  zero) and `M15` (unrepresentable delta saturates instead of failing closed), both by
  the new test `i128_delta_overflow_is_rejected_with_arithmetic_overflow`.
- Total: **15/15**.
- Target file: `contracts/fill-guard/src/lib.rs`
  (`sha256=1747530bb3dea2a5643c40a052181a5b783d80f0963b0e61cde85c58b6a6c17a`, unchanged
  before and after the run; earlier runs used `a4b7ab39…` for round 4 and `eb2ab9f8…` for
  round 3 with the same 15/15 result. The hash moved with the style-gate round described
  below, which touches no executable logic).
- Harness: `scripts/mutation_check.py` (applies one exact-string mutant at a time,
  runs the offline suite, restores the source and verifies its SHA-256).
- Per-mutant execution log with the failing test names: `docs/mutation_run_log_2026-12-14.md`.
- Command per mutant: `CARGO_NET_OFFLINE=true cargo test --workspace --offline`

| Mutant | Status | Killed by |
|---|---|---|
| `M01_remove_operator_auth` | **KILLED** | `inv1_nested_auth_required_and_control_succeeds` |
| `M02_allow_zero_percent` | **KILLED** | `inv5_rejects_invalid_percent_expired_ledger_and_block_mismatch` |
| `M03_allow_101_percent` | **KILLED** | `inv5_rejects_invalid_percent_expired_ledger_and_block_mismatch` |
| `M04_bypass_expiry` | **KILLED** | `inv5_rejects_invalid_percent_expired_ledger_and_block_mismatch` |
| `M05_bypass_auction_block` | **KILLED** | `inv5_rejects_invalid_percent_expired_ledger_and_block_mismatch` |
| `M06_wrong_request_type` | **KILLED** | 7 tests, including `boundary_block_difs_and_fill_percents` |
| `M07_remove_positive_min_check` | **KILLED** | `inv5_rejects_invalid_percent_expired_ledger_and_block_mismatch` |
| `M08_remove_delta_min_check` | **KILLED** | 4 tests, including `inv2_and_inv6_frontrun_reverts_collateral_bound_with_full_rollback` |
| `M09_remove_delta_max_check` | **KILLED** | `inv2_and_inv3_exact_min_eq_max_and_one_share_boundaries` |
| `M10_remove_after_only_check` | **KILLED** | 5 tests, including `inv4_unspecified_liability_reserve_rejected_by_implicit_zero_bound` |
| `M11_skip_supply_validation` | **KILLED** | `inv4_supply_modified_removed_key_and_unexpected_new_key_all_rejected` |
| `M12_delta_max_off_by_one` | **KILLED** | `inv2_and_inv3_exact_min_eq_max_and_one_share_boundaries` |
| `M13_skip_bounds_inversion_check` | **KILLED** | `inv5_rejects_invalid_percent_expired_ledger_and_block_mismatch` |
| `M14_overflow_becomes_zero_delta` | **KILLED** | `i128_delta_overflow_is_rejected_with_arithmetic_overflow` |
| `M15_overflow_saturates` | **KILLED** | `i128_delta_overflow_is_rejected_with_arithmetic_overflow` |

## Round-4 test-only tightening (N01) and its mutation rerun

The round-3 Codex PASS left one nonblocking note: the `block_dif` matrix accepted
`liability in [0, 2_000_0000000]` for the `400`/`401` rows although upstream
`auction.rs` sets `bid_modifier = 0` there and the liability delta is exactly zero.
`boundary_block_difs_and_fill_percents` now uses `{min: 0, max: 0}` for those two rows,
asserts `liability_delta > 0` for every row below `400`, and re-reads
`pool.get_positions` directly (not through the guard) to confirm the pool itself moved
zero liability. This is a test-only change: the release WASM rebuilt afterwards is
byte-identical (`6,664 B`, `sha256=998dc91b…`), so the deployed contract is still bound
to the source under review. The mutation rerun on the new source hash is again **15/15
killed** with the same killer tests.

## Round-5 style gate: `rustfmt` + `clippy` now installed and clean

The round-4 review left a nonblocking note that `cargo fmt` and `cargo clippy` were not
available on the build machine. The `rustfmt` and `clippy` components were installed for
the pinned toolchain (`rustup component add rustfmt clippy`; `rustfmt 1.11.0-stable`,
`clippy 0.1.100`, `rustc 1.100.1`), so the style gates are now measured instead of
missing:

- `cargo fmt --all` applied once, then `cargo fmt --all -- --check` exits clean.
- `cargo clippy --workspace --all-targets --offline` reports **0 warnings**. Two lint
  classes are allowed with a written reason instead of being silenced globally:
  - `clippy::too_many_arguments` on `pub mod blend_pool`, because the arity comes from
    the pool contract's own ABI via `contractimport!`; the generated client cannot
    change it.
  - `clippy::zero_prefixed_literal` and `clippy::inconsistent_digit_grouping` inside
    `mod tests`, because the fixtures express amounts in Blend's 7-decimal fixed point
    and write `0_7500000` for 0.75 with a leading zero as the decimal mark.
- One real clippy finding was fixed, not allowed:
  `assert!(delta >= 450_0000000 && delta <= 550_0000000)` became
  `assert!((450_0000000..=550_0000000).contains(&delta))`.
- Accepted risk recorded by the round-5 review: the `inconsistent_digit_grouping` allow
  also silences an odd grouping such as `1_000_000_000_0000000` (100,000,000.0000000).
  It is kept because those literals follow the upstream Blend fixture documents; rewriting
  them risks a wrong value more than it removes a typo risk.
- These are formatting/lint-only edits. After them: suite **12/12**, mutation **15/15
  killed** on `sha256=1747530b…`, and `stellar contract build` still produces
  **`6,664 B` / `sha256=998dc91b…`**, byte-identical to the code fetched back from
  Testnet, so the deployment binding is unaffected.

## Known gaps of this harness

- The `ArithmeticOverflow` branch is now covered through the public `guarded_fill` path:
  `SyntheticPool` mode 4 returns `collateral{0} = i128::MAX` before the fill and
  `i128::MIN` after it, so the signed delta is unrepresentable; mode 5 is the control
  that the same bounds accept a representable delta. The real Blend fixture cannot
  reach `i128` limits, which is why the synthetic pool is used for this branch only.
- The harness kills mutants only through the existing test suite; it does not prove the
  mutants are exhaustive over the guard logic. The invariant list in the README is the
  scope reference.
- `M06` changes the request type used against the mock pool, so several tests fail at
  once; it is kept because it validates that the fill request, not an arbitrary request,
  is submitted.
