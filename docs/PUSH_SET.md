# Public repository synchronization set

The public repository is recorded at
[`davissantos1/blend-liquidation-fill-guard`](https://github.com/davissantos1/blend-liquidation-fill-guard),
baseline commit `b79f77c908f8a807f74154378c706233d31063d2`. The manifest
[`push_set.sha256`](push_set.sha256) covers the files below. It does not hash itself.
This is the **proposed** push set: 61 hashed files plus the manifest (20 contract/CLI/evidence/judge files, 7 files of the read-only mainnet auction census (script, test, guide and the 2026-12-23 results), and 15 files of the `keeper_bot/` auctioneer-bot integration, and 19 files for the Testnet runs: records, scripts, their offline tests and the Testnet-only test contracts). It is not the state of the public repository, which is still at the baseline above until the owner publishes. Regenerate the manifest after any change to these files and before publishing. The candidate hash list is retained locally and excluded from the public package.

## Copy and verify

Run from the candidate project root, in Bash. Set `CLONE` to the owner's clone of the public
repository. The preflight stops before any write unless `CLONE` is a separate, clean clone of
the public repository at the recorded baseline.

```bash
set -euo pipefail
SRC="$(pwd -P)"
CLONE=/path/to/owner/clone
BASELINE=b79f77c908f8a807f74154378c706233d31063d2

# Preflight (read-only): fail before any write if CLONE is not the expected public clone
test -f "$SRC/docs/push_set.sha256"
CLONE_TOP="$(git -C "$CLONE" rev-parse --show-toplevel)"
test "$CLONE_TOP" = "$(cd "$CLONE" && pwd -P)"
test "$CLONE_TOP" != "$(git -C "$SRC" rev-parse --show-toplevel)"
git -C "$CLONE" remote get-url origin | grep -Eqx '(https://github\.com/|git@github\.com:|ssh://git@github\.com/)davissantos1/blend-liquidation-fill-guard(\.git)?'
test "$(git -C "$CLONE" rev-parse HEAD)" = "$BASELINE"
test -z "$(git -C "$CLONE" status --porcelain)"

sha256sum --strict -c docs/push_set.sha256

while IFS= read -r f; do
  install -D -m 0644 "$SRC/$f" "$CLONE/$f"
done <<'EOF'
contracts/fill-guard/src/lib.rs
fillguard_cli/fillguard.py
fillguard_cli/test_fillguard.py
README.md
SUBMISSION.md
TESTNET_DEPLOYMENT.md
docs/mutation_report_2026-12-14.md
docs/mutation_run_log.md
docs/DEMO_SCRIPT.md
docs/DEMO.html
docs/sync_status_2026-12-16.md
docs/EVIDENCE.md
docs/DORAHACKS_FORM.md
docs/PUSH_SET.md
docs/VERIFICATION_2026-12-18.md
docs/JUDGES_BRIEF.md
docs/VIDEO_SCRIPT.md
docs/blend_source_crosscheck_2026-12-14.md
docs/MAINNET_CENSUS.md
docs/census_2026-12-23.md
docs/census_2026-12-23.json
docs/census_2026-12-23_v2_1.md
docs/census_2026-12-23_v2_1.json
docs/rebuild_set.sha256
scripts/blend_auction_census.py
tests/test_blend_auction_census.py
keeper_bot/.gitignore
keeper_bot/.npmrc
keeper_bot/README.md
keeper_bot/DEMO_TESTNET.md
keeper_bot/package.json
keeper_bot/package-lock.json
keeper_bot/tsconfig.json
keeper_bot/jest.config.cjs
keeper_bot/src/fill_guard.ts
keeper_bot/test/fill_guard.test.ts
keeper_bot/test/runtime_deps.test.ts
keeper_bot/test/tolerance_parity.json
keeper_bot/test/esm-to-cjs-transformer.cjs
keeper_bot/patches/auctioneer-bot-717bd62.patch
contracts/testnet-doubles/.gitignore
contracts/testnet-doubles/.cargo/audit.toml
contracts/testnet-doubles/Cargo.toml
contracts/testnet-doubles/Cargo.lock
contracts/testnet-doubles/test-oracle/Cargo.toml
contracts/testnet-doubles/test-oracle/src/lib.rs
contracts/testnet-doubles/test-backstop/Cargo.toml
contracts/testnet-doubles/test-backstop/src/lib.rs
contracts/testnet-doubles/test-filler/Cargo.toml
contracts/testnet-doubles/test-filler/src/lib.rs
scripts/testnet_lib.sh
scripts/testnet_redeploy.sh
scripts/testnet_seed_demo.sh
scripts/testnet_rpc.py
tests/test_testnet_redeploy.py
tests/test_testnet_seed_demo.py
docs/testnet/demo-20261226T0247Z.md
docs/testnet/redeploy-20261226T022757Z.I8sgur.md
docs/testnet/seed-20261226T022825Z.TW5fp3.md
EOF
install -D -m 0755 "$SRC/scripts/mutation_check.py" "$CLONE/scripts/mutation_check.py"
install -D -m 0755 "$SRC/keeper_bot/scripts/apply_patch.sh" "$CLONE/keeper_bot/scripts/apply_patch.sh"
install -D -m 0644 "$SRC/docs/push_set.sha256" "$CLONE/docs/push_set.sha256"

cd "$CLONE"
sha256sum --strict -c "$SRC/docs/push_set.sha256"
# the two scripts must keep their executable mode (also 100755 in the candidate's git index)
test -x scripts/mutation_check.py && test -x keeper_bot/scripts/apply_patch.sh || exit 1
stellar contract build
cargo test --workspace --offline
PYTHONPATH=. python3 -m unittest fillguard_cli.test_fillguard -v
# census tests use a synthetic RPC and make no network calls
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_blend_auction_census -v
# Node 22.12 to 24 (better-sqlite3 has no Node 26 support) and npm >= 11.10 (so keeper_bot/.npmrc min-release-age applies; CI pins npm 11.21.3)
npm --version
(cd keeper_bot && npm ci --ignore-scripts && npm run audit:prod && npx tsc --noEmit && npx jest)
# apply_patch.sh refuses any existing directory, even an empty one: give it a new path
bash keeper_bot/scripts/apply_patch.sh "/tmp/auctioneer-bot-check-$(date +%s)"
```

The copy list above plus `scripts/mutation_check.py` and `keeper_bot/scripts/apply_patch.sh` must match the manifest exactly.
The owner should inspect the resulting diff, run the project checks, then commit and push
through the normal repository process. Confirm green remote checks for that commit before
using its URL in the final competition submission.

## Remove old public records (owner decision, 2026-12-23)

The owner decided to remove 15 files that are public at the baseline and are not part of the
package: `docs/mutation_run_log_2026-12-14.md` (replaced by `docs/mutation_run_log.md`) and the
14 internal review records under `docs/reviews/`. None of the 61 files links to them. Run these
two blocks in the same Bash session, after the copy above succeeded, one at a time.

**Block 1, check and dry run.** It changes nothing.

```bash
set -euo pipefail
REMOVE=(
  docs/mutation_run_log_2026-12-14.md
  docs/reviews/2026-12-14_codex_n3_pass.md
  docs/reviews/2026-12-14_codex_round3_overflow_crosscheck.md
  docs/reviews/2026-12-14_muse_pass.md
  docs/reviews/2026-12-14_muse_review_request.md
  docs/reviews/2026-12-14_muse_round2_docs_harness.md
  docs/reviews/2026-12-14_muse_round2b_fixes.md
  docs/reviews/2026-12-14_muse_round3_fingerprint.txt
  docs/reviews/2026-12-14_muse_round3_overflow_crosscheck_request.md
  docs/reviews/2026-12-15_muse_round4_fingerprint.txt
  docs/reviews/2026-12-15_muse_round4_n01_request.md
  docs/reviews/2026-12-15_muse_round4_n01_review.md
  docs/reviews/2026-12-15_muse_round5_fingerprint.txt
  docs/reviews/2026-12-15_muse_round5_request.md
  docs/reviews/2026-12-15_muse_round5_review.md
)
git -C "$CLONE" ls-files --error-unmatch -- "${REMOVE[@]}" >/dev/null
# nothing else is under docs/reviews/ and the old log
diff <(printf '%s\n' "${REMOVE[@]}" | sort) \
     <(git -C "$CLONE" ls-files -- docs/reviews docs/mutation_run_log_2026-12-14.md | sort)
git -C "$CLONE" rm --dry-run -- "${REMOVE[@]}"
```

**Stop here.** Read the dry-run list. Paste block 2 only if the owner confirms it. Block 2
checks the clone again and asks for a typed confirmation before it removes anything.

```bash
set -euo pipefail
test "${#REMOVE[@]}" -eq 15
test "$(git -C "$CLONE" rev-parse --show-toplevel)" = "$(cd "$CLONE" && pwd -P)"
test "$(git -C "$CLONE" rev-parse --show-toplevel)" != "$(git -C "$SRC" rev-parse --show-toplevel)"
git -C "$CLONE" remote get-url origin | grep -Eqx '(https://github\.com/|git@github\.com:|ssh://git@github\.com/)davissantos1/blend-liquidation-fill-guard(\.git)?'
test "$(git -C "$CLONE" rev-parse HEAD)" = "$BASELINE"
diff <(printf '%s\n' "${REMOVE[@]}" | sort) \
     <(git -C "$CLONE" ls-files -- docs/reviews docs/mutation_run_log_2026-12-14.md | sort)
read -r -p "Type REMOVE 15 to remove these files from $CLONE: " answer
test "$answer" = "REMOVE 15"
git -C "$CLONE" rm -q -- "${REMOVE[@]}"
for f in "${REMOVE[@]}"; do test ! -e "$CLONE/$f"; done
(cd "$CLONE" && sha256sum --strict -c "$SRC/docs/push_set.sha256" >/dev/null)
```

`git rm` only drops the files from the next commit. The old content stays in the public
repository's Git history, and in any fork, pull request or cache that already holds it. Rewriting
history is not proposed. The owner reviews the whole diff, commits and pushes; nothing here pushes.

## Candidate contents

The contract source change is test-only. CLI changes add strict parsing and input
validation; they do not alter the deployed WASM. The current evidence records 19 Rust
tests, 19/19 mutants killed, and 20 CLI tests. The built contract remains 6,664 bytes and
byte-identical to the deployed Testnet artifact.

The set includes judge-facing documentation and reproducible verification records. It
excludes local-only notes and logs, and the historical terminal transcript. The demo
script is a storyboard only; no video is included. `docs/DEMO.html` is a static,
self-contained executed replay page (no scripts or external assets). The census script
is read-only (HTTPS `getEvents`/`getNetwork` only, no signing); its tests use a synthetic
RPC. The 2026-12-23 results (`docs/census_2026-12-23*.json` and `.md`) are the owner's run, cited as a
known limit, not as evidence of contention.
`docs/blend_source_crosscheck_2026-12-14.md` is already public at the baseline; the set
carries its corrected wording (no internal review metadata on a judge-linked page).

## Rebuild file hashes (for `stellar contract build` and `cargo test`)

The following files are required to rebuild the WASM and run the test suite and are already
public at the baseline, so the copy step does not touch them. Their hashes are recorded here and
in `docs/rebuild_set.sha256`, which is part of the package; from the project root run
`sha256sum -c docs/rebuild_set.sha256`.

| File | SHA-256 |
|---|---|
| Cargo.toml | `ea99630f1fdc59b99987f8c04cdc41c2a7c4216106f4ded4ea0524aeb8d69e76` |
| Cargo.lock | `ddd3c255ac9ba558dc72a25c750787c7f58299c0066d8cf228ddb43065a836a9` |
| contracts/fill-guard/Cargo.toml | `bf0566f92a508ab29683c274d17cab663720d9e6d73a15f8183d82440de02231` |
| contracts/fill-guard/wasm/pool_v2.0.0.wasm | `a41fc53d6753b6c04eb15b021c55052366a4c8e0e21bc72700f461264ec1350e` |
| contracts/fill-guard/wasm/backstop_v2.0.0.wasm | `c1f4502a757e25c611f5a159bc1ab0eef64085adac6c68123dca66e87faffbc2` |
| fillguard_cli/__init__.py | `e787288e2270caa913e8df0e94125f4e29d2c24746870025743e34ae7fc6cf10` |
| LICENSE | `42a9e8ab5828fcc21b96564c795237fd295b1733915ee1629a0aacdc9b5e73ea` |

These hashes match the pinned fixtures referenced in `README.md` (pool/backstop WASM)
and the release profile in `Cargo.toml` (`opt-level="z"`, `overflow-checks=true`,
`lto=true`, `strip="symbols"`). The `soroban-sdk` version is pinned to `29.0.1` in
`Cargo.lock`.

## Submission facts to confirm

Owner-only DoraHacks fields include identity, team, eligibility, tax, and prize track.
The form text is in [`DORAHACKS_FORM.md`](DORAHACKS_FORM.md). Confirm those fields and
the deadline in the live competition page before submitting. Do not describe local files
as already public; synchronize and verify the repository first.
