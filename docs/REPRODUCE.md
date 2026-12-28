# Reproduce and verify

[Project overview](../README.md) · [Results](RESULTS.md) · [Keeper integration](../keeper_bot/README.md)

All command paths below are relative to the repository root unless stated otherwise.
Start in a disposable environment without credentials. Do not broadcast or deploy to verify the claims.
The public repository has no Actions workflow; the cited CI checks were run on the reviewed
source candidate before publication. See [release integrity](PUSH_SET.md).

## Prerequisites

- Rust 1.100.1 with target `wasm32v1-none`, Stellar CLI 30.0.1.
- Cargo's dependency cache (first build needs network; subsequent tests can be offline).
- Python 3 for CLI, mutation, and census tests.
- Node 22.12 to 24 and npm >= 11.10 for the keeper integration; Node 26 is not supported by its native sqlite module.

```bash
rustup toolchain install 1.100.1 -t wasm32v1-none -c rustfmt -c clippy
export RUSTUP_TOOLCHAIN=1.100.1
sha256sum --strict -c docs/push_set.sha256
sha256sum --strict -c docs/rebuild_set.sha256
```

On a brand-new machine run `stellar contract build && cargo test --workspace` once without
`--offline` to populate the dependencies. First builds and mutation runs may take several minutes.

## Build and verify locally

Pinned inputs actually used for the deployed artifact:

| Component | Version / hash |
|---|---|
| `soroban-sdk` | `29.0.1` (`Cargo.lock`) |
| `stellar` CLI | `30.0.1` |
| `rustc` / `cargo` | `1.100.1` |
| `rustfmt` / `clippy` | `1.11.0-stable` / `0.1.100` |
| Build target | `wasm32v1-none` (release profile in `Cargo.toml`: `opt-level="z"`, `overflow-checks=true`, `lto=true`, `strip="symbols"`) |
| Deployed WASM | `6,664` bytes, `sha256=998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd` |
| Pinned Blend pool fixture | `contracts/fill-guard/wasm/pool_v2.0.0.wasm`, `sha256=a41fc53d6753b6c04eb15b021c55052366a4c8e0e21bc72700f461264ec1350e` (official `blend-capital/blend-contracts-v2` release `v2.0.0_pool_cli22.0.1`) |
| Pinned Blend backstop fixture | `contracts/fill-guard/wasm/backstop_v2.0.0.wasm`, `sha256=c1f4502a757e25c611f5a159bc1ab0eef64085adac6c68123dca66e87faffbc2` (same release) |

```bash
stellar contract build                      # must run first: the suite include_bytes! the built WASM
cargo test --workspace --offline            # 19/19 tests, offline
cargo test --workspace --offline executed_guard_vs_unguarded -- --nocapture   # executed Impact table
python3 scripts/mutation_check.py           # 19 mutants, per-mutant log in docs/
PYTHONPATH=. python3 -m unittest fillguard_cli/test_fillguard.py -v  # 20/20 CLI tests
cargo fmt --all -- --check                  # style gate (rustfmt 1.11.0-stable)
cargo clippy --workspace --all-targets --offline -- -D warnings   # 0 warnings
```

The fixtures under `contracts/fill-guard/wasm/` are the upstream Blend V2 release
artifacts the tests import; the guard never deploys them. `scripts/mutation_check.py`
applies one exact-string mutant at a time, runs the offline suite, restores the source
and verifies its SHA-256. In the `block_dif` boundary matrix the `400`/`401` rows use a
`[0, 0]` liability bound, because upstream sets `bid_modifier = 0` there; the test also
re-reads `pool.get_positions` directly to confirm the pool moved zero liability.

After the build:

```bash
sha256sum target/wasm32v1-none/release/blend_fill_guard.wasm
```

Expected digest is the 6,664-byte release listed above. To independently compare the deployed
WASM while the Testnet instance exists, fetch it read-only and compare the bytes:

```bash
(
  set -e
  FETCHED="$(mktemp)"
  trap 'rm -f "$FETCHED"' EXIT
  stellar contract fetch --id CCEP4QHTXW6VVREPGVTNJDQXMUIHPCYLIUAXOTW4GWB5V6B3DMPRGJYJ \
    --network testnet > "$FETCHED"
  printf '%s  %s\n' 998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd "$FETCHED" | sha256sum --strict -c -
  cmp target/wasm32v1-none/release/blend_fill_guard.wasm "$FETCHED"
)
```

