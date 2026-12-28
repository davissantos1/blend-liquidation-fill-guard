# Blend Liquidation Fill Guard

**DoraHacks submission — Stellar Hacks: Full Orbit**

Repository: https://github.com/davissantos1/blend-liquidation-fill-guard (public, MIT)
Contract (Testnet, 2026-12-25): `CCEP4QHTXW6VVREPGVTNJDQXMUIHPCYLIUAXOTW4GWB5V6B3DMPRGJYJ`

## One-liner

A Soroban contract that wraps a Blend V2 user-liquidation fill in an atomic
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
Soroban invocation ([On-Chain Invariant](docs/ARCHITECTURE.md#on-chain-invariant)):

1. `operator.require_auth()`, propagated into the nested `pool.submit`.
2. Pre-call validation: `1 <= fill_percent <= 100`; `ledger.sequence() <= max_ledger`;
   bound maps well-formed (`min <= max`, at least one positive collateral minimum;
   reserve indices are `u32` map keys).
3. `pool.get_auction(0, borrower).block == expected_auction_block`.
4. Snapshots `pool.get_positions(operator)` before and after `pool.submit(...)`.
5. Enforces, for every reserve (unspecified reserves get an implicit `[0, 0]` bound), the
   collateral delta, the liability delta and `supply_after == supply_before`, panicking
   with a typed `GuardError`.
6. Any violation reverts the whole invocation atomically, leaving operator collateral,
   liability and supply positions at their pre-call state (verified in the tested cases).
   Rejections during RPC simulation pay zero fee; a transaction that reaches the ledger and
   reverts still pays the network fee, without acquiring unwanted inventory.

## Why this is new (and what it is not)

The pattern is standard DeFi slippage protection (`amountOutMin`); the gap is that Blend V2's
user-liquidation entry point has none of it. The alternatives a keeper has today do not close
that gap: re-simulating before sending cannot bind the check to inclusion; a retry loop reacts
only after the changed fill landed; patching `BlendPool::fill()` needs a protocol upgrade and a
pool migration; private submission is an out-of-band channel that asserts nothing about the
resulting position deltas; and forking the pool replaces its liquidity to gain one check. The
narrow contribution is the atomic per-reserve share-delta envelope around the existing
permissionless `submit(FillUserLiquidationAuction)` call — no Blend upgrade, no migration, any
keeper, on trusted Blend V2 pools compatible with the pinned release (not proven for every deployment). [Why this is new](docs/ARCHITECTURE.md#why-this-is-new--and-what-it-is-not) carries the full comparison and states
that it is not an exhaustive ecosystem search.

## Historical deployment (Stellar Testnet, 2026-12-15)

Everything in this section was reported on 2026-12-15 and has not been revalidated since.

| Item | Value |
|---|---|
| Public GitHub Repository | https://github.com/davissantos1/blend-liquidation-fill-guard |
| Contract ID | `CA4V2WKTDEFE2DDBN67VTEO2DBLLCXMPPZPY4KR7QRGNOC4JIEHFXUFD` |
| Stellar Lab | https://lab.stellar.org/r/testnet/contract/CA4V2WKTDEFE2DDBN67VTEO2DBLLCXMPPZPY4KR7QRGNOC4JIEHFXUFD |
| WASM upload TX | https://stellar.expert/explorer/testnet/tx/a8266e036049ba90dcde266a783ee02904627aa68cfe9778215f3779d3c4079a |
| Deploy TX | https://stellar.expert/explorer/testnet/tx/2a4be54ad4c142466092072233083937079c319136fdf6ed828f4041c5588609 |
| Deployed WASM | `6,664` bytes, `sha256=998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd` |
| Testnet pool used for the end-to-end proof | `CBPT6O4XHBXC5JEPOEWFZJDOSHVOUU6NPYB2VLRP6Y2WY6IEAUUNTTS7` — self-deployed, runs the pinned official `pool_v2.0.0.wasm`; not the production Blend pool. Pool deploy TX [`e61313c3…`](https://stellar.expert/explorer/testnet/tx/e61313c330543944af65b55cd297999adc99be8469862c6b63cc0d13f992869c); auction created by the operator in TX [`1d6f96c7…`](https://stellar.expert/explorer/testnet/tx/1d6f96c7da3c03e62b5c8d25671110c3405b89cdc6efd943e77eec826e034336) |
| **`guarded_fill` SUCCESS TX (historical, 2026-12-15)** | [`39ee23c643b260b498ea5010e5d93344228d9aca0db28f592242ecbde5901fa1`](https://stellar.expert/explorer/testnet/tx/39ee23c643b260b498ea5010e5d93344228d9aca0db28f592242ecbde5901fa1) (`+110.0` col shares, `+100.0` debt shares, `GuardedFillEvent` emitted) |
| **Competing 60% frontrun TX (historical, 2026-12-15)** | [`0a27364b18d010ed86457450e0df6e39f4724a631dcdbd15bdae770552d5decd`](https://stellar.expert/explorer/testnet/tx/0a27364b18d010ed86457450e0df6e39f4724a631dcdbd15bdae770552d5decd) (shrunk the remaining lot; the next `guarded_fill` was rejected with `Error(Contract, #5)` in an RPC simulation, `--send=no`) |

On 2026-12-15 the deployed WASM hash (`998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd`,
6,664 bytes) was reported to match the local release build byte for byte (`TESTNET_DEPLOYMENT.md`).
That comparison has not been revalidated since and its raw `stellar contract fetch` transcript is
not preserved, so the binding of the contract ID to this source tree
(`contracts/fill-guard/src/lib.rs`) is a historical report, not a current check. A local rebuild
reproduces the digest of this source; it does not prove what is deployed today.

## Impact (worked example)

With the pinned upstream `scale_auction` formula and the live transactions above, the 20%
fill at ledger `6270319` (`block_dif=110`) delivered `+110.0` collateral shares for `+100.0`
debt shares. After the competing 60% fill at ledger `6270321` (`block_dif=112`, `+268.8` /
`+240.0`, leaving `320.0 / 160.0`), a second 20% fill simulated on the initial lot at
`block_dif=110` (expecting `+110.0` / `+100.0`) and arriving at `6270321` after both prior
fills would deliver only `+35.84` collateral shares for `+32.0` debt shares — `74.16` fewer collateral shares
(`67.4%`) and `68.0%` less debt. Bounds derived from the pre-frontrun simulation reject that
delivery with `CollateralDeltaOutOfBounds`; the separate post-frontrun CLI simulation
(`--send=no`) in `TESTNET_DEPLOYMENT.md` used a 50% envelope and returned
`Error(Contract, #5)`. The same
sequence is replayed offline by `executed_guard_vs_unguarded_frontrun_impact` against the
pinned official pool WASM: the unguarded 20% fill lands at `+35.84` / `+32.0`, while the
guarded envelope reverts with `Error(Contract, #5)` and leaves operator, borrower, reserve
and auction state unchanged. The percentages are specific to this seeded auction and block
gap.

## What was built in the window

| Part | Where | What it does |
|---|---|---|
| Guard contract | `contracts/fill-guard/src/lib.rs` | `guarded_fill(operator, envelope)`: atomic auction-block check, per-reserve share-delta bounds, supply invariance, typed `GuardError` |
| Keeper CLI | `fillguard_cli/fillguard.py` | Builds the envelope from simulated deltas plus a tolerance; simulates by default, broadcasts only with `--broadcast` |
| Keeper client | `keeper_bot/src/fill_guard.ts` | Same envelope in TypeScript, validated before serialization, tolerance parity with the CLI checked in CI |
| Auctioneer-bot integration | `keeper_bot/patches/auctioneer-bot-717bd62.patch` | Opt-in guard for Blend's official keeper: eligible single user-liquidation fills go through the guard; incompatible ones are blocked unless the operator allows a fallback; guarded fills are recorded with a reconciliation status and never auto-unwound; bad-debt and interest auctions stay on the legacy, unguarded route |
| Mainnet census | `scripts/blend_auction_census.py` | Read-only: counts Blend V2 user-liquidation auctions with more than one fill and with different fillers, from public pool events; 2026-12-23 results in `docs/census_2026-12-23.md` and `docs/census_2026-12-23_v2_1.md` |

The auctioneer bot's own code predates the window; of the bot, only our `keeper_bot/` changes are
new. This table lists what the Git history of this repository shows; check the official rules for
what the judges count.

## Rubric mapping with verifiable evidence

| Criterion | Claim | Evidence a judge can check | Status |
|---|---|---|---|
| Working product (30) | The guard is deployed on Testnet from this source | Contract `CCEP4QHTXW6VVREPGVTNJDQXMUIHPCYLIUAXOTW4GWB5V6B3DMPRGJYJ`, deploy TX [`ab815a98…`](https://stellar.expert/explorer/testnet/tx/ab815a98dce49111853708159e26ad777f3806594666ac709a37176e1b8bbfdf) ([record](docs/testnet/redeploy-20261226T022757Z.I8sgur.md)); `stellar contract build && sha256sum target/wasm32v1-none/release/blend_fill_guard.wasm` = `998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd`; CI job `contract` checks the build digest | Done 2026-12-25; code fetched back matches. Testnet can be reset |
| Working product (30) | It works against a pool running the official Blend V2 WASM | Two successful TXs: [`39ee23c6…`](https://stellar.expert/explorer/testnet/tx/39ee23c643b260b498ea5010e5d93344228d9aca0db28f592242ecbde5901fa1) (guarded fill) and [`0a27364b…`](https://stellar.expert/explorer/testnet/tx/0a27364b18d010ed86457450e0df6e39f4724a631dcdbd15bdae770552d5decd) (competing 60% fill) on a self-deployed pool running the official `pool_v2.0.0.wasm`. The `#5` rejection that followed was an RPC simulation, not a TX | Historical (2026-12-15) TXs on the earlier instance; the rejection is a simulation only |
| Working product (30) | Guarded vs unguarded, executed | `cargo test --workspace --offline executed_guard_vs_unguarded -- --nocapture` | Done (test VM) |
| Working product (30) | The patched auctioneer bot fills through the guard on Testnet | `keeper_bot/DEMO_TESTNET.md` | Recorded 2026-12-25 ([record](docs/testnet/demo-20261226T0247Z.md)): guarded bot fill [`a31cdada…`](https://stellar.expert/explorer/testnet/tx/a31cdadfac0a13131829da5eff3ea0690784b076a346c3a6568ab16f67ce3337) and competing 50% `pool.submit` [`36377ced…`](https://stellar.expert/explorer/testnet/tx/36377cedb3afec18a5bde11f3d50f6c1a2f98e15272bf925a243fa8690e11d7a); the stale envelope then simulated to `Error(Contract, #5)`. Limit: one auction on our own pool; the competitor was a CLI `pool.submit`, not a second running bot |
| Innovation (25) | An atomic share-delta envelope around Blend V2's permissionless liquidation `submit`, with no protocol upgrade or pool migration | [Why this is new](docs/ARCHITECTURE.md#why-this-is-new--and-what-it-is-not) (alternatives compared); `docs/blend_source_crosscheck_2026-12-14.md` (upstream `fill()` has no such check at the pinned tag) | Done; the pattern itself is standard slippage protection |
| Market fit (25) | Keepers could adopt it inside the bot Blend publishes | `cd keeper_bot && bash scripts/apply_patch.sh /tmp/fillguard-bot-$(date +%s)` (a path that does not exist yet; bot suite plus guard routes, mocked RPC) | Candidate integration: tested offline, plus the one Testnet run above |
| Market fit (25) | The guard applies to the pool that holds Blend's liquidity today | Fixed v2.1 (`CBAKAZUE…`): the owner reported that the Blend app showed about US$94M supplied and US$12.5M borrowed on 2026-12-23. Its executable WASM, read with a read-only `getLedgerEntries` call at ledger `66153232` (2026-12-23, 20:25 UTC), has the full `sha256=a41fc53d6753b6c04eb15b021c55052366a4c8e0e21bc72700f461264ec1350e` of the pinned `pool_v2.0.0.wasm` that the 19 tests run against; the owner checked the same full hash on stellar.expert that day | App figures are an owner-reported observation, not independently verified and not proof of market fit; the hash match proves code identity only, not a test against real state, parameters or adoption |
| Market fit (25) | How often fillers compete on mainnet | `docs/census_2026-12-23.md`, `docs/census_2026-12-23_v2_1.md` (ledgers `66032441..66152800`, about one week) | Run 2026-12-23. 0 auctions on the four V2 pools (shown on ice or frozen in the Blend app, as reported by the owner); 1 on Fixed v2.1, filled by a single filler. **No auction with two or more fillers, so contention is not shown**; one week neither proves nor rules it out |
| Code quality (20) | Invariants are tested and the tests bite | `cargo test --workspace --offline` (19), `python3 scripts/mutation_check.py` (19/19 killed, `docs/mutation_run_log.md`), `cargo clippy -D warnings`, `cargo fmt --check` | Done |
| Code quality (20) | Off-chain code fails closed on the eligible route | CLI 20 tests (`fillguard_cli/test_fillguard.py`); keeper client jest suite; bot route tests (mocked); production `npm audit` gate in CI | Partial: reconciliation, fail-closed routes and the block after an unknown send outcome (timeout after broadcast, `DUPLICATE`, transport error) are tested with mocked RPC, not shown on a live network; legacy routes stay unguarded |

Supporting records: `docs/VERIFICATION_2026-12-18.md` (local command results), `docs/EVIDENCE.md`
(artifact hashes), `TESTNET_DEPLOYMENT.md` (deployment and live scenario), `docs/JUDGES_BRIEF.md`
(one page).

## Limits and unproven claims

- Demo video (optional under the rules): `docs/VIDEO_SCRIPT.md` is the recording script. No video
  link is claimed here.
- No independent audit, no mainnet deployment, no external users, no user interviews.
- If user liquidations on Fixed v2.1 gain volume, the guard offers protection; it is not a response to
  observed contention. The one-week census (2026-12-23) found no auction with two or more fillers. It
  measures competition in time, not stale simulations or monetary loss.
- The auctioneer-bot integration is tested with its unit suite and mocked RPC, plus one Testnet run
  of the patched bot on 2026-12-25 ([record](docs/testnet/demo-20261226T0247Z.md)): one auction on our own pool, the
  competitor a CLI `pool.submit`, not a second running bot; the fill reconciled as `differs`.
  After an unknown send outcome the bot blocks new fills for that auction until the hash is
  resolved on chain. No automatic reconciliation guarantees profit, and the mode needs an operator
  after each fill.
- The end-to-end proof runs on a self-deployed Testnet pool that loads the pinned official
  `pool_v2.0.0.wasm`; the auction was seeded by the operator. It is not the production Blend
  pool and does not prove production liquidity behaviour.
- The post-frontrun rejection (`#5`) is an RPC simulation, not an on-chain transaction.
- The threat model is a racing operator, not a Byzantine Blend pool; the guard trusts the
  pool contract it calls.
- A clean lint pass and a mutation score are not an audit.
