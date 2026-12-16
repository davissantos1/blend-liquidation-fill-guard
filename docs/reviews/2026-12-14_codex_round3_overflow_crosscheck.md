# Cross-family review (round 3) — overflow branch, wasm success path, upstream cross-check

construtor: Operador (OpenCode)
revisor: Codex (família diferente), escala N3

- Date: 2026-12-14 23:30–00:05 BRT
- Scope: test-only changes in `contracts/fill-guard/src/lib.rs`, mutants `M14`/`M15`,
  the regenerated mutation report/log, the new `docs/blend_source_crosscheck_2026-12-14.md`,
  `README.md` and `TESTNET_DEPLOYMENT.md`.
- Invocation: `Brain/Tools/Codex_Ask.sh -C blend_fill_guard -s read-only` with an explicit
  read-only mandate (no edit, no shell writes, no network, no credentials, no deploy,
  broadcast, publication or submission).
- Candidate fingerprint: `docs/reviews/2026-12-14_muse_round3_fingerprint.txt`
  (7 files, `sha256sum -c` exit 0 locally).

## Muse attempt (blocked, no verdict)

`muse exec --disable-shell --disable-write --disable-web-tools --approval-mode untrusted`
returned `API error 429 — Subscription quota exhausted`, window resetting at
`2026-12-15T04:01:12Z` (2026-12-15 01:01 BRT). No Muse response exists for this round,
so nothing here is attributed to Muse. The request packet is kept at
`docs/reviews/2026-12-14_muse_round3_overflow_crosscheck_request.md` for the next window.

## Round 3a — Codex FAIL (2 confirmed documentation defects)

| ID | Finding | Fix applied |
|---|---|---|
| F01 | `TESTNET_DEPLOYMENT.md` claimed the success path was covered by `compiled_guard_wasm_integration_against_pinned_blend_wasm`, but that test only required a rejection plus unchanged positions; a WASM-only regression rejecting every fill would have passed. | The compiled-WASM test now also requires `Ok` with broad bounds (`fill_percent=100`), a real collateral change and equality with `pool.get_positions` (`contracts/fill-guard/src/lib.rs`, integration test tail). |
| F02 | `README.md` listed `cargo test` before `stellar contract build`, but the suite `include_bytes!` the WASM under `target/`, so a clean checkout fails. | README now runs `stellar contract build` first and states the reason. |

## Round 3b — Codex PASS (exact candidate)

Verdict: **PASS**, no blocking defect. F01 and F02 closed; the `i128` overflow test,
the 15/15 mutation result, the 7/7 fingerprint and the 6,664-byte / `sha256=998dc91b…`
WASM match to the deployment record were all held.

Confirmed by the reviewer: F01 (`lib.rs:927–985`), F02 (`README.md:45–49`), overflow
(`lib.rs:887–924`), mutation (15/15 including `M14`/`M15`), fingerprint 7/7.

## Open nonblocking note (not applied — would invalidate this exact PASS)

**N01 — liability bound precision at `block_dif` 400/401.** The matrix test accepts
`liability in [0, 2_000_0000000]` and only asserts `is_ok()`, while the cross-check doc
states the liability delta is exactly zero there. A tight `{min: 0, max: 0}` bound for
those two rows is the smallest tightening; it is deferred to the next reviewed candidate.

Other nonblocking observations from round 3a, all held as documentation nuance only:
`contractimport!` does not verify the fixture SHA at build time (the pin is documented),
`mutation_check.py` restores once in `finally` rather than after every mutant, and `M12`
is also killed by the new overflow test (harmless: other tests kill it independently).

## Limits

Static review plus local hash verification by the requester. The reviewer did not
re-run build, tests or mutations and did not query the Testnet. This PASS covers
technical correctness, tests and documentation of the guard; it asserts no contest
result, prize eligibility, novelty or production readiness.
