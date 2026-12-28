# Architecture and security model

[Project overview](../README.md) · [Results](RESULTS.md) · [Reproduce](REPRODUCE.md)

The guard protects a keeper against a changed liquidation auction between simulation and execution.
It is not a new pool, a profit predictor or a general-purpose shield against a malicious pool.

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

## Keeper and contract boundary

The client computes share deltas from simulations; the contract checks actual position deltas inside
one invocation. The TypeScript client, CLI and contract use canonical bounds; an unspecified
reserve has implicit zero bounds. The guard protects eligible user-liquidation fills only.
For the details of the bot's same-ledger snapshots, blocked routes, unknown send outcomes and
manual unwinding, see [operator reference](../keeper_bot/OPERATOR_REFERENCE.md).

```mermaid
flowchart LR
    A[Plan liquidation] --> B[Same-ledger snapshot and simulation]
    B --> C[Build envelope]
    C --> D[Verify auction identity and expiry]
    D --> E[Snapshot positions]
    E --> F[Blend pool submit]
    F --> G[Check delta bounds and supply]
    G -->|Inside bounds| H[Accept]
    G -->|Violation| I[Revert invocation]
```
