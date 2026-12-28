# Judges' brief — Blend Liquidation Fill Guard

**One line.** A Soroban contract, plus an opt-in mode for Blend's own auctioneer bot, that makes a
Blend V2 liquidation fill revert when the auction instance or the filler's position deltas leave
the envelope the keeper simulated (a change inside the tolerance is accepted).

## Why it matters to Blend liquidators

Liquidations keep Blend V2 pools solvent, and any keeper can fill them. Blend V2's `fill()` takes
only a percentage (`pool/src/auctions/auction.rs`, tag `v2.0.0_pool_cli22.0.1`): no expected
auction block, no minimum collateral, no maximum liability. A keeper simulates, then broadcasts;
if another keeper fills part of the auction first, the unchanged transaction still lands on a
smaller lot at a different collateral/liability mix. In the seeded example replayed on the official
pool WASM, a 20% fill that simulated at `+110.0` collateral / `+100.0` debt lands at
`+35.84` / `+32.0`: 67.4% fewer collateral shares, with 68.0% less debt taken on, than planned (a
quantity change against the plan, not a measured profit loss). The guard wraps the same permissionless
`submit` in one atomic call and reverts with a typed error when the auction block or the
per-reserve share deltas leave the keeper's bounds. No Blend upgrade, no pool migration.

## Evidence

| Claim | Evidence | Kind |
|---|---|---|
| Deployed on Testnet (2026-12-25) | Contract `CCEP4QHTXW6VVREPGVTNJDQXMUIHPCYLIUAXOTW4GWB5V6B3DMPRGJYJ`, deploy TX [`ab815a98…`](https://stellar.expert/explorer/testnet/tx/ab815a98dce49111853708159e26ad777f3806594666ac709a37176e1b8bbfdf), code fetched back with `sha256=998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd`, 6,664 B ([record](testnet/redeploy-20261226T022757Z.I8sgur.md)) | On-chain |
| This source builds that WASM | CI job `contract` checks the digest of the build | CI |
| Works against the official Blend V2 pool code | Competing 50% `pool.submit` [`36377ced…`](https://stellar.expert/explorer/testnet/tx/36377cedb3afec18a5bde11f3d50f6c1a2f98e15272bf925a243fa8690e11d7a), then a guarded fill by the patched bot [`a31cdadf…`](https://stellar.expert/explorer/testnet/tx/a31cdadfac0a13131829da5eff3ea0690784b076a346c3a6568ab16f67ce3337); the stale envelope simulated to `#5` ([record](testnet/demo-20261226T0247Z.md)) | On-chain + simulation (self-deployed pool, official WASM) |
| Guarded vs unguarded, side by side | `cargo test --workspace --offline executed_guard_vs_unguarded -- --nocapture` | Executed in the test VM |
| Invariants and test strength | 19 contract tests (incl. `block_dif` 0..=401 matrix, auction-block mismatch), 19/19 mutants killed | Local + CI |
| Integration with the keeper Blend publishes | `keeper_bot/`: envelope client (jest suite, tolerance parity with the Python CLI checked in CI) and a patch to the auctioneer bot that routes eligible single user-liquidation fills through the guard and blocks incompatible ones (bad-debt and interest auctions, and an explicit operator fallback, stay unguarded); candidate integration, one Testnet run on our own pool, not shown operating on mainnet; the competitor in that run was a CLI `pool.submit`, not a second running bot | Offline, mocked RPC; Testnet 2026-12-25 |
| Earlier runs (2026-12-15, previous instance) | Guarded fill [`39ee23c6…`](https://stellar.expert/explorer/testnet/tx/39ee23c643b260b498ea5010e5d93344228d9aca0db28f592242ecbde5901fa1), competing 60% fill [`0a27364b…`](https://stellar.expert/explorer/testnet/tx/0a27364b18d010ed86457450e0df6e39f4724a631dcdbd15bdae770552d5decd) | On-chain, historical |
| How often keepers actually race on mainnet | `docs/census_2026-12-23.md`, `docs/census_2026-12-23_v2_1.md` (one week, 2026-12-23) | No auction with two or more fillers: contention is not shown. If Fixed v2.1 liquidations gain volume, the guard offers protection there |

## Verify in 5 minutes

Prerequisites: the pinned Rust toolchain, the Stellar CLI and a populated Cargo cache (the first
online build takes longer). Reading the links takes minutes; the build and tests take longer on a
cold machine. Rubric: [official DoraHacks rules](https://dorahacks.io/hackathon/stellar-hacks-full-orbit/rules).

```bash
stellar contract build
sha256sum target/wasm32v1-none/release/blend_fill_guard.wasm   # 998dc91b…94cd
cargo test --workspace --offline                                # 19 passed
cargo test --workspace --offline executed_guard_vs_unguarded -- --nocapture
```

Then open the two Stellar Expert links above. For the bot integration:
`cd keeper_bot && bash scripts/apply_patch.sh /tmp/fillguard-bot-$(date +%s)` (a path that does not
exist yet; Node 22.12 to 24, npm ≥ 11.10, network for the clone).

## What we do not claim

Testnet only; no audit, no mainnet deployment, no external users. The live runs use a
self-deployed pool with the official pool WASM, not the production Blend pool. The one bot run is
not a race between two bots. After an unknown send outcome the bot blocks new fills for that auction
until the hash is resolved, and it needs an operator after each fill. The guard trusts the pool it
calls. The auctioneer bot's own code predates the
hackathon window; of the bot, only our `keeper_bot/` changes are new.
