//! Testnet-only stand-in for an interest filler contract. The auctioneer bot refuses to start
//! unless this contract's `get_owner` is its filler key. It can do nothing else.
#![no_std]

use soroban_sdk::{contract, contractimpl, symbol_short, Address, Env, Symbol};

const OWNER: Symbol = symbol_short!("OWNER");

#[contract]
pub struct TestFiller;

#[contractimpl]
impl TestFiller {
    pub fn __constructor(env: Env, owner: Address) {
        env.storage().instance().set(&OWNER, &owner);
    }

    pub fn get_owner(env: Env) -> Address {
        env.storage().instance().get(&OWNER).unwrap()
    }
}
