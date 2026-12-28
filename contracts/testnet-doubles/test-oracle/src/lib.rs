//! Testnet-only price oracle for the demo pool, mirroring `MockOracle` in the fill-guard tests.
//! Anyone can call `set_price`: never use it for anything that holds value.
#![no_std]

use soroban_sdk::{contract, contractimpl, contracttype, Address, Env, Symbol};

#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum OracleAsset {
    Stellar(Address),
    Other(Symbol),
}

#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PriceData {
    pub price: i128,
    pub timestamp: u64,
}

#[contract]
pub struct TestOracle;

#[contractimpl]
impl TestOracle {
    pub fn set_price(env: Env, asset: Address, price: i128) {
        env.storage()
            .persistent()
            .set(&OracleAsset::Stellar(asset), &price);
    }

    pub fn decimals(_env: Env) -> u32 {
        7
    }

    pub fn lastprice(env: Env, asset: OracleAsset) -> Option<PriceData> {
        let price: i128 = env.storage().persistent().get(&asset)?;
        Some(PriceData {
            price,
            timestamp: env.ledger().timestamp(),
        })
    }
}
