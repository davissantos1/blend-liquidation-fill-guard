# Cold adversarial review (round 5) — style gates and documentation follow-ups

construtor: Operador (OpenCode)
revisor: Muse

You are a cold, read-only adversarial reviewer. Shell, write, and web tools are
disabled by the invocation flags: do not edit files, run commands, access the
network, credentials, wallet files, or external services; do not deploy,
broadcast, publish, or submit anything.

Workspace: `blend_fill_guard/` (Stellar Hacks: Full Orbit, Blend Liquidation Fill
Guard, already deployed to Stellar Testnet). You cannot run shell, so the hashes
below are unverified by you; the requester ran `sha256sum -c` on the fingerprint
file (exit 0) before this call.

## Context: what your round-4 review already covered

Round 4 returned **PASS** for the test-only `[0, 0]` liability-bound tightening
(`docs/reviews/2026-12-15_muse_round4_n01_review.md`) and left three nonblocking
notes. This round closes all three and changes no logic.

## What changed since the round-4 candidate

1. **Style gate available and clean (your note 3).** `rustfmt` and `clippy` were
   installed for the pinned toolchain (`rustup component add rustfmt clippy`;
   `rustfmt 1.11.0-stable`, `clippy 0.1.100`, `rustc 1.100.1`), so the gates are now
   measured rather than missing:
   - `cargo fmt --all` applied once; `cargo fmt --all -- --check` now exits clean.
   - `cargo clippy --workspace --all-targets --offline` now reports **0 warnings**.
   - Two lint classes carry a written, scoped `allow` instead of a global silence:
     - `clippy::too_many_arguments` on `pub mod blend_pool`: the arity comes from the
       pool contract's own ABI through `contractimport!`, so the generated client
       cannot change it.
     - `clippy::zero_prefixed_literal` + `clippy::inconsistent_digit_grouping` on
       `mod tests`: the fixtures use Blend's 7-decimal fixed point and write
       `0_7500000` for 0.75, with the leading zero marking the decimal point.
   - One real clippy finding was **fixed, not allowed**:
     `assert!(delta >= 450_0000000 && delta <= 550_0000000)` became
     `assert!((450_0000000..=550_0000000).contains(&delta))`.
2. **Stale `[0, max]` wording (your note 1).** `docs/blend_source_crosscheck_2026-12-14.md`
   now says the `400`/`401` rows use the tight `[0, 0]`, explains that the earlier wide
   bound was superseded, and keeps the rule that rows below `400` must show a strictly
   positive liability delta.
3. **Review-file naming (your note 2).** `TESTNET_DEPLOYMENT.md` now names both Codex
   PASS records explicitly: `2026-12-14_codex_n3_pass.md` (N3) and
   `2026-12-14_codex_round3_overflow_crosscheck.md` (round 3).
4. **Bookkeeping.** `README.md` gains the `rustfmt`/`clippy` pins and two extra commands
   in the reproduce block; `SUBMISSION.md` replaces the "fmt/clippy unavailable"
   limitation with the measured, scoped statement; `docs/mutation_report_2026-12-14.md`
   records the new source hash and a round-5 section.

## Local evidence produced by the requester (not re-run by you)

- `cargo fmt --all -- --check`: clean.
- `cargo clippy --workspace --all-targets --offline`: 0 warnings.
- `cargo test --workspace --offline`: **12/12 passed**.
- `python3 scripts/mutation_check.py`: **15/15 killed**, baseline source restored to
  `sha256=1747530b…` (before and after identical).
- `stellar contract build`: **`6,664 B`**,
  `sha256=998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd`,
  byte-identical to the code fetched back from Testnet, so the deployment binding is
  unchanged by a style-only round.

## What to check

1. Is every edit in this round genuinely non-semantic for the release artifact? Point
   at anything that could change behaviour rather than formatting or lint level.
2. Are the two `allow`s justified where they are placed, and do they fail to hide a
   real defect in either the pool client surface or the fixture literals?
3. Does the `assert!((…).contains(&delta))` rewrite preserve the exact inclusive
   bounds of the previous comparison?
4. Are the documented hashes, counts and the "deployed code unchanged" claim still
   consistent across `README.md`, `TESTNET_DEPLOYMENT.md`,
   `docs/mutation_report_2026-12-14.md` and `docs/mutation_run_log_2026-12-14.md`?
5. Anything in `SUBMISSION.md` that now overstates what the style gates prove.

## Fingerprint of the reviewed packet

See `docs/reviews/2026-12-15_muse_round5_fingerprint.txt` (sha256 per file, 9 files).

## Limits

Static review only. Report defects with file and line; if you find none, say PASS for
this candidate explicitly and list nonblocking notes separately. Do not assert contest
results, prize eligibility, novelty or production readiness.

## Attempt log

- `2026-12-15T04:10Z` — first round-5 attempt.
