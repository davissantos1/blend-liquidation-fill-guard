# Blend Liquidation Fill Guard

Atomic Soroban execution-protection contract for **Blend V2** user liquidation auctions on Stellar.

## Problem

In Blend V2 (`blend-capital/blend-contracts-v2`, `pool/src/auctions/auction.rs`), `fill()` accepts only `percent_filled` (`1..=100`) without `expected_auction_block`, minimum collateral delta, or maximum liability delta. If a competing operator partially fills an active auction before a simulated transaction lands, the unchanged transaction still succeeds against the shrunken remaining auction—delivering materially different collateral and liability inventory.

## On-Chain Invariant

`BlendLiquidationFillGuard::guarded_fill(operator, envelope)` executes inside a single atomic Soroban invocation:

1. Requires `operator.require_auth()` (propagating into nested `pool.submit`).
2. Enforces `1 <= fill_percent <= 100` and `ledger.sequence() <= max_ledger`.
3. Verifies `pool.get_auction(0, borrower).block == expected_auction_block`.
4. Snapshots `before = pool.get_positions(operator)`, invokes `after = pool.submit(operator, operator, operator, [FillUserLiquidationAuction])`.
5. Enforces for **every reserve `r`** (including unspecified reserves with implicit `[0, 0]` bounds):
   - `min_C[r] <= collateral_after[r] - collateral_before[r] <= max_C[r]` (at least one positive minimum collateral bound)
   - `min_L[r] <= liabilities_after[r] - liabilities_before[r] <= max_L[r]`
   - `supply_after[r] == supply_before[r]`
6. Any violation panics with a typed `GuardError`, reverting the entire transaction atomically.

## Live Stellar Testnet Deployment

- **Contract ID:** `CA4V2WKTDEFE2DDBN67VTEO2DBLLCXMPPZPY4KR7QRGNOC4JIEHFXUFD`
- **Stellar Lab:** https://lab.stellar.org/r/testnet/contract/CA4V2WKTDEFE2DDBN67VTEO2DBLLCXMPPZPY4KR7QRGNOC4JIEHFXUFD
- **WASM Upload TX:** https://stellar.expert/explorer/testnet/tx/a8266e036049ba90dcde266a783ee02904627aa68cfe9778215f3779d3c4079a
- **Deploy TX:** https://stellar.expert/explorer/testnet/tx/2a4be54ad4c142466092072233083937079c319136fdf6ed828f4041c5588609
- Full deployment & N3 verification record: [`TESTNET_DEPLOYMENT.md`](TESTNET_DEPLOYMENT.md).

## Build, test and reproduce

Pinned inputs actually used for the deployed artifact:

| Component | Version / hash |
|---|---|
| `soroban-sdk` | `29.0.1` (`Cargo.lock`) |
| `stellar` CLI | `30.0.1` |
| `rustc` / `cargo` | `1.100.1` |
| `rustfmt` / `clippy` | `1.11.0-stable` / `0.1.100` |
| Build target | `wasm32v1-none` (release profile in `Cargo.toml`: `opt-level="z"`, `overflow-checks=true`, `lto=true`, `strip="symbols"`) |
| Deployed WASM | `6,664` bytes, `sha256=998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd` |
| Pinned Blend pool fixture | `wasm/pool_v2.0.0.wasm`, `sha256=a41fc53d6753b6c04eb15b021c55052366a4c8e0e21bc72700f461264ec1350e` (official `blend-capital/blend-contracts-v2` release `v2.0.0_pool_cli22.0.1`) |
| Pinned Blend backstop fixture | `wasm/backstop_v2.0.0.wasm`, `sha256=c1f4502a757e25c611f5a159bc1ab0eef64085adac6c68123dca66e87faffbc2` (same release) |

```bash
stellar contract build                      # must run first: the suite include_bytes! the built WASM
cargo test --workspace --offline            # 12/12 tests, offline
python3 scripts/mutation_check.py           # 15 mutants, per-mutant log in docs/
cargo fmt --all -- --check                  # style gate (rustfmt 1.11.0-stable)
cargo clippy --workspace --all-targets --offline   # 0 warnings on the reviewed tree
```

The fixtures under `contracts/fill-guard/wasm/` are the upstream Blend V2 release
artifacts the tests import; the guard never deploys them. `scripts/mutation_check.py`
applies one exact-string mutant at a time, runs the offline suite, restores the source
and verifies its SHA-256. In the `block_dif` boundary matrix the `400`/`401` rows use a
`[0, 0]` liability bound, because upstream sets `bid_modifier = 0` there; the test also
re-reads `pool.get_positions` directly to confirm the pool moved zero liability.

## Calling the deployed contract

Simulation only (`--send=no`); a rejected envelope exits non-zero by design, and the
guard error code is the contract's own `GuardError`.

```bash
stellar contract invoke \
  --id CA4V2WKTDEFE2DDBN67VTEO2DBLLCXMPPZPY4KR7QRGNOC4JIEHFXUFD \
  --network testnet --source-account <your-identity> --send=no -- \
  guarded_fill \
  --operator <G...operator-address> \
  --envelope '{"pool":"<C...blend-pool>","borrower":"<G...borrower>",
   "expected_auction_block":123,"max_ledger":456789,
   "fill_percent":100,
   "collateral_bounds":{"0":{"min":"1","max":"1000"}},
   "liability_bounds":{"0":{"min":"0","max":"1000"}}}'
```

`i128` bound values are passed as decimal strings; map keys are the reserve index as a
string. Against a real Blend V2 pool the call either lands inside the bounds or reverts
with `CollateralDeltaOutOfBounds`/`LiabilityDeltaOutOfBounds`/`SupplyModified`.

Full transcripts of the two live rejections (`Error(Contract, #1)`
`InvalidPercent` and `Error(Contract, #2)` `ExpiredEnvelope`), plus the
fetch-and-compare of the deployed WASM, are in
[`TESTNET_DEPLOYMENT.md`](TESTNET_DEPLOYMENT.md).

Built during the **Stellar Hacks: Full Orbit** submission window (`2026-12-14 16:00 UTC` – `2026-12-29 20:00 UTC`).
