//! Testnet-only backstop stub for the demo pool, mirroring `MockBackstop` in the fill-guard
//! tests. It holds nothing and reports fixed pool data. It also carries the two ledger entries the
//! auctioneer bot reads from the backstop LP token (`AllRecordData`, `TotalShares`), so the bot can
//! start; the LP valuation is made up and plays no part in a user liquidation.
#![no_std]
// Same 7-decimal literal convention as the fill-guard fixtures.
#![allow(clippy::inconsistent_digit_grouping)]

use soroban_sdk::{contract, contractimpl, contracttype, map, Address, Env};

// The generated client mirrors the backstop ABI, which is not ours to reshape.
#[allow(clippy::too_many_arguments)]
mod blend_backstop {
    soroban_sdk::contractimport!(file = "../../fill-guard/wasm/backstop_v2.0.0.wasm");
}

#[contracttype]
#[derive(Clone)]
pub enum LpKey {
    AllRecordData,
    TotalShares,
}

#[contracttype]
#[derive(Clone)]
pub struct LpRecord {
    pub balance: i128,
}

#[contract]
pub struct TestBackstop;

#[contractimpl]
impl TestBackstop {
    pub fn __constructor(env: Env, blnd: Address, usdc: Address) {
        let records = map![
            &env,
            (
                blnd,
                LpRecord {
                    balance: 1_000_000_0000000
                }
            ),
            (
                usdc,
                LpRecord {
                    balance: 1_000_000_0000000
                }
            )
        ];
        env.storage()
            .persistent()
            .set(&LpKey::AllRecordData, &records);
        env.storage()
            .persistent()
            .set(&LpKey::TotalShares, &1_000_000_0000000i128);
    }

    pub fn pool_data(_env: Env, _pool: Address) -> blend_backstop::PoolBackstopData {
        blend_backstop::PoolBackstopData {
            blnd: 1_000_000_0000000,
            q4w_pct: 0,
            shares: 1_000_000_0000000,
            token_spot_price: 1_0000000,
            tokens: 1_000_000_0000000,
            usdc: 1_000_000_0000000,
        }
    }
}
