# Blend Liquidation Fill Guard

> **One line:** a Soroban contract, plus an opt-in mode for Blend's own auctioneer bot, that makes a
> Blend V2 liquidation fill revert when the auction instance or the filler's position deltas leave
> the envelope the keeper simulated. A change that stays inside the tolerance is accepted, by design.

**The problem in three sentences.** Blend V2's `fill()` (`blend-capital/blend-contracts-v2`,
`pool/src/auctions/auction.rs`, tag `v2.0.0_pool_cli22.0.1`) takes only `percent_filled` and has no
expected auction block, no minimum collateral and no maximum liability. A keeper simulates a fill
and then broadcasts it, and a competing partial fill can land in between. The unchanged transaction
still succeeds, against a smaller lot at a different collateral/liability mix, and nothing reverts it.

## For judges: verify it in 5 minutes

Every claim below is checkable from this repository or on Stellar Testnet. What the evidence does
not show is listed in [Limits](#limits). Judging criteria: the
[official DoraHacks rules](https://dorahacks.io/hackathon/stellar-hacks-full-orbit/rules) for Stellar Hacks: Full Orbit (Working product 30, Innovation 25,
Market fit 25, Code quality 20).

**Prerequisites and time.** Reading rows 1 and 3 takes a few minutes in a browser. Rows 2, 4 and 5
need Rust 1.100.1 with the `wasm32v1-none` target (`rustup toolchain install 1.100.1 -t wasm32v1-none`,
then `export RUSTUP_TOOLCHAIN=1.100.1`), Stellar CLI 30.0.1 and a populated Cargo
cache: the first online build takes longer, and the mutation run (row 5) takes several minutes.
Row 6 needs Node 22.12 to 24 (the bot's `better-sqlite3` does not support Node 26), npm ≥ 11.10 and network access to clone the bot.

| # | What you check | How |
|---|---|---|
| 1 | The contract is deployed on Testnet (2026-12-25) | guard `CCEP4QHTXW6VVREPGVTNJDQXMUIHPCYLIUAXOTW4GWB5V6B3DMPRGJYJ` ([Stellar Lab](https://lab.stellar.org/r/testnet/contract/CCEP4QHTXW6VVREPGVTNJDQXMUIHPCYLIUAXOTW4GWB5V6B3DMPRGJYJ)), deploy TX [`ab815a98…`](https://stellar.expert/explorer/testnet/tx/ab815a98dce49111853708159e26ad777f3806594666ac709a37176e1b8bbfdf), code fetched back from the network with the digest in row 2 ([record](docs/testnet/redeploy-20261226T022757Z.I8sgur.md)). An earlier instance of 2026-12-15, `CA4V2WKTDEFE2DDBN67VTEO2DBLLCXMPPZPY4KR7QRGNOC4JIEHFXUFD`, is kept as history |
| 2 | This source builds the deployed WASM | `stellar contract build && sha256sum target/wasm32v1-none/release/blend_fill_guard.wasm` → `998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd` (6,664 B). The CI job `contract` asserts this digest for the build; `stellar contract fetch --id CCEP4QHTXW6VVREPGVTNJDQXMUIHPCYLIUAXOTW4GWB5V6B3DMPRGJYJ --network testnet` returns the same bytes while Testnet is not reset |
| 3 | A guarded fill by the patched auctioneer bot, after a competing fill (2026-12-25, our own pool) | competing 50% `pool.submit` [`36377ced…`](https://stellar.expert/explorer/testnet/tx/36377cedb3afec18a5bde11f3d50f6c1a2f98e15272bf925a243fa8690e11d7a), guarded bot fill [`a31cdadf…`](https://stellar.expert/explorer/testnet/tx/a31cdadfac0a13131829da5eff3ea0690784b076a346c3a6568ab16f67ce3337); the envelope frozen before the competing fill then simulated to `Error(Contract, #5)` (RPC **simulation**, not a transaction). [Record](docs/testnet/demo-20261226T0247Z.md). Earlier TXs of 2026-12-15 are in [`TESTNET_DEPLOYMENT.md`](TESTNET_DEPLOYMENT.md) |
| 4 | Guarded vs unguarded on the official pool WASM | `cargo test --workspace --offline executed_guard_vs_unguarded -- --nocapture`: unguarded lands with 67.4% less collateral, guarded reverts `Error(Contract, #5)` |
| 5 | The invariants hold | `cargo test --workspace --offline` (19 tests) and `python3 scripts/mutation_check.py` (19/19 mutants killed) |
| 6 | It plugs into the keeper Blend publishes (candidate integration) | `cd keeper_bot && bash scripts/apply_patch.sh /tmp/fillguard-bot-$(date +%s)` (a path that does not exist yet; the script refuses an existing directory): clones the auctioneer bot at the pinned commit, applies the guard patch, runs the bot's whole suite plus the guard routes with mocked RPC. The live run is row 3 |

```mermaid
flowchart LR
    A[Blend auctioneer bot<br/>plans a user-liquidation fill] -->|simulate on one ledger| B[fill_guard.ts<br/>envelope = deltas ± tolerance]
    B -->|guarded_fill op| C[BlendLiquidationFillGuard<br/>Soroban contract]
    C -->|check auction block| D[(Blend V2 pool)]
    C -->|snapshot positions, submit fill, snapshot again| D
    C -->|deltas out of bounds?| E{revert<br/>typed GuardError}
    C -->|inside bounds| F[fill accepted within bounds]
```

### Rubric at a glance

| Criterion | Strongest evidence | Honest gap |
|---|---|---|
| Working product (30) | Testnet contract (2026-12-25, code fetched back), guarded fill by the patched bot, CLI, executed guarded-versus-unguarded replay | One auction on our own pool with test oracle and backstop ([record](docs/testnet/demo-20261226T0247Z.md)); the competitor was a CLI `pool.submit`, not a second running bot |
| Innovation (25) | An atomic share-delta envelope around Blend V2's permissionless liquidation `submit`, which the pinned Blend V2 release lacks; no protocol upgrade | The pattern itself is standard slippage protection (`amountOutMin`); the novelty is where it is applied |
| Market fit (25) | Opt-in mode for the keeper Blend itself publishes; targets Fixed v2.1, the pool that holds Blend's liquidity today ([Where it applies on mainnet](#where-it-applies-on-mainnet)) | No user interviews; the one-week mainnet census (2026-12-23) found no auction with two or more fillers, so contention is not shown |
| Code quality (20) | 19 contract tests incl. the `block_dif` 0..=401 matrix, mutation harness, pinned toolchain, typed errors, fail-closed route for eligible user-liquidation fills (other auction types stay on the bot's legacy, unguarded route), prod `npm audit` gate | No independent audit |

Full mapping with commands: [`SUBMISSION.md`](SUBMISSION.md). One-page brief: [`docs/JUDGES_BRIEF.md`](docs/JUDGES_BRIEF.md).

**Who uses it:** a Blend V2 liquidation keeper (bot) that simulates a fill, then submits it.
`guarded_fill(operator, envelope)` makes the same pool call inside a single invocation and
reverts unless the auction block and the per-reserve collateral/liability share deltas stay
within the envelope bounds; it also requires reserve supply to remain unchanged.

**Cost without it:** a competing keeper can fill part of the same auction first, and the
already-signed transaction still succeeds against a smaller lot and a different
collateral/liability mix. In the worked example below a 20% fill that simulated at `+110.0`
collateral / `+100.0` debt shares lands at `+35.84` / `+32.0`: **67.4% fewer collateral shares,
with 68.0% less debt taken on**, than simulated, and nothing in upstream `fill()` reverts it. This
is a change in quantity against the plan, not a measured loss of profit.

| Executed offline replay against the pinned official `pool_v2.0.0.wasm` (test VM, not on-chain) | Result |
|---|---|
| Unguarded 20% fill arriving at `block_dif=112` (simulated at `110`) | **lands** at `+35.84` collateral / `+32.0` debt instead of `+110.0` / `+100.0` (−67.4% / −68.0%) |
| The same 20% fill through `guarded_fill` | **reverts** `Error(Contract, #5)` `CollateralDeltaOutOfBounds`; operator, borrower, reserve and auction state unchanged |

The table is the output of `cargo test --workspace --offline executed_guard_vs_unguarded --
--nocapture` (full context in §Impact); the percentages are specific to this seeded auction
(`1000` / `500` shares) and the `110` → `112` block gap. The contract is deployed on Testnet
with a WASM reported (2026-12-15) as byte-identical to this build (6,664 B,
`sha256=998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd`); that deployment has not
been independently reverified since.
Single-page static version with the executed replay and Testnet transaction links (no scripts,
no external assets): [`docs/DEMO.html`](docs/DEMO.html).

**Verify in one command:** `stellar contract build && cargo test --workspace --offline` →
19/19 (the first build creates the WASM that the compiled-WASM test loads), including the
test that runs the guard against the pinned official Blend pool WASM, the auction-block
mismatch revert test (`inv7`, asserting the typed `AuctionBlockMismatch` rejection and unchanged auction, participant and reserve state) and
the executed guarded-versus-unguarded replay above.

## Before and after

**Without the guard.** A keeper simulates a Blend V2 liquidation fill and broadcasts it. A
competing keeper fills part of the same auction first. The unchanged transaction still lands —
against a smaller remaining lot, at a different collateral/liability mix — and nothing in the
protocol reverts it.

**With the guard.** The same fill goes through `guarded_fill`, which checks the auction block,
the per-reserve collateral and liability share deltas and supply invariance inside the same
invocation. If the auction instance changed or the deltas left the envelope, the whole call
reverts; a change that stays inside the tolerance is accepted.

## Quickstart (4 commands)

```bash
stellar contract build                    # build first: the test suite include_bytes! the built WASM
cargo test --workspace --offline          # 19/19 invariant tests, no network
python3 scripts/mutation_check.py         # 19/19 mutants killed, source hash restored
PYTHONPATH=. python3 -m unittest fillguard_cli/test_fillguard.py -v  # 20/20 CLI tests
```

`--offline` needs a populated Cargo cache (normal after a first online build of this repo);
on a brand-new machine run `stellar contract build && cargo test --workspace` once without
`--offline` first.

Read-only check against the deployed Testnet contract (simulation only, no fee, no state change;
it only needs a funded Testnet public `G...` address — no private key):

```bash
stellar contract invoke --id CA4V2WKTDEFE2DDBN67VTEO2DBLLCXMPPZPY4KR7QRGNOC4JIEHFXUFD \
  --network testnet --source-account GDGTHUMEQTVCP34F4ZAXNLA7CIYNSFC67DYCUPUUWPEEBNQNWDIH2TYW \
  --send=no -- guarded_fill \
  --operator GDGTHUMEQTVCP34F4ZAXNLA7CIYNSFC67DYCUPUUWPEEBNQNWDIH2TYW \
  --envelope '{"pool":"CBPT6O4XHBXC5JEPOEWFZJDOSHVOUU6NPYB2VLRP6Y2WY6IEAUUNTTS7",
  "borrower":"GBC3BC2OL3ISELNGXO7SPSHWAI6MVFIFEXPZWMTMFKTDVFF4LHY4QY3N",
  "expected_auction_block":6270209,"max_ledger":6290188,"fill_percent":0,
  "collateral_bounds":{"0":{"min":"1","max":"1000"}},"liability_bounds":{}}'
# exit 1: ❌ error: transaction simulation failed: HostError: Error(Contract, #1)  (InvalidPercent)
```

The guard checks `fill_percent` before expiry or the auction, so it rejects before it ever
calls the pool and the pool address does not have to be live for this check. Under `--send=no`
the simulation runs in recording-auth mode, so `--source-account` need not match `--operator`.
The `--send=no` rejection results (`Error(Contract, #1)` and `#2`) and the reproduction
requirements are summarized in `TESTNET_DEPLOYMENT.md` §Reproduce read-only rejection. Raw
terminal transcripts for those runs are not preserved in this repository.

## Problem

In Blend V2 (`blend-capital/blend-contracts-v2`, `pool/src/auctions/auction.rs`), `fill()` accepts only `percent_filled` (`1..=100`) without `expected_auction_block`, minimum collateral delta, or maximum liability delta. If a competing operator partially fills an active auction before a simulated transaction lands, the unchanged transaction still succeeds against the shrunken remaining auction—delivering materially different collateral and liability inventory.

## Why this is new — and what it is not

The *pattern* is old: a minimum-out / maximum-in check is standard DeFi slippage protection
(Uniswap V2 `amountOutMin` and its descendants). What does not exist in the pinned Blend V2
release is that check on the user-liquidation entry point — `fill()` in
`pool/src/auctions/auction.rs` at tag `v2.0.0_pool_cli22.0.1` accepts only `percent_filled`
(the cross-check in `docs/blend_source_crosscheck_2026-12-14.md` pins that tag, the
request/auction constants `AUCTION_TYPE_USER_LIQ`, `REQUEST_TYPE_FILL_USER_LIQ` and the
`block_dif` modifier math).

What a keeper can do today instead, and why each option leaves the loss open:

| Alternative | Why it does not close the gap |
|---|---|
| Re-simulate immediately before sending | Simulation and inclusion are separate operations. A competing fill can land in between, so the transaction still executes against a different auction. Detection afterwards recovers neither the fee nor the unwanted inventory. |
| Retry loop that checks the *next* fill | Reacts only after the changed fill already landed. |
| Patch `BlendPool::fill()` upstream | Needs a Blend protocol upgrade and pool migration; no keeper can do it, and it does not help pools already deployed. |
| Private / priority transaction submission | An out-of-band channel, not an on-chain guarantee; it depends on the RPC provider and still asserts nothing about the resulting position deltas. |
| Fork or wrap the whole pool | Replaces the pool and its liquidity to gain one check. |

The narrow contribution: per-reserve collateral/liability **share** bounds, auction-block
identity and supply invariance, enforced atomically around the existing permissionless
`submit(FillUserLiquidationAuction)` call — no Blend upgrade, no pool migration, usable by
any keeper against any Blend V2 pool. This section compares the routes available to a
keeper; it is not an exhaustive search of every third-party contract in the Stellar
ecosystem.

## On-Chain Invariant

`BlendLiquidationFillGuard::guarded_fill(operator, envelope)` executes inside a single atomic Soroban invocation:

1. Requires `operator.require_auth()` (propagating into nested `pool.submit`).
2. Pre-call validation: `1 <= fill_percent <= 100`; `ledger.sequence() <= max_ledger`; both bound maps well-formed (`min <= max`, at least one positive collateral minimum; reserve indices are `u32` map keys).
3. Verifies `pool.get_auction(0, borrower).block == expected_auction_block`.
4. Snapshots `before = pool.get_positions(operator)`, invokes `after = pool.submit(operator, operator, operator, [FillUserLiquidationAuction])`.
5. Enforces for **every reserve `r`** (including unspecified reserves with implicit `[0, 0]` bounds):
   - `min_C[r] <= collateral_after[r] - collateral_before[r] <= max_C[r]`
   - `min_L[r] <= liabilities_after[r] - liabilities_before[r] <= max_L[r]`
   - `supply_after[r] == supply_before[r]`
6. Any violation panics with a typed `GuardError`, reverting the entire transaction atomically.

## Live Stellar Testnet Deployment

- **Contract ID:** `CA4V2WKTDEFE2DDBN67VTEO2DBLLCXMPPZPY4KR7QRGNOC4JIEHFXUFD`
- **Stellar Lab:** https://lab.stellar.org/r/testnet/contract/CA4V2WKTDEFE2DDBN67VTEO2DBLLCXMPPZPY4KR7QRGNOC4JIEHFXUFD
- **WASM Upload TX:** https://stellar.expert/explorer/testnet/tx/a8266e036049ba90dcde266a783ee02904627aa68cfe9778215f3779d3c4079a
- **Deploy TX:** https://stellar.expert/explorer/testnet/tx/2a4be54ad4c142466092072233083937079c319136fdf6ed828f4041c5588609
- Full deployment record: [`TESTNET_DEPLOYMENT.md`](TESTNET_DEPLOYMENT.md).

End-to-end proof against a real Blend V2 pool: a **self-deployed Testnet pool** running the
pinned official `pool_v2.0.0.wasm` (not the production Blend pool; the auction was seeded by
the operator) at `CBPT6O4XHBXC5JEPOEWFZJDOSHVOUU6NPYB2VLRP6Y2WY6IEAUUNTTS7`. A live
`guarded_fill` succeeded ([`39ee23c6…`](https://stellar.expert/explorer/testnet/tx/39ee23c643b260b498ea5010e5d93344228d9aca0db28f592242ecbde5901fa1)),
a competing operator then filled 60% of the remaining auction directly on Blend
([`0a27364b…`](https://stellar.expert/explorer/testnet/tx/0a27364b18d010ed86457450e0df6e39f4724a631dcdbd15bdae770552d5decd)),
and the next `guarded_fill` was rejected with `Error(Contract, #5)`
`CollateralDeltaOutOfBounds`. That post-frontrun rejection is an RPC simulation
(`--send=no`), not an on-chain transaction.

## Impact (worked example from the live proof)

Using the pinned upstream `scale_auction` formula and the live ledger/transaction amounts
above:

- The guarded fill at ledger `6270319` (`block_dif=110`, 20%) delivered `+110.0` collateral
  shares for `+100.0` debt shares and left an `800.0 / 400.0` base lot.
- The competing 60% fill at ledger `6270321` (`block_dif=112`) took `+268.8` collateral shares
  for `+240.0` debt shares, leaving `320.0 / 160.0`.
- A second 20% fill simulated on the initial `1000` / `500` lot at `block_dif=110` (expecting
  `+110.0` / `+100.0`) and arriving at ledger `6270321` (`block_dif=112`) after both prior
  fills left `320.0` / `160.0` on the auction would deliver `+35.84` collateral shares for
  `+32.0` debt shares: `74.16` fewer collateral shares (`67.4%` smaller) and `68.0%` less debt
  deployed than its simulation. Bounds set from the pre-frontrun simulation reject that
  delivery with `CollateralDeltaOutOfBounds`; the separate post-frontrun CLI simulation
  (`--send=no`) in `TESTNET_DEPLOYMENT.md` used a 50% envelope and returned
  `Error(Contract, #5)`.

The arithmetic follows the pinned upstream formula and the two live transactions. The same
sequence is replayed offline against the pinned official `pool_v2.0.0.wasm` by
`executed_guard_vs_unguarded_frontrun_impact`: the unguarded late 20% fill lands at
`+35.84` / `+32.0`, while the guarded envelope reverts with `Error(Contract, #5)` and leaves
operator, borrower, reserve and auction state unchanged. `cargo test --workspace --offline
executed_guard_vs_unguarded -- --nocapture` prints the before/after table, so these are
executed results in the test VM, not on-chain transactions. The percentages are specific to
this seeded auction (`1000` / `500` shares) and the two-block gap (`110` → `112`).

## Keeper integration (worked example)

A keeper derives the envelope from the fill it is about to submit, then passes a tolerance
instead of a point estimate. The bundled CLI (`fillguard_cli/fillguard.py`, stdlib only) does
exactly this:

```bash
# bounds = simulated share deltas, widened by 200 bps of tolerance
PYTHONPATH=. python3 fillguard_cli/fillguard.py build-envelope \
  --pool <C...blend-pool> --borrower <G...borrower> \
  --auction-block <block from get_auction> --max-ledger <current ledger + 200> \
  --fill-percent 50 --collateral 0:2500000000 --liability 1:1500000000 \
  --tolerance-bps 200 --out envelope.json

# simulate first: send defaults to --send=no (no broadcast, no fee)
PYTHONPATH=. python3 fillguard_cli/fillguard.py send \
  --source <G...operator> --operator <G...operator> \
  --envelope-file envelope.json

# broadcast only after the simulation succeeds inside the bounds
PYTHONPATH=. python3 fillguard_cli/fillguard.py send \
  --source <G...operator> --operator <G...operator> \
  --envelope-file envelope.json --broadcast
```

Widening the bounds with `--tolerance-bps` accepts small rounding/interest drift; it does not
accept a different auction (`expected_auction_block`) or a materially smaller lot. Keep the
default simulation path in the hot path, and add `--broadcast` only for the envelope that
simulated inside the bounds.

## Keeper integration with the official Blend auctioneer bot

[`keeper_bot/`](keeper_bot/) wires the guard into
[`blend-capital/auctioneer-bot`](https://github.com/blend-capital/auctioneer-bot), the keeper
Blend publishes for liquidations. Today that bot sends each fill with a bare `pool.submit`.

- `keeper_bot/src/fill_guard.ts`: TypeScript client that builds the `FillEnvelope` from the
  filler's simulated share deltas (same tolerance rule as the Python CLI, checked row by row)
  and the `guarded_fill` operation.
- `keeper_bot/patches/auctioneer-bot-717bd62.patch`: opt-in guard in the bot's config
  (`fillGuardAddress`, `fillGuardToleranceBps`, `fillGuardAllowUnguardedFallback`). A single
  user-liquidation fill is snapshotted on one ledger, wrapped and sent through the guard; if the
  guarded fill cannot be built, nothing is sent. A user-liquidation fill the guard cannot wrap is
  blocked unless the operator explicitly allows an unguarded fallback; interest and bad-debt
  auctions keep the bot's original, unguarded path. The guarded route never enqueues an automatic
  unwind: it records the fill apart, with a reconciliation status that is not proof of the
  executed amount, and the operator unwinds by hand. Before broadcast it persists the tx hash; an
  unknown send outcome (timeout after broadcast, `DUPLICATE`, transport error) is meant to block
  any new user-liquidation fill for that auction, by any route, until the hash is resolved on
  chain. This is the behavior added by #12. See `keeper_bot/README.md` for every route.
- `keeper_bot/scripts/apply_patch.sh`: clones the bot at the pinned commit into a path that must
  not exist yet (it refuses an existing directory, even an empty one), verifies it, applies the
  patch and runs the bot's full test suite plus the new tests. Needs Node >= 22.12 and npm >= 11.10
  (CI pins npm 11.21.3).
- `keeper_bot/DEMO_TESTNET.md`: Testnet runbook with separate evidence classes (guarded success,
  stale-envelope rejection, expiry, replaced auction). The first three were run on 2026-12-25
  ([record](docs/testnet/demo-20261226T0247Z.md)); replaced auction was not.

The bot's own code predates the hackathon window; only `keeper_bot/` is new work. A Testnet run with the patched bot is recorded in
[`docs/testnet/demo-20261226T0247Z.md`](docs/testnet/demo-20261226T0247Z.md).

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

The two read-only rejection results (`Error(Contract, #1)` `InvalidPercent` and
`Error(Contract, #2)` `ExpiredEnvelope`), the fresh-replay requirements and the deployed
WASM hash comparison are documented in [`TESTNET_DEPLOYMENT.md`](TESTNET_DEPLOYMENT.md).
Raw terminal transcripts for those runs, including the `stellar contract fetch` comparison
output, are not preserved in this repository; the deployed and local artifact hashes are
recorded instead.

## Where it applies on mainnet

Blend's liquidity has moved to the **Fixed v2.1** pool (`CBAKAZUEJBAFA2DCGBRS2WKJT3FNIMJBHTFL76AY7XMAVEINQNNIQWAO`).
On 2026-12-23 the owner reported that the Blend app showed about US$94M supplied and US$12.5M borrowed
there. This is an observation reported by the owner, not independently verified, and not proof of market fit. The owner also reported that the app showed the four V2 pools (Fixed, YieldBlox, Etherfuse, Solv) as on ice or frozen; we did not verify that status.

If user liquidations on Fixed v2.1 gain volume, the guard offers protection. It is not a response to
contention we have observed. The census of 2026-12-23 ([V2 pools](docs/census_2026-12-23.md),
[Fixed v2.1](docs/census_2026-12-23_v2_1.md)) covered ledgers `66032441..66152800`, about one week:

- 0 user-liquidation auctions on the four V2 pools;
- 1 on Fixed v2.1, filled 100% by a single filler, a contract;
- 0 auctions with two or more fillers.

One week is too short to show that keepers contend for fills, or to rule it out. Events also do not
record simulations, so the census cannot show a stale quote or a loss.

**Compatibility.** All 19 contract tests run against the pinned pool fixture `pool_v2.0.0.wasm`
(`sha256=a41fc53d6753b6c04eb15b021c55052366a4c8e0e21bc72700f461264ec1350e`). On 2026-12-23 at
20:25 UTC the reviewer read the executable WASM of all five pools, Fixed v2.1 included, with a read-only
`getLedgerEntries` call on the Lightsail mainnet RPC at ledger `66153232`: each has that same full
SHA-256. The owner checked the same full hash for Fixed v2.1 on stellar.expert the same day. Fixed v2.1 therefore runs the same pool code as the fixture, and the guard needs no change.
This proves code identity only. It is not a test of the guard against Fixed v2.1's real state,
parameters or adoption.

## Limits

What this repository does **not** claim:

- **Testnet only.** No mainnet deployment, no independent audit, no external users.
- **Self-deployed pool.** The live runs use our own Testnet pool loading the official
  `pool_v2.0.0.wasm`, with test assets, oracle, backstop and filler contracts and an auction we
  seeded; it is not the production Blend pool.
- **Simulation, not a transaction.** The `#5` and `#2` rejections on Testnet are RPC simulations.
- **One bot run, not a race.** The patched auctioneer bot filled once through the guard on
  2026-12-25 ([record](docs/testnet/demo-20261226T0247Z.md)). The competitor was a CLI `pool.submit`, not a second running
  bot. The fill reconciled as `differs` (collateral 0.57% above plan, one ledger later, inside the
  envelope). The replaced-auction scenario was not run.
- **Operator required.** After an unknown send outcome (timeout after broadcast, `DUPLICATE`,
  transport error) the bot blocks new fills for that auction until the hash is resolved on chain,
  and guarded fills are never unwound automatically. No profit is guaranteed.
- **No observed contention on mainnet.** The census of 2026-12-23 (`scripts/blend_auction_census.py`,
  about one week) found 1 user-liquidation auction, on Fixed v2.1, with a single filler, and none with
  two or more fillers. That neither proves nor rules out contention; see
  [Where it applies on mainnet](#where-it-applies-on-mainnet).
- **Same code, not tested against mainnet state.** Fixed v2.1's WASM hash matches the pinned fixture in
  full (read-only `getLedgerEntries`, ledger `66153232`, 2026-12-23). That shows code identity, not a test
  of the guard against the pool's real state, parameters or adoption.
- **Trust model.** The threat is a racing keeper, not a Byzantine pool; the guard trusts the pool it calls.
- The auctioneer bot's own code predates the hackathon window. Of the bot, only our changes in
  `keeper_bot/` (the client module and the patch) are new; the rest of this repository's hackathon
  work is the contract, CLI and evidence listed above.
- **Testnet can be reset.** The records above show what the network returned on the dates given;
  the explorer links stop resolving after a reset. The 2026-12-15 runs have no preserved raw
  transcripts.

## Documentation index

| File | Contents |
|---|---|
| [`docs/JUDGES_BRIEF.md`](docs/JUDGES_BRIEF.md) | One-page brief for judges: why it matters, evidence, 5-minute check |
| [`SUBMISSION.md`](SUBMISSION.md) | Submission write-up, rubric mapping, limits |
| [`docs/DORAHACKS_FORM.md`](docs/DORAHACKS_FORM.md) | Field-by-field text for the submission form |
| [`docs/VIDEO_SCRIPT.md`](docs/VIDEO_SCRIPT.md) | 2:30 video storyboard mapped to the rubric (not yet recorded) |
| [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) | 90–130 s contract-only demo storyboard and replay commands |
| [`docs/DEMO.html`](docs/DEMO.html) | Static single-page executed replay with Testnet transaction links |
| [`TESTNET_DEPLOYMENT.md`](TESTNET_DEPLOYMENT.md) | Deployment, WASM binding, live proofs |
| [`docs/EVIDENCE.md`](docs/EVIDENCE.md) | Artifact hashes, Testnet provenance and public baseline |
| [`docs/blend_source_crosscheck_2026-12-14.md`](docs/blend_source_crosscheck_2026-12-14.md) | Upstream Blend semantics cross-check |
| [`docs/mutation_run_log.md`](docs/mutation_run_log.md) | Per-mutant log |
| [`docs/VERIFICATION_2026-12-18.md`](docs/VERIFICATION_2026-12-18.md) | Current commands and captured local verification results |

Built during the **Stellar Hacks: Full Orbit** submission window (`2026-12-14 16:00 UTC` – `2026-12-29 20:00 UTC`).
