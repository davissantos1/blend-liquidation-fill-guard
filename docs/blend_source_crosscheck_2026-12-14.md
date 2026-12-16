# Blend V2 source cross-check — `blend_fill_guard` (2026-12-14)

construtor: Operador (OpenCode)
revisor: Muse

Read-only cross-check of the three upstream facts the guard hard-codes, against the
exact Blend release the tests import as a fixture.

## Pinned upstream reference

| Item | Value |
|---|---|
| Repository | `blend-capital/blend-contracts-v2` |
| Tag | `v2.0.0_pool_cli22.0.1` |
| Tag commit | `c19abee5b9be4f49e0cda9057e87d343e5dcc095` |
| Pool fixture imported by the tests | `contracts/fill-guard/wasm/pool_v2.0.0.wasm`, `sha256=a41fc53d6753b6c04eb15b021c55052366a4c8e0e21bc72700f461264ec1350e` |
| Backstop fixture | `contracts/fill-guard/wasm/backstop_v2.0.0.wasm`, `sha256=c1f4502a757e25c611f5a159bc1ab0eef64085adac6c68123dca66e87faffbc2` |

Files fetched once over HTTPS (GitHub raw at the tag) for this check; the test suite
itself stays offline and uses only the vendored WASM fixtures.

## 1. `AUCTION_TYPE_USER_LIQ = 0`

`pool/src/auctions/auction.rs` (tag `v2.0.0_pool_cli22.0.1`), lines 17–33:

```rust
#[repr(u32)]
pub enum AuctionType {
    UserLiquidation = 0,
    BadDebtAuction = 1,
    InterestAuction = 2,
}
```

`AuctionType::from_u32` maps `0 => UserLiquidation`, so the guard's
`const AUCTION_TYPE_USER_LIQ: u32 = 0` matches the ABI value the pool accepts in
`get_auction`.

## 2. `REQUEST_TYPE_FILL_USER_LIQ = 6`

`pool/src/pool/actions.rs`, lines 23–34:

```rust
pub enum RequestType {
    Supply = 0,
    Withdraw = 1,
    SupplyCollateral = 2,
    WithdrawCollateral = 3,
    Borrow = 4,
    Repay = 5,
    FillUserLiquidationAuction = 6,
    FillBadDebtAuction = 7,
    FillInterestAuction = 8,
    DeleteLiquidationAuction = 9,
}
```

`FillUserLiquidationAuction = 6` matches `const REQUEST_TYPE_FILL_USER_LIQ: u32 = 6`.
`from_u32` rejects any value outside `0..=9`, so the mutant `M06` (request type `7`,
i.e. a bad-debt fill) is a different but valid request, which is why several tests
fail at once instead of the pool rejecting the call outright.

## 3. `block_dif` semantics and the `0, 1, 199, 200, 201, 399, 400, 401` matrix

`pool/src/auctions/auction.rs`, lines 209–227:

```rust
let per_block_scalar: i128 = 0_0050000; // modifier moves 0.5% every block
let block_dif = i128(e.ledger().sequence() - auction_data.block);
if block_dif > 200 {
    // lot 100%, bid scaling down from 100% to 0%
    lot_modifier = SCALAR_7;
    if block_dif < 400 {
        bid_modifier = SCALAR_7 - (block_dif - 200) * per_block_scalar;
    } else {
        bid_modifier = 0;
    }
} else {
    // lot scaling from 0% to 100%, bid 100%
    lot_modifier = block_dif * per_block_scalar;
    bid_modifier = SCALAR_7;
}
```

| `block_dif` | `lot_modifier` | `bid_modifier` | Consequence asserted by `boundary_block_difs_and_fill_percents` |
|---:|---:|---:|---|
| 0 | 0% | 100% | lot empty → collateral delta 0 → rejected by `min >= 1` (`CollateralDeltaOutOfBounds`) |
| 1 | 0.5% | 100% | positive collateral delta, fill succeeds |
| 199 | 99.5% | 100% | positive collateral delta, fill succeeds |
| 200 | 100% | 100% | full lot, full bid |
| 201 | 100% | 99.5% | full lot, bid starts decaying |
| 399 | 100% | 0.5% | full lot, almost no bid |
| 400 | 100% | 0% | full lot, zero bid → liability delta exactly 0 (asserted as `[0, 0]`) |
| 401 | 100% | 0% | same as 400; the guard must not reject a fill the pool still honours |

The test's liability bound for `block_dif` `400`/`401` is therefore the tight `[0, 0]`
(round-4 N01 tightening), not the earlier wide `[0, max]`: the pool transfers no bid
assets, so the liability delta is exactly zero and the supply map is untouched. Rows
below `400` keep the wide bound and must show a strictly positive delta. The guard adds no `block_dif` limit of
its own; it only requires `expected_auction_block` to match the live auction block.

## Residual risk

- The cross-check is textual against the tagged sources; it does not decompile the
  vendored WASM to re-derive the same constants. The fixture hash is pinned in the README
  and in `TESTNET_DEPLOYMENT.md`, but `contractimport!` itself does not verify that hash at
  build time, so an accidental fixture swap would only be caught by that documented pin.
- The pool also rejects some fills for unrelated reasons (health, backstop status);
  the guard treats any pool panic as a failed guarded call, which is the intended
  fail-closed behaviour.
