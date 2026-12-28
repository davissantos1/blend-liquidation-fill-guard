# Results, evidence and limitations

[Project overview](../README.md) · [Architecture](ARCHITECTURE.md) · [Reproduction guide](REPRODUCE.md)

## Current Testnet evidence (26 December 2026 UTC)

The active candidate guard is `CCEP4QHTXW6VVREPGVTNJDQXMUIHPCYLIUAXOTW4GWB5V6B3DMPRGJYJ` ([Stellar Lab](https://lab.stellar.org/r/testnet/contract/CCEP4QHTXW6VVREPGVTNJDQXMUIHPCYLIUAXOTW4GWB5V6B3DMPRGJYJ)).
The pool is `CD2LY3LOQGQV6MEVGFT67JTNOOKE2SNLZTYRARFGRZG2XWE5QTLWTXUV`, an operator-deployed instance of the official Blend pool WASM using test assets, oracle and backstop.

| Evidence | Outcome |
|---|---|
| [Guard deployment](https://stellar.expert/explorer/testnet/tx/ab815a98dce49111853708159e26ad777f3806594666ac709a37176e1b8bbfdf) | Success; code retrieved from network with SHA-256 `998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd` (6,664 bytes). |
| [Competing 50% fill](https://stellar.expert/explorer/testnet/tx/36377cedb3afec18a5bde11f3d50f6c1a2f98e15272bf925a243fa8690e11d7a) | Success through CLI, ledger 6445780. |
| Stale envelope | Frozen simulation planned 200 collateral / 500 liability shares. After the competing fill, bare simulation returned 105 / 250. Frozen minimum was 196; guard simulation rejected with error #5 (nothing broadcast). |
| Expired envelope | RPC simulation rejected with error #2 after max ledger; nothing broadcast. |
| [Bot guarded fill](https://stellar.expert/explorer/testnet/tx/a31cdadfac0a13131829da5eff3ea0690784b076a346c3a6568ab16f67ce3337) | Success, ledger 6445915. Planned collateral 440 shares, observed 442.5 (+0.57%); liability 250 shares both times. Reconciliation `differs`, inside 2% tolerance. |

The latest demo used one patched bot and one CLI competitor, not two autonomous bots. Scenario 4d (replaced auction) was not run on Testnet. See the
[complete demo record](testnet/demo-20261226T0247Z.md), [deployment record](testnet/redeploy-20261226T022757Z.I8sgur.md),
[pool seed record](testnet/seed-20261226T022825Z.TW5fp3.md) and [2:24 video](https://drive.google.com/file/d/1-i_4Xn27IQygBhhRa_mzFQd1RG3TiGKf/view).

## Executed offline comparison

| Controlled local test on official Blend pool WASM | Outcome |
|---|---|
| Without guard: late 20% fill | +35.84 collateral / +32.0 liability shares, versus simulated +110 / +100 (−67.4% / −68.0%). |
| With guard: same late 20% fill | Error #5, `CollateralDeltaOutOfBounds`; tracked operator, borrower, reserve and auction state unchanged. |

Run `cargo test --workspace --offline executed_guard_vs_unguarded -- --nocapture` after the build.
These are share differences relative to the simulation, not a measured financial loss.
The Testnet case above is a different seeded auction and configuration; the figures are not a like-for-like benchmark.

## Historical 15 December worked example and executed local replay

Using the pinned upstream `scale_auction` formula and the live ledger/transaction amounts
recorded in [the historical Testnet deployment](../TESTNET_DEPLOYMENT.md):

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

## Where it applies on mainnet

Blend's liquidity has moved to the **Fixed v2.1** pool (`CBAKAZUEJBAFA2DCGBRS2WKJT3FNIMJBHTFL76AY7XMAVEINQNNIQWAO`).
On 2026-12-23 the owner reported that the Blend app showed about US$94M supplied and US$12.5M borrowed
there. This is a historical observation reported by the owner, not independently verified, and not proof of market fit. The owner also reported that the app showed the four V2 pools (Fixed, YieldBlox, Etherfuse, Solv) as on ice or frozen; we did not verify that status.

If user liquidations on Fixed v2.1 gain volume, the guard offers protection. It is not a response to
contention we have observed. The census of 2026-12-23 ([V2 pools](census_2026-12-23.md),
[Fixed v2.1](census_2026-12-23_v2_1.md)) covered ledgers `66032441..66152800`, about one week:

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
  2026-12-25 ([record](testnet/demo-20261226T0247Z.md)). The competitor was a CLI `pool.submit`, not a second running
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
- Submitted work was built during **Stellar Hacks: Full Orbit** (2026-12-14 16:00 UTC to 2026-12-29 20:00 UTC). The auctioneer bot's own code predates that window. Of the bot, only our changes in
  `keeper_bot/` (the client module and the patch) are new; the rest of this repository's hackathon
  work is the contract, CLI and evidence listed above.
- **Testnet can be reset.** The records above show what the network returned on the dates given;
  the explorer links stop resolving after a reset. The 2026-12-15 runs have no preserved raw
  transcripts.

## Judging rubric

| Criterion | Strongest evidence | Honest gap |
|---|---|---|
| Working product (30) | Testnet contract (2026-12-25, code fetched back), guarded fill by the patched bot, CLI, executed guarded-versus-unguarded replay | One auction on our own pool with test oracle and backstop ([record](testnet/demo-20261226T0247Z.md)); the competitor was a CLI `pool.submit`, not a second running bot |
| Innovation (25) | An atomic share-delta envelope around Blend V2's permissionless liquidation `submit`, which the pinned Blend V2 release lacks; no protocol upgrade | The pattern itself is standard slippage protection (`amountOutMin`); the novelty is where it is applied |
| Market fit (25) | Opt-in mode for the keeper Blend itself publishes; targets Fixed v2.1, a pool with substantial reported liquidity on 23 December ([Where it applies on mainnet](#where-it-applies-on-mainnet)) | No user interviews; the one-week mainnet census (2026-12-23) found no auction with two or more fillers, so contention is not shown |
| Code quality (20) | 19 contract tests incl. the `block_dif` 0..=401 matrix, mutation harness, pinned toolchain, typed errors, fail-closed route for eligible user-liquidation fills (other auction types stay on the bot's legacy, unguarded route), prod `npm audit` gate | No independent audit |

Full mapping with commands: [`SUBMISSION.md`](../SUBMISSION.md). One-page brief: [`docs/JUDGES_BRIEF.md`](JUDGES_BRIEF.md).



For the complete evidence inventory and rubric mapping, see [EVIDENCE](EVIDENCE.md) and [SUBMISSION](../SUBMISSION.md).
