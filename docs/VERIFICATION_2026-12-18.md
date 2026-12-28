# Local verification record — 2026-12-18

This record applies to the current local candidate. The public repository baseline has not
been synchronized with this candidate. Commands were run from the project root.

## Contract tests

Command: `cargo fmt --all -- --check && CARGO_NET_OFFLINE=true cargo test --workspace --offline`

Result: formatting check passed; **19 passed, 0 failed**. The suite includes the compiled
WASM integration against the pinned Blend pool, executed guarded-versus-unguarded replay,
auction-block rollback, multi-reserve dust, and exact event XDR assertion.

## Lint

Command: `cargo clippy --workspace --all-targets --offline -- -D warnings`

Result: exit 0; no warnings.

## CLI tests

Command: `PYTHONPATH=. python3 -m unittest fillguard_cli.test_fillguard -v`

Result: **20 tests passed**. Five regression tests cover defects found while hardening the
tolerance helper: the upside-friendly collateral ceiling collapsed to a tight
`expected + margin` cap once `expected >= 10^18` (rejecting better fills), an
`expected` above the signed i128 maximum was not rejected, and near the i128 maximum the
symmetric/liability branches could emit an unrepresentable bound. `apply_bps_tolerance`
now rejects `expected > I128_MAX`, keeps the ceiling open (`I128_MAX`) at/above the open
bound, and clamps every branch to `I128_MAX`; `build_stellar_invoke_cmd` also rejects any
`send` value other than `"no"`/`"yes"`. A follow-up pass tightened the ceiling rule to
open to `I128_MAX` whenever `OPEN_UPPER_BOUND` would no longer leave 200x Dutch-auction
headroom (`expected * 200 > OPEN_UPPER_BOUND`), covering the boundary just below `10^18`. These are CLI-only changes: the contract source,
19 Rust tests, 19 mutants and 6,664-byte WASM artifact are unchanged.

## Mutation testing

Command: `python3 scripts/mutation_check.py`

Result: **19/19 mutants killed**. The harness restored the source and verified SHA-256
`c34ebace9cd931d1389e8c9bf19b817dc0274c3c5b9d871a299ba77890bcdd1b` after the run, including
the named kill for mutant M01 by `inv1_negative_missing_operator_auth_is_rejected`. The
per-mutant result and failing test names are in
[`mutation_run_log.md`](mutation_run_log.md).

## Release artifact

Command: `stellar contract build && sha256sum target/wasm32v1-none/release/blend_fill_guard.wasm`

Result: build completed; **6,664 bytes**; SHA-256
`998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd`, byte-identical to
the deployed Testnet WASM.

## Security scans

Targeted Semgrep scan of contract source, CLI source/tests, and project scripts: exit 0,
no findings. Targeted Gitleaks scans of those source, CLI, and script paths: no findings.
A full generated-documentation scan also flags two generic-key patterns in generated
`target/doc/libc/sidebar-items.js`; those are generated build output and are outside the
scoped source scan. No dependency advisory audit is claimed: the local Cargo advisory
database was unavailable, and refreshing it would require a Git/network fetch.

## Manifest, rebuild hashes and copy simulation

The push manifest covers 16 project files plus itself. The documented copy list covers the
same 16 files, including the executable mutation harness. `docs/push_set.sha256` verified
16/16 OK, and `docs/rebuild_set.sha256` verified 7/7 OK for the unchanged rebuild inputs.
A clean-directory copy simulation installed the 16 synced files (including
`scripts/mutation_check.py`), the two hash lists and the seven unchanged rebuild inputs, then
re-verified `docs/push_set.sha256` (16/16 OK) and `docs/rebuild_set.sha256` (7/7 OK).

## Evidence limitations

Raw terminal transcripts for the earlier Testnet read-only rejection runs (`#1`, `#2`,
`#5`) and the `stellar contract fetch` WASM comparison are not preserved in this
repository; the documents record their result summaries and artifact hashes instead. No
command output is invented here.

## Static demo page

`docs/DEMO.html` is a self-contained single page (inline CSS only): no `<script>`, `<img>`,
`<iframe>`, `<link>` or CSS `url()`/`@import`; the only links are public Testnet explorer
pages. A local check confirmed it carries the executed replay numbers from the test output
(`+35.84` / `+32.0`, `+110.0` / `+100.0`, `-67.4%` / `-68.0%`, `Error(Contract, #5)`), the
three live transaction hashes, the Testnet contract ID and the offline verify commands, and
labels the replay as an executed test-VM result rather than an on-chain transaction.

## Formal quality gate scope

These results document local code and package checks. They do not constitute a formal
third-party security audit or a remote CI result. The package still needs independent
third-party review and a remote CI run. No external submission or publication is recorded
here.
