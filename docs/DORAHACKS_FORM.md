# DoraHacks submission form

> **Ready for the owner, not yet submitted.** Before pasting: publish the public repository from the
> push set, check field names and limits against the official form, and fill the **[owner]** fields.
> A field with no real value stays empty.

Field-by-field text for the DoraHacks BUIDL form. Facts left to the submitter are marked **[owner]**.

## Project name

Blend Liquidation Fill Guard

## Tagline (one line, ≤ 140 chars)

Atomic share-delta guard for Blend V2 liquidation fills, with opt-in auctioneer-bot integration.

## Description (short, ~ 60 words)

Blend V2's liquidation `fill()` accepts only a percentage. A keeper who simulates a fill and
broadcasts it can land on an auction another keeper already shrank, receiving a different
collateral/liability mix with no revert. Blend Liquidation Fill Guard is a Soroban contract
that wraps the same permissionless `submit` in one atomic call and enforces per-reserve
collateral/liability share bounds, the expected auction block and supply invariance. An opt-in
patch brings it to Blend's official auctioneer bot.

## Description (long, Markdown)

**Blend Liquidation Fill Guard** protects Blend V2 liquidation keepers from frontrun lots.

**Problem.** In `blend-capital/blend-contracts-v2` (`pool/src/auctions/auction.rs`), `fill()`
takes only `percent_filled` (`1..=100`). It has no `expected_auction_block`, no minimum
collateral delta and no maximum liability delta. Simulating and then broadcasting is
therefore two separate steps: a competing keeper can fill part of the same auction in
between, and the unchanged transaction still succeeds against the smaller remaining auction —
at a materially different collateral/liability mix. Nothing in the protocol reverts that.

**What it does.** `BlendLiquidationFillGuard::guarded_fill(operator, envelope)` executes the
existing permissionless `submit(FillUserLiquidationAuction)` inside one atomic Soroban
invocation. Before calling the pool it checks `1 <= fill_percent <= 100`, the `max_ledger`
expiry, that each bound map is well-formed, and that `pool.get_auction(0, borrower).block`
equals `expected_auction_block`. It snapshots `pool.get_positions(operator)` before and
after, and for every reserve (unspecified reserves get an implicit `[0, 0]` bound) enforces
`min <= collateral_delta <= max`, `min <= liability_delta <= max` and
`supply_after == supply_before`. Any violation reverts the whole invocation with a typed
`GuardError`; no unwanted inventory is acquired.

**Why it is useful.** The pattern is standard DeFi slippage protection (`amountOutMin`), but
Blend V2's user-liquidation entry point has no equivalent. Re-simulation cannot bind the
check to inclusion; a retry loop reacts only after the changed fill landed; patching the pool
needs a protocol upgrade and migration; private submission asserts nothing about the
resulting position deltas. The guard is a narrow, atomic layer a keeper can put in front of
trusted, compatible Blend V2 pools (the threat model trusts the pool it calls), with no Blend
upgrade or migration.

