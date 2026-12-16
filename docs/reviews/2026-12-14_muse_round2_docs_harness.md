# Muse cold review (round 2) — deployment evidence and mutation harness

construtor: OpenCode (operador)
revisor: Muse

- Date: 2026-12-14
- Candidate: the evidence/harness packet for `blend_fill_guard/` after the round-1
  PASS: `TESTNET_DEPLOYMENT.md`, `README.md`, `scripts/mutation_check.py`,
  `docs/mutation_report_2026-12-14.md`, `docs/mutation_run_log_2026-12-14.md`, with
  the unchanged contract source (`sha256=6cc5aee0…`).
- Verdict: **PASS** for the documentation and harness scope. Confirmed defects: none.
- Read-only invocation; Muse ran no commands and made no network calls, so live
  binding and hashes remain unverified by Muse. The requester ran
  `sha256sum -c FINGERPRINT.txt` on the 11-file packet (exit 0) before the call.
- No edit, deploy, broadcast, publication or submission occurred.

## Reviewed and held

- The transcripts cannot contradict the code: the guard checks `fill_percent` before
  expiry, so the recorded `#1` then `#2` sequence is the only possible outcome for
  those arguments, and `max_ledger = 0` is genuinely expired at ledger 6,255,237.
- The pins match `Cargo.lock`/`Cargo.toml` (SDK 29.0.1) and the release profile flags;
  the invoke example's string map keys and string `i128` values agree with the
  contract types.
- Harness: every mutant touches production code, no compile error counts as killed,
  failing tests come from cargo output, and restore plus hash check runs in `finally`;
  a surviving mutant would exit non-zero.
- Counts agree between the report, the generated log and the Codex note.

## Nonblocking notes (all addressed in round 2b)

1. Record `echo $?` and the full `ls -l` line instead of an annotated size.
2. Change "must reproduce" to "should reproduce on the pinned toolchain".
3. Change "show its own codes" to "consistent with its own codes plus the hash match".
4. Tighten the fallback parser filter, which was vacuous.
5. Add mutants for boundaries (`>` against `>=`), `min > max`, and overflow.

This PASS covers documentation and harness only. It does not assert contest results,
prize eligibility, novelty, production readiness, or independent verification of the
testnet evidence.
