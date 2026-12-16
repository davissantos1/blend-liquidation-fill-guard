# DoraHacks submission draft — Blend Liquidation Fill Guard

Status: local draft. Nothing here was submitted, published or announced. Every claim
points to an artifact in this repository; anything unproven is listed under
"Limits and unproven claims".

## Title

Blend Liquidation Fill Guard — atomic execution protection for Blend V2 liquidation fills

## One-liner

A Soroban contract that wraps a Blend V2 user liquidation fill in an atomic
pre/post-condition envelope: it enforces exact per-reserve collateral/liability delta
bounds (stopping competing partial fills from silently shrinking what lands), verifies
`expected_auction_block` (stopping replaced auctions), and keeps non-collateral supply
unchanged.

## Problem (verified in upstream source)

In `blend-capital/blend-contracts-v2` (`pool/src/auctions/auction.rs`), `fill()` takes only
`percent_filled` (`1..=100`). It has no `expected_auction_block`, no minimum collateral
delta and no maximum liability delta. An operator who simulates a fill and then broadcasts
can therefore land a transaction on an auction another operator already shrank, accepting
the remaining auction at a materially different collateral/liability mix. Nothing in the
protocol reverts that.

## What the contract does

`BlendLiquidationFillGuard::guarded_fill(operator, envelope)` executes inside one atomic
Soroban invocation (`README.md` §On-Chain Invariant):

1. `operator.require_auth()`, propagated into the nested `pool.submit`.
2. `1 <= fill_percent <= 100` and `ledger.sequence() <= max_ledger`.
3. `pool.get_auction(0, borrower).block == expected_auction_block`.
4. Snapshots `pool.get_positions(operator)` before and after `pool.submit(...)`.
5. Enforces, for every reserve (unspecified reserves get an implicit `[0, 0]` bound), the
   collateral delta, the liability delta (at least one positive collateral minimum) and
   `supply_after == supply_before`, panicking with a typed `GuardError`.
6. Any violation reverts the whole invocation atomically, preserving 100% of operator
   collateral, liability, and supply positions (rejections during RPC simulation pay zero
   fee; a transaction that reaches the ledger and reverts still pays network fee, without
   acquiring unwanted inventory).

## Working deployment (Stellar Testnet)

| Item | Value |
|---|---|
| Contract ID | `CA4V2WKTDEFE2DDBN67VTEO2DBLLCXMPPZPY4KR7QRGNOC4JIEHFXUFD` |
| Stellar Lab | https://lab.stellar.org/r/testnet/contract/CA4V2WKTDEFE2DDBN67VTEO2DBLLCXMPPZPY4KR7QRGNOC4JIEHFXUFD |
| WASM upload TX | https://stellar.expert/explorer/testnet/tx/a8266e036049ba90dcde266a783ee02904627aa68cfe9778215f3779d3c4079a |
| Deploy TX | https://stellar.expert/explorer/testnet/tx/2a4be54ad4c142466092072233083937079c319136fdf6ed828f4041c5588609 |
| Deployed WASM | `6,664` bytes, `sha256=998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd` |
| Live Blend V2 Pool (pinned `pool_v2.0.0.wasm`) | `CBPT6O4XHBXC5JEPOEWFZJDOSHVOUU6NPYB2VLRP6Y2WY6IEAUUNTTS7` ([TX `e61313c3…`](https://stellar.expert/explorer/testnet/tx/e61313c330543944af65b55cd297999adc99be8469862c6b63cc0d13f992869c)) |
| **Live `guarded_fill` SUCCESS TX** | [`39ee23c643b260b498ea5010e5d93344228d9aca0db28f592242ecbde5901fa1`](https://stellar.expert/explorer/testnet/tx/39ee23c643b260b498ea5010e5d93344228d9aca0db28f592242ecbde5901fa1) (`+110.0` col shares, `+100.0` debt shares, `GuardedFillEvent` emitted) |
| **Live Competing 60% Frontrun TX** | [`0a27364b18d010ed86457450e0df6e39f4724a631dcdbd15bdae770552d5decd`](https://stellar.expert/explorer/testnet/tx/0a27364b18d010ed86457450e0df6e39f4724a631dcdbd15bdae770552d5decd) (shrunk remaining lot; subsequent `guarded_fill` rejected with `Error(Contract, #5)`) |

The deployed code was fetched back with `stellar contract fetch` and compared byte for byte
with the local release build (`TESTNET_DEPLOYMENT.md`), so the contract ID above is bound to
the source in this repository.

## Evidence available to a judge

| Claim | Where |
|---|---|
| Build and offline suite `12/12` | `README.md` §Build, test and reproduce |
| Mutation harness kills `15/15` mutants, per-mutant log | `docs/mutation_run_log_2026-12-14.md` |
| Deployed WASM equals the built artifact | `TESTNET_DEPLOYMENT.md` |
| Two live `--send=no` rejections with typed guard errors | `TESTNET_DEPLOYMENT.md` |
| Guard checked against the real Blend V2 pool WASM, not a mock | `contracts/fill-guard/wasm/pool_v2.0.0.wasm`, suite tests |
| Upstream semantics cross-checked (`block_dif`, `AUCTION_TYPE_USER_LIQ`, `REQUEST_TYPE_FILL_USER_LIQ`) | `docs/blend_source_crosscheck_2026-12-14.md` |

## Rubric mapping (rubric: working product 30, innovation 25, market fit 25, code quality 20)

- **Working product (30):** deployed Testnet guard (`CA4V2W…XUFD`) verified end-to-end against a real deployed Blend V2 pool (`CBPT6O…TTS7`): live on-chain successful `guarded_fill` TX (`39ee23c6…`, emitting `GuardedFillEvent`), live competing 60% frontrun TX (`0a27364b…`), post-frontrun `CollateralDeltaOutOfBounds (#5)` rejection (simulation, `--send=no`), plus zero-dependency CLI (`fillguard_cli/fillguard.py`, 4/4 unit tests, live Testnet simulation verified).
- **Innovation (25):** the innovation is narrow and stated as such — an atomic
  pre/post-condition envelope around an existing permissionless entry point, not a new
  liquidation mechanism. Upstream `fill()` has no equivalent check.
- **Market fit (25):** the user is a Blend liquidation operator (keeper) who races other
  keepers. The value is avoiding a landed fill whose economics changed after simulation.
  This is reasoning from the protocol code, not from user interviews; no demand evidence
  was collected.
- **Code quality (20):** small single-purpose contract, invariant tests including the
  `block_dif` `0..=401` boundary matrix and multi-reserve dust, mutation harness with a
  per-mutant log, pinned toolchain and fixtures.

## Limits and unproven claims (do not overstate in the submission form)

- No demo video and no public repository URL yet: both depend on the owner's decisions.
- No independent audit, no mainnet deployment, no external users, no benchmark numbers.
- `cargo fmt --all -- --check` and `cargo clippy --workspace --all-targets` (pinned
  `rustfmt 1.11.0-stable` / `clippy 0.1.100`) are clean on the reviewed tree; two lint
  classes carry a written, scoped `allow` (pool ABI arity from `contractimport!`, and the
  7-decimal fixture literals). A clean lint pass is not an audit.
- The threat model is a racing operator, not a Byzantine Blend pool; the guard trusts the
  pool contract it calls.

## Owner gates still open

1. Eligibility, identity and tax confirmation for the DoraHacks form (owner only).
2. Public repository and licence choice (the rules require a public source repository).
3. Final submission, and adding the repository URL to the build Details.