**Integration with Blend's official keeper.** `keeper_bot/` adds an opt-in guard to the
auctioneer bot Blend publishes (patch against its pinned commit, applied and tested by
`keeper_bot/scripts/apply_patch.sh`). A single user-liquidation fill is snapshotted on one
ledger, wrapped in an envelope and sent through `guarded_fill`; a fill the guard cannot wrap
is blocked unless the operator explicitly allows a fallback, and guarded fills are recorded with
a reconciliation status and never unwound automatically. Interest and bad-debt auctions keep the
bot's original, unguarded route. This is a candidate integration, not shown operating on mainnet. The auctioneer bot's own code predates the hackathon window; of the bot, only our
`keeper_bot/` changes are new. The patch is tested
offline with the bot's suite and mocked RPC; one Testnet run on our own pool, with a competing CLI fill,
is recorded in [the run record](https://github.com/davissantos1/blend-liquidation-fill-guard/blob/main/docs/testnet/demo-20261226T0247Z.md).

**Deployment (Stellar Testnet, 2026-12-25).**

- Repository: https://github.com/davissantos1/blend-liquidation-fill-guard (public, MIT)
- Guard contract: `CCEP4QHTXW6VVREPGVTNJDQXMUIHPCYLIUAXOTW4GWB5V6B3DMPRGJYJ`
- Deploy TX: `ab815a98dce49111853708159e26ad777f3806594666ac709a37176e1b8bbfdf`
- Deployed WASM: 6,664 bytes, `sha256=998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd`, fetched back from the network
  and matching the build ([record](https://github.com/davissantos1/blend-liquidation-fill-guard/blob/main/docs/testnet/redeploy-20261226T022757Z.I8sgur.md)).

**Live run (2026-12-25).** On our own Testnet pool running the official `pool_v2.0.0.wasm` (test
oracle, backstop and assets; not the production Blend pool): a competing 50% `pool.submit`
`36377cedb3afec18a5bde11f3d50f6c1a2f98e15272bf925a243fa8690e11d7a` landed; the envelope frozen before it then simulated to `Error(Contract, #5)`; Blend's
official auctioneer bot with our patch then filled through the guard in
`a31cdadfac0a13131829da5eff3ea0690784b076a346c3a6568ab16f67ce3337`. That fill reconciled as `differs` (collateral 0.57% above plan, inside
the envelope). One auction, one running bot: the competitor was a CLI call
([record](https://github.com/davissantos1/blend-liquidation-fill-guard/blob/main/docs/testnet/demo-20261226T0247Z.md)).

**Impact (worked example).** From the pinned upstream `scale_auction` formula and the earlier
2026-12-15 transactions, the 20% fill at ledger `6270319` delivered `110.0` collateral shares for `100.0`
debt shares. After the competing 60% fill at ledger `6270321` (leaving `320.0 / 160.0`), a second 20%
fill simulated on the initial lot at `block_dif=110` (expecting `110.0` / `100.0`) and
arriving at `6270321` after both prior fills would deliver `35.84` collateral shares for
`32.0` debt shares — `74.16` fewer collateral shares (`67.4%`) and `68.0%` less debt. Bounds derived
from the pre-frontrun simulation reject that delivery with `CollateralDeltaOutOfBounds`; the
separate post-frontrun CLI simulation (`--send=no`) in `TESTNET_DEPLOYMENT.md` used a 50% envelope and
returned `Error(Contract, #5)`. The same sequence is replayed offline in the test VM against
the pinned official pool WASM: the unguarded 20% fill lands at `35.84` / `32.0`, while the
guarded envelope reverts with `#5` and leaves operator, borrower, reserve and auction state
unchanged; the percentages are specific
to this seeded auction and two-block gap.

**Verification.** `stellar contract build`, `cargo test --workspace --offline` (19/19 tests,
including a compiled-WASM test against the pinned Blend pool WASM, the auction-block
mismatch revert test and the executed guarded-versus-unguarded replay) and
`PYTHONPATH=. python3 -m unittest fillguard_cli/test_fillguard.py -v` (20/20 CLI tests),
`python3 scripts/mutation_check.py` (19/19 mutants killed). `cargo fmt --check` clean,
`cargo clippy --workspace --all-targets --offline` 0 warnings. The CLI
`fillguard_cli/fillguard.py` (stdlib only) takes simulated share deltas as input flags,
widens them with a tolerance, simulates by default (`--send=no`), and broadcasts only with
an explicit `--broadcast` flag.

**Limits.** Testnet only; no independent audit, no mainnet deployment, no external users and
no user interviews. A one-week mainnet census (2026-12-23, `scripts/blend_auction_census.py`) found
1 user-liquidation auction, on Fixed v2.1, with a single filler, and none with two or more fillers, so
contention is not shown. If Fixed v2.1 liquidations gain volume, the guard offers protection. `docs/VERIFICATION_2026-12-18.md` records
current local command results. The
threat model is a racing operator, not a Byzantine pool: the guard trusts the pool it calls.
The end-to-end proof uses a self-deployed Testnet pool loading the pinned official
`pool_v2.0.0.wasm`. Clean lint and mutation scores are not an audit.

## Track / prizes

Stellar Hacks: Full Orbit — build described above. [owner confirms selection in the form]

## GitHub repository

https://github.com/davissantos1/blend-liquidation-fill-guard

## Contract IDs / transaction hashes

- Guard contract (Testnet, 2026-12-25): `CCEP4QHTXW6VVREPGVTNJDQXMUIHPCYLIUAXOTW4GWB5V6B3DMPRGJYJ`
- Demo pool (our own instance): `CD2LY3LOQGQV6MEVGFT67JTNOOKE2SNLZTYRARFGRZG2XWE5QTLWTXUV`
- Guard deploy TX: `ab815a98dce49111853708159e26ad777f3806594666ac709a37176e1b8bbfdf`
- Competing 50% `pool.submit` (CLI, not a second running bot): `36377cedb3afec18a5bde11f3d50f6c1a2f98e15272bf925a243fa8690e11d7a`
- Debt-asset release by the guarded account before its fill: `c425d24cc4fa8e58dc1730b757f7d5007aa0e75cf9299399050d3440fe3387a5`
- Patched auctioneer bot, guarded fill: `a31cdadfac0a13131829da5eff3ea0690784b076a346c3a6568ab16f67ce3337`
- Earlier instance, historical (2026-12-15): contract `CA4V2WKTDEFE2DDBN67VTEO2DBLLCXMPPZPY4KR7QRGNOC4JIEHFXUFD`; guarded fill
  `39ee23c643b260b498ea5010e5d93344228d9aca0db28f592242ecbde5901fa1`; competing fill
  `0a27364b18d010ed86457450e0df6e39f4724a631dcdbd15bdae770552d5decd`

## Demo video

Optional. **[owner]** `<VIDEO_URL>` only once the video is uploaded, following `docs/VIDEO_SCRIPT.md`.
Otherwise leave the field empty; do not paste the script as a video.

## Team / identity / eligibility / tax

**[owner]** — the submitter fills identity, team, eligibility and tax fields; no such facts
are recorded in this repository.

## Tags

Stellar, Soroban, Rust, TypeScript, DeFi, liquidation, MEV, Blend, keeper