The expected SHA-256 is `998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd`.
This is a reproduction command, not a new network measurement. See the [Stellar CLI manual](https://developers.stellar.org/docs/tools/cli/stellar-cli#stellar-contract-fetch) and [Testnet deployment record](testnet/redeploy-20261226T022757Z.I8sgur.md); Testnet can reset.

## Testnet read-only simulation

Expected read-only rejection from the deployed Testnet contract (simulation only, no fee, no state change;
it only needs a funded Testnet public `G...` address — no private key):

```bash
stellar contract invoke --id CCEP4QHTXW6VVREPGVTNJDQXMUIHPCYLIUAXOTW4GWB5V6B3DMPRGJYJ \
  --network testnet --source-account GB6B6N65VVXOJ357SS6U2ANTOQLLCFNROWP4LFMAI6L5ZR2UUWAUV3BQ \
  --send=no -- guarded_fill \
  --operator GB6B6N65VVXOJ357SS6U2ANTOQLLCFNROWP4LFMAI6L5ZR2UUWAUV3BQ \
  --envelope '{"pool":"CD2LY3LOQGQV6MEVGFT67JTNOOKE2SNLZTYRARFGRZG2XWE5QTLWTXUV",
  "borrower":"GDFUIBKXEEJ2XY5NUUOHUY5O4GUP4YLZG3G6DTUWMLZPM4HKHHDL35AP",
  "expected_auction_block":6445738,"max_ledger":6445920,"fill_percent":0,
  "collateral_bounds":{"0":{"min":"1","max":"1000"}},"liability_bounds":{}}'
# Expected exit 1: ❌ error: transaction simulation failed: HostError: Error(Contract, #1)  (InvalidPercent)
```

Replace the public source account with a funded Testnet public address if needed. The guard checks `fill_percent` before expiry or the auction, so it rejects before it ever
calls the pool and the pool address does not have to be live for this check. Under `--send=no`
the simulation runs in recording-auth mode, so `--source-account` need not match `--operator`.
The historical `--send=no` rejection results (`Error(Contract, #1)` and `#2`) and the reproduction
requirements are summarized in [TESTNET_DEPLOYMENT.md](../TESTNET_DEPLOYMENT.md) §Reproduce read-only rejection. Raw
terminal transcripts for the historical runs are not preserved in this repository.

## Keeper integration (worked example)

A keeper derives the envelope from the fill it is about to submit, then passes a tolerance
instead of a point estimate. The bundled CLI (`fillguard_cli/fillguard.py`, stdlib only) does
exactly this:

```bash
# bounds = simulated share deltas, widened by 200 bps of tolerance
PYTHONPATH=. python3 fillguard_cli/fillguard.py build-envelope \
  --pool "<C...blend-pool>" --borrower "<G...borrower>" \
  --auction-block "<auction block>" --max-ledger "<current ledger + 200>" \
  --fill-percent 50 --collateral 0:2500000000 --liability 1:1500000000 \
  --tolerance-bps 200 --out envelope.json

# simulate first: send defaults to --send=no (no broadcast, no fee)
PYTHONPATH=. python3 fillguard_cli/fillguard.py send \
  --source "<G...operator>" --operator "<G...operator>" \
  --envelope-file envelope.json
```

The CLI defaults to simulation. Broadcasting is explicit and requires an authorized Testnet identity; see `fillguard_cli/fillguard.py --help`. Never use real funds or mainnet for this demonstration.

## Calling the deployed contract

Simulation only (`--send=no`); a rejected envelope exits non-zero by design, and the
guard error code is the contract's own `GuardError`.

```bash
stellar contract invoke \
  --id CCEP4QHTXW6VVREPGVTNJDQXMUIHPCYLIUAXOTW4GWB5V6B3DMPRGJYJ \
  --network testnet --source-account "<your-identity>" --send=no -- \
  guarded_fill \
  --operator "<G...operator-address>" \
  --envelope '{"pool":"<C...blend-pool>","borrower":"<G...borrower>",
   "expected_auction_block":123,"max_ledger":456789,
   "fill_percent":100,
   "collateral_bounds":{"0":{"min":"1","max":"1000"}},
   "liability_bounds":{"0":{"min":"0","max":"1000"}}}'
```

`i128` bound values are passed as decimal strings; map keys are the reserve index as a
string. Against a real Blend V2 pool the call either lands inside the bounds or reverts
with `CollateralDeltaOutOfBounds`/`LiabilityDeltaOutOfBounds`/`SupplyModified`.

The historical read-only rejection results (`Error(Contract, #1)` `InvalidPercent` and
`Error(Contract, #2)` `ExpiredEnvelope`), the fresh-replay requirements and the deployed
WASM hash comparison are documented in [`TESTNET_DEPLOYMENT.md`](../TESTNET_DEPLOYMENT.md).
Raw terminal transcripts for those runs, including the `stellar contract fetch` comparison
output, are not preserved in this repository; the deployed and local artifact hashes are
recorded instead.

## Keeper integration and additional tests

```bash
(cd keeper_bot && npm ci --ignore-scripts && npm run audit:prod && npx tsc --noEmit && npx jest)
bash keeper_bot/scripts/apply_patch.sh "/tmp/fillguard-bot-$(date +%s)"
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_blend_auction_census -v
```

The bot target directory must not exist; the patch runner installs the bot lockfile and rebuilds
the pinned native SQLite module (third-party build code). Use a throwaway environment.
The census tests use synthetic RPC responses and make no network calls.
See [operator reference](../keeper_bot/OPERATOR_REFERENCE.md) and [verification records](VERIFICATION_2026-12-18.md).
