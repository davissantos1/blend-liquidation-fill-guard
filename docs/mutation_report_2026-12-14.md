# Mutation testing report

## Current result (2026-12-18)

The current local candidate has 19 Rust contract tests and 19 targeted source mutants.
All 19 mutants were killed by the offline suite. The harness applies one exact source
replacement at a time, runs the suite, restores the original file and verifies its SHA-256.
The current source hash after restoration is recorded in
`docs/mutation_run_log.md`.

The mutations exercise authorization, fill percentage and ledger validation, auction-block
matching, request type, lower and upper delta bounds, absent-reserve checks, supply-map
validation, bound ordering, checked arithmetic, liability-bound validation, and successful
event publication.

Run from this project root:

```bash
python3 scripts/mutation_check.py
```

Each mutant must cause at least one named test to fail. A surviving mutant or a failed
source restoration makes the command fail.

## Scope and limits

Mutation testing checks whether this test suite detects the listed changes; it does not
prove the mutation set is exhaustive, establish correctness for every pool state, or replace
an independent security audit. The synthetic pool fixture is used only to reach the
unrepresentable `i128` delta branch. Integration tests also exercise the pinned Blend V2
pool WASM fixture.

The deployed contract WASM is 6,664 bytes with SHA-256
`998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd`. The latest
contract-source changes are tests; the deployed artifact remains byte-identical. Exact
per-mutant results are in `docs/mutation_run_log.md`.
