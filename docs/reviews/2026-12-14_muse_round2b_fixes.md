# Muse cold review (round 2b) — fixes after the round-2 PASS

construtor: OpenCode (operador)
revisor: Muse

- Date: 2026-12-14
- Candidate: the four files changed to close the round-2 notes — `TESTNET_DEPLOYMENT.md`,
  `README.md`, `scripts/mutation_check.py`, `docs/mutation_run_log_2026-12-14.md`,
  `docs/mutation_report_2026-12-14.md`; contract source still `sha256=6cc5aee0…`.
- Verdict: **PASS**. Confirmed defects: none.
- Read-only invocation; Muse ran no commands and made no network calls.

## Reviewed and held

- Round-2 closures hold: `echo $?` → `0` and the full `ls -l` line (6,664 bytes) are
  recorded; the invoke paragraph now claims only consistency with the contract's own
  error codes plus the code-hash match and calls the transcript a requester record; the
  build note says "should reproduce on this toolchain".
- `M12` (`delta > bound.max` → `bound.max + 1`) is a real relaxation: the exact-bound
  case in `inv2_and_inv3_exact_min_eq_max_and_one_share_boundaries` uses
  `max = exact - 1`, so the mutant turns an expected revert into success.
- `M13` (bounds-inversion check disabled) accepts `min = 100, max = 50`, and `inv5`
  expects `InvalidBounds`, so the mutant fails that assertion.
- Counts agree: critical set `M01`–`M11`, hardening pair adds to **13/13**; the Codex
  note covers only the older 11/11 critical scope, which is consistent.

## Nonblocking notes (addressed in the same round)

1. The harness docstring said 11 mutants but the tuple holds 13 — corrected.
2. `TESTNET_DEPLOYMENT.md` cited only 11/11 with no total — now states 13/13.
3. The fallback filter still accepted any lowercase word — now requires `::` in the name.

This PASS covers documentation and harness only. It does not assert contest results,
prize eligibility, novelty, production readiness, or independent verification of the
testnet evidence.
