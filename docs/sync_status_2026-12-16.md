# Local candidate and public repository status

## Public baseline

The public repository
[`davissantos1/blend-liquidation-fill-guard`](https://github.com/davissantos1/blend-liquidation-fill-guard)
is recorded at commit `b79f77c908f8a807f74154378c706233d31063d2`. Its contract source has
SHA-256 `1747530bb3dea2a5643c40a052181a5b783d80f0963b0e61cde85c58b6a6c17a`, with 12 Rust
tests and 15 mutation cases in that snapshot.

## Current local candidate

The local tree has 19 Rust tests, 19/19 mutants killed, and 20 CLI tests. The contract
source additions are confined to tests. The CLI includes stricter validation for canonical
integers, numeric bounds, duplicate JSON/reserve keys, and required envelope fields.

The release WASM is 6,664 bytes with SHA-256
`998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd`, matching the
deployed artifact byte for byte. No contract redeployment is needed for the current
test-only changes.

## Local files and verification

The file list and hashes to synchronize are in [`PUSH_SET.md`](PUSH_SET.md) and
[`push_set.sha256`](push_set.sha256). The current command evidence is in
[`VERIFICATION_2026-12-18.md`](VERIFICATION_2026-12-18.md). The public repository has not
yet been updated with this local candidate.

The exact candidate hash list used for local verification is retained locally; it is
intentionally excluded from the public sync set.

## Owner step

Apply the documented file set to the public repository and verify the copied manifest
before committing or pushing. Then confirm the exact public commit and green remote checks
before using the updated repository in the competition submission.
