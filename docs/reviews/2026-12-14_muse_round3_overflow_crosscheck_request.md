# Cold adversarial review (round 3) — overflow branch + upstream cross-check

construtor: Operador (OpenCode)
revisor: Muse

You are a cold, read-only adversarial reviewer. Shell, write, and web tools are
disabled by the invocation flags: do not edit files, run commands, access the
network, credentials, wallet files, or external services; do not deploy,
broadcast, publish, or submit anything.

Workspace: `blend_fill_guard/` (Stellar Hacks: Full Orbit, Blend Liquidation Fill
Guard, already deployed to Stellar Testnet). You cannot run shell, so all hashes
below are unverified by you; the requester ran `sha256sum -c` on the 7-line
fingerprint (exit 0) before this call.

## What changed since the round-2b PASS

1. `contracts/fill-guard/src/lib.rs` — test-only change (no production path edited):
   - `SyntheticPool::get_positions` now reads its mode; **mode 4** returns
     `collateral{0} = i128::MAX` and empty liabilities/supply.
   - `SyntheticPool::submit` gains **mode 4** (`collateral{0} = i128::MIN`) and
     **mode 5** (representable delta `100 -> 150`, supply unchanged).
   - New test `i128_delta_overflow_is_rejected_with_arithmetic_overflow`: with
     `collateral_bounds{0} = {min: 1, max: i128::MAX}` the guard must return its own
     `GuardError::ArithmeticOverflow` (code 8); mode 5 is the control that the same
     bounds accept a representable delta.
   - This closes the round-2b finding #5 ("add mutants for … overflow") that had been
     left open because no test drove an `i128` delta near the type limits.
2. `scripts/mutation_check.py` — 13 → 15 mutants: `M14_overflow_becomes_zero_delta`
   (`checked_sub(...).unwrap_or_else(panic ArithmeticOverflow)` → `unwrap_or(0)`) and
   `M15_overflow_saturates` (same expression → `a.saturating_sub(b)`).
3. `docs/mutation_report_2026-12-14.md`, `docs/mutation_run_log_2026-12-14.md`
   (regenerated), `README.md`, `TESTNET_DEPLOYMENT.md` — counts and the new evidence
   line.
4. New `docs/blend_source_crosscheck_2026-12-14.md` — closes the round-2 finding about
   the unverified `block_dif=401` case and the two ABI constants, by quoting the
   upstream tag `v2.0.0_pool_cli22.0.1`
   (commit `c19abee5b9be4f49e0cda9057e87d343e5dcc095`):
   `AuctionType::UserLiquidation = 0` (`pool/src/auctions/auction.rs`),
   `RequestType::FillUserLiquidationAuction = 6` (`pool/src/pool/actions.rs`), and the
   `block_dif` lot/bid modifiers.

## Fingerprint of the reviewed packet

`docs/reviews/2026-12-14_muse_round3_fingerprint.txt` (sha256 per file):

- `contracts/fill-guard/src/lib.rs` `eb2ab9f8e228b7636a712b724b61bcd5d02eb63fe2f24418594d64b492474a22`
- `scripts/mutation_check.py` `cfacaa6b9c0ce03127ae6aca4fe43d6e8aa187702d6dacb82f8fcb18a906aef0`
- `docs/mutation_report_2026-12-14.md` `91c313ea5e1511d6050bb5aa1101b87a31116648801bf8ae04edeb8199823881`
- `docs/mutation_run_log_2026-12-14.md` `2a3e686be49088756b6d60a18cd31d32d04a200ad32419443a2db7719734fffe`
- `docs/blend_source_crosscheck_2026-12-14.md` `32ef54d163aba689ca25b52422ee5aaf196e190b6e3d5f8290ead1d24ac0530f`
- `README.md` `c8d48b27abb0bdb37f64369c6683130501376750040f680953b1117334c7ce91`
- `TESTNET_DEPLOYMENT.md` `a5ecac769d3fe807387effe56a97a788d2f72dd8cfe0703fcc2f55257eff1a57`

Requester evidence for this round (local, not run by you): `cargo test --workspace
--offline` = **12/12 passed**; `python3 scripts/mutation_check.py` = **15/15 killed**,
source sha256 restored to `eb2ab9f8…` before and after the run; `stellar contract build`
reproduced **6,664 bytes / sha256=998dc91b…**, byte-identical to the deployed WASM.

## Review questions

1. Does the new test actually prove the overflow branch, or could it pass for the wrong
   reason (e.g. bounds validation firing first, or the synthetic pool not being the code
   under test)?
2. Are `M14` and `M15` real production-code mutants, and do they fail *only* through the
   new test? Does `M15` (`saturating_sub`) genuinely exercise a wrong-but-compiles
   behaviour instead of an equivalent mutant?
3. Is the claimed "test-only change, deployed artifact unchanged" argument sound given the
   `#[cfg(test)]` boundary and the `include_bytes!` of the built WASM in the integration
   test?
4. Are the upstream quotes in the cross-check document sufficient to justify the constants
   and the `block_dif=401` expectation, or does anything remain unsupported?
5. Any new misleading claim in the docs, and does the report/log/fingerprint stay
   internally consistent?

Return **PASS** or **FAIL** with confirmed defects (file:line, concrete failure path,
smallest regression test), and keep nonblocking notes separate from confirmed findings.
