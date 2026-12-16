#![no_std]

use soroban_sdk::{
    contract, contracterror, contractevent, contractimpl, contracttype, panic_with_error, vec,
    Address, Env, Map, Vec,
};

// `too_many_arguments` is raised by the ABI the pool contract itself defines; the generated
// client must keep that signature. Nothing here is ours to reshape.
#[allow(clippy::too_many_arguments)]
pub mod blend_pool {
    soroban_sdk::contractimport!(file = "wasm/pool_v2.0.0.wasm");
}

const AUCTION_TYPE_USER_LIQ: u32 = 0;
const REQUEST_TYPE_FILL_USER_LIQ: u32 = 6;

#[contracterror]
#[derive(Copy, Clone, Debug, Eq, PartialEq, PartialOrd, Ord)]
#[repr(u32)]
pub enum GuardError {
    InvalidPercent = 1,
    ExpiredEnvelope = 2,
    AuctionBlockMismatch = 3,
    InvalidBounds = 4,
    CollateralDeltaOutOfBounds = 5,
    LiabilityDeltaOutOfBounds = 6,
    SupplyModified = 7,
    ArithmeticOverflow = 8,
}

#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DeltaBound {
    pub min: i128,
    pub max: i128,
}

#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct FillEnvelope {
    pub pool: Address,
    pub borrower: Address,
    pub expected_auction_block: u32,
    pub max_ledger: u32,
    pub fill_percent: u32,
    pub collateral_bounds: Map<u32, DeltaBound>,
    pub liability_bounds: Map<u32, DeltaBound>,
}

#[contractevent]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct GuardedFillEvent {
    #[topic]
    pub operator: Address,
    #[topic]
    pub pool: Address,
    pub borrower: Address,
    pub auction_block: u32,
    pub fill_percent: u32,
}

#[contract]
pub struct BlendLiquidationFillGuard;

fn validate_bounds_map(env: &Env, bounds: &Map<u32, DeltaBound>, require_positive_min: bool) {
    let mut has_positive_min = false;
    for (_, b) in bounds.iter() {
        if b.min > b.max {
            panic_with_error!(env, GuardError::InvalidBounds);
        }
        if b.min > 0 {
            has_positive_min = true;
        }
    }
    if require_positive_min && !has_positive_min {
        panic_with_error!(env, GuardError::InvalidBounds);
    }
}

fn check_delta_map(
    env: &Env,
    before: &Map<u32, i128>,
    after: &Map<u32, i128>,
    bounds: &Map<u32, DeltaBound>,
    err: GuardError,
) {
    let zero_bound = DeltaBound { min: 0, max: 0 };

    for (k, _) in before.iter() {
        let b = before.get(k).unwrap_or(0);
        let a = after.get(k).unwrap_or(0);
        let delta = a
            .checked_sub(b)
            .unwrap_or_else(|| panic_with_error!(env, GuardError::ArithmeticOverflow));
        let bound = bounds.get(k).unwrap_or(zero_bound.clone());
        if delta < bound.min || delta > bound.max {
            panic_with_error!(env, err);
        }
    }

    for (k, _) in after.iter() {
        if before.contains_key(k) {
            continue;
        }
        let a = after.get(k).unwrap_or(0);
        let bound = bounds.get(k).unwrap_or(zero_bound.clone());
        if a < bound.min || a > bound.max {
            panic_with_error!(env, err);
        }
    }

    for (k, bound) in bounds.iter() {
        if before.contains_key(k) || after.contains_key(k) {
            continue;
        }
        if 0 < bound.min || 0 > bound.max {
            panic_with_error!(env, err);
        }
    }
}

#[contractimpl]
impl BlendLiquidationFillGuard {
    /// Atomically execute a Blend V2 user liquidation auction fill and enforce
    /// signed per-reserve collateral, liability, and supply invariants.
    pub fn guarded_fill(
        env: Env,
        operator: Address,
        envelope: FillEnvelope,
    ) -> blend_pool::Positions {
        operator.require_auth();

        if envelope.fill_percent == 0 || envelope.fill_percent > 100 {
            panic_with_error!(&env, GuardError::InvalidPercent);
        }
        if env.ledger().sequence() > envelope.max_ledger {
            panic_with_error!(&env, GuardError::ExpiredEnvelope);
        }
        validate_bounds_map(&env, &envelope.collateral_bounds, true);
        validate_bounds_map(&env, &envelope.liability_bounds, false);

        let pool = blend_pool::Client::new(&env, &envelope.pool);
        let auction = pool.get_auction(&AUCTION_TYPE_USER_LIQ, &envelope.borrower);
        if auction.block != envelope.expected_auction_block {
            panic_with_error!(&env, GuardError::AuctionBlockMismatch);
        }

        let before = pool.get_positions(&operator);

        let requests: Vec<blend_pool::Request> = vec![
            &env,
            blend_pool::Request {
                request_type: REQUEST_TYPE_FILL_USER_LIQ,
                address: envelope.borrower.clone(),
                amount: envelope.fill_percent as i128,
            },
        ];

        let after = pool.submit(&operator, &operator, &operator, &requests);

        check_delta_map(
            &env,
            &before.collateral,
            &after.collateral,
            &envelope.collateral_bounds,
            GuardError::CollateralDeltaOutOfBounds,
        );
        check_delta_map(
            &env,
            &before.liabilities,
            &after.liabilities,
            &envelope.liability_bounds,
            GuardError::LiabilityDeltaOutOfBounds,
        );
        let empty_bounds: Map<u32, DeltaBound> = Map::new(&env);
        check_delta_map(
            &env,
            &before.supply,
            &after.supply,
            &empty_bounds,
            GuardError::SupplyModified,
        );

        GuardedFillEvent {
            operator,
            pool: envelope.pool,
            borrower: envelope.borrower,
            auction_block: auction.block,
            fill_percent: envelope.fill_percent,
        }
        .publish(&env);

        after
    }
}

#[cfg(test)]
// Fixtures mirror Blend's 7-decimal fixed-point scale, so an amount like 0.75 is written
// `0_7500000` with a leading zero marking the decimal point. That is deliberate; the two
// style lints below only fight this convention inside the fixtures.
#[allow(clippy::zero_prefixed_literal, clippy::inconsistent_digit_grouping)]
mod tests {
    use super::*;
    use soroban_sdk::{
        map,
        testutils::{Address as _, Ledger, MockAuth, MockAuthInvoke},
        token::StellarAssetClient,
        Error as SdkError, IntoVal, String, Symbol,
    };

    mod blend_backstop {
        soroban_sdk::contractimport!(file = "wasm/backstop_v2.0.0.wasm");
    }

    #[contract]
    pub struct MockBackstop;

    #[contractimpl]
    impl MockBackstop {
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
    pub struct MockOracle;

    #[contractimpl]
    impl MockOracle {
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

    fn default_reserve_config(index: u32) -> blend_pool::ReserveConfig {
        blend_pool::ReserveConfig {
            decimals: 7,
            c_factor: 0_7500000,
            l_factor: 0_7500000,
            util: 0_7500000,
            max_util: 0_9500000,
            r_base: 0_0100000,
            r_one: 0_0500000,
            r_two: 0_5000000,
            r_three: 1_5000000,
            reactivity: 0_0000020,
            index,
            supply_cap: 1_000_000_000_0000000,
            enabled: true,
        }
    }

    struct Fixture {
        env: Env,
        pool_id: Address,
        guard_id: Address,
        col_token_id: Address,
        debt_token_id: Address,
        borrower: Address,
        op_a: Address,
        op_b: Address,
        auction_block: u32,
    }

    fn setup_fixture(block_dif: u32) -> Fixture {
        let env = Env::default();
        env.mock_all_auths_allowing_non_root_auth();
        env.ledger().with_mut(|li| {
            li.sequence_number = 1000;
            li.timestamp = 1_700_000_000;
        });

        let admin = Address::generate(&env);
        let backstop_id = env.register(MockBackstop, ());
        let blnd_id = Address::generate(&env);
        let borrower = Address::generate(&env);
        let lender = Address::generate(&env);
        let op_a = Address::generate(&env);
        let op_b = Address::generate(&env);

        let col_token_id = env
            .register_stellar_asset_contract_v2(admin.clone())
            .address();
        let debt_token_id = env
            .register_stellar_asset_contract_v2(admin.clone())
            .address();

        let col_sac = StellarAssetClient::new(&env, &col_token_id);
        let debt_sac = StellarAssetClient::new(&env, &debt_token_id);
        let big = 100_000_0000000i128;
        for addr in [&lender, &borrower, &op_a, &op_b] {
            col_sac.mint(addr, &big);
            debt_sac.mint(addr, &big);
        }

        let oracle_id = env.register(MockOracle, ());
        let oracle = MockOracleClient::new(&env, &oracle_id);
        oracle.set_price(&col_token_id, &1_0000000);
        oracle.set_price(&debt_token_id, &1_0000000);

        let pool_id = env.register(
            blend_pool::WASM,
            (
                admin.clone(),
                String::from_str(&env, "BlendPoolV2"),
                oracle_id.clone(),
                0u32,
                4u32,
                1_0000000i128,
                backstop_id,
                blnd_id,
            ),
        );
        let pool = blend_pool::Client::new(&env, &pool_id);
        pool.queue_set_reserve(&col_token_id, &default_reserve_config(0));
        pool.set_reserve(&col_token_id);
        pool.queue_set_reserve(&debt_token_id, &default_reserve_config(1));
        pool.set_reserve(&debt_token_id);
        pool.set_status(&0u32);

        pool.submit(
            &lender,
            &lender,
            &lender,
            &vec![
                &env,
                blend_pool::Request {
                    request_type: 0,
                    address: debt_token_id.clone(),
                    amount: 50_000_0000000,
                },
            ],
        );
        for op in [&op_a, &op_b] {
            pool.submit(
                op,
                op,
                op,
                &vec![
                    &env,
                    blend_pool::Request {
                        request_type: 2,
                        address: col_token_id.clone(),
                        amount: 10_000_0000000,
                    },
                ],
            );
        }

        pool.submit(
            &borrower,
            &borrower,
            &borrower,
            &vec![
                &env,
                blend_pool::Request {
                    request_type: 2,
                    address: col_token_id.clone(),
                    amount: 1_000_0000000,
                },
                blend_pool::Request {
                    request_type: 4,
                    address: debt_token_id.clone(),
                    amount: 500_0000000,
                },
            ],
        );

        oracle.set_price(&col_token_id, &0_6000000);

        let auction = pool.new_auction(
            &AUCTION_TYPE_USER_LIQ,
            &borrower,
            &vec![&env, debt_token_id.clone()],
            &vec![&env, col_token_id.clone()],
            &100u32,
        );

        env.ledger().with_mut(|li| {
            li.sequence_number = auction.block + block_dif;
            li.timestamp += (block_dif as u64) * 5;
        });

        let guard_id = env.register(BlendLiquidationFillGuard, ());

        Fixture {
            env,
            pool_id,
            guard_id,
            col_token_id,
            debt_token_id,
            borrower,
            op_a,
            op_b,
            auction_block: auction.block,
        }
    }

    fn err_code(e: GuardError) -> SdkError {
        SdkError::from_contract_error(e as u32)
    }

    #[test]
    fn inv1_nested_auth_required_and_control_succeeds() {
        let f = setup_fixture(200);
        let pool = blend_pool::Client::new(&f.env, &f.pool_id);
        let guard = BlendLiquidationFillGuardClient::new(&f.env, &f.guard_id);
        let before = pool.get_positions(&f.op_a).collateral.get(0).unwrap_or(0);

        let env_arg = FillEnvelope {
            pool: f.pool_id.clone(),
            borrower: f.borrower.clone(),
            expected_auction_block: f.auction_block,
            max_ledger: f.auction_block + 200,
            fill_percent: 50,
            collateral_bounds: map![
                &f.env,
                (
                    0u32,
                    DeltaBound {
                        min: 450_0000000,
                        max: 550_0000000
                    }
                )
            ],
            liability_bounds: map![
                &f.env,
                (
                    1u32,
                    DeltaBound {
                        min: 0,
                        max: 300_0000000
                    }
                )
            ],
        };
        let reqs = vec![
            &f.env,
            blend_pool::Request {
                request_type: REQUEST_TYPE_FILL_USER_LIQ,
                address: f.borrower.clone(),
                amount: 50,
            },
        ];

        let after = guard
            .mock_auths(&[MockAuth {
                address: &f.op_a,
                invoke: &MockAuthInvoke {
                    contract: &f.guard_id,
                    fn_name: "guarded_fill",
                    args: (&f.op_a, &env_arg).into_val(&f.env),
                    sub_invokes: &[MockAuthInvoke {
                        contract: &f.pool_id,
                        fn_name: "submit",
                        args: (&f.op_a, &f.op_a, &f.op_a, &reqs).into_val(&f.env),
                        sub_invokes: &[],
                    }],
                },
            }])
            .guarded_fill(&f.op_a, &env_arg);

        let delta = after.collateral.get(0).unwrap_or(0) - before;
        assert!((450_0000000..=550_0000000).contains(&delta));
    }

    #[test]
    fn inv2_and_inv6_frontrun_reverts_collateral_bound_with_full_rollback() {
        let f = setup_fixture(200);
        let pool = blend_pool::Client::new(&f.env, &f.pool_id);
        let guard = BlendLiquidationFillGuardClient::new(&f.env, &f.guard_id);

        pool.submit(
            &f.op_b,
            &f.op_b,
            &f.op_b,
            &vec![
                &f.env,
                blend_pool::Request {
                    request_type: REQUEST_TYPE_FILL_USER_LIQ,
                    address: f.borrower.clone(),
                    amount: 60,
                },
            ],
        );

        let a_before = pool.get_positions(&f.op_a);
        let b_before = pool.get_positions(&f.borrower);
        let auc_before = pool.get_auction(&AUCTION_TYPE_USER_LIQ, &f.borrower);
        let col_res_before = pool.get_reserve(&f.col_token_id);
        let debt_res_before = pool.get_reserve(&f.debt_token_id);

        let envelope = FillEnvelope {
            pool: f.pool_id.clone(),
            borrower: f.borrower.clone(),
            expected_auction_block: f.auction_block,
            max_ledger: f.auction_block + 205,
            fill_percent: 50,
            collateral_bounds: map![
                &f.env,
                (
                    0u32,
                    DeltaBound {
                        min: 450_0000000,
                        max: 550_0000000
                    }
                )
            ],
            liability_bounds: map![
                &f.env,
                (
                    1u32,
                    DeltaBound {
                        min: 0,
                        max: 300_0000000
                    }
                )
            ],
        };

        assert_eq!(
            guard.try_guarded_fill(&f.op_a, &envelope),
            Err(Ok(err_code(GuardError::CollateralDeltaOutOfBounds)))
        );
        assert_eq!(pool.get_positions(&f.op_a), a_before);
        assert_eq!(pool.get_positions(&f.borrower), b_before);
        assert_eq!(
            pool.get_auction(&AUCTION_TYPE_USER_LIQ, &f.borrower),
            auc_before
        );
        assert_eq!(pool.get_reserve(&f.col_token_id), col_res_before);
        assert_eq!(pool.get_reserve(&f.debt_token_id), debt_res_before);
    }

    #[test]
    fn inv3_liability_ceiling_exceeded_reverts_atomically() {
        let f = setup_fixture(200);
        let pool = blend_pool::Client::new(&f.env, &f.pool_id);
        let guard = BlendLiquidationFillGuardClient::new(&f.env, &f.guard_id);
        let a_before = pool.get_positions(&f.op_a);

        // Actual liability delta for 50% fill at block_dif=200 is ~250 DEBT; cap at 200 DEBT
        let envelope = FillEnvelope {
            pool: f.pool_id.clone(),
            borrower: f.borrower.clone(),
            expected_auction_block: f.auction_block,
            max_ledger: f.auction_block + 205,
            fill_percent: 50,
            collateral_bounds: map![
                &f.env,
                (
                    0u32,
                    DeltaBound {
                        min: 1,
                        max: 600_0000000
                    }
                )
            ],
            liability_bounds: map![
                &f.env,
                (
                    1u32,
                    DeltaBound {
                        min: 0,
                        max: 200_0000000
                    }
                )
            ],
        };

        assert_eq!(
            guard.try_guarded_fill(&f.op_a, &envelope),
            Err(Ok(err_code(GuardError::LiabilityDeltaOutOfBounds)))
        );
        assert_eq!(pool.get_positions(&f.op_a), a_before);
    }

    #[test]
    fn inv4_unspecified_liability_reserve_rejected_by_implicit_zero_bound() {
        let f = setup_fixture(200);
        let guard = BlendLiquidationFillGuardClient::new(&f.env, &f.guard_id);

        // Omit reserve 1 from liability_bounds -> implicit [0, 0] rejects non-zero debt acquisition
        let envelope = FillEnvelope {
            pool: f.pool_id.clone(),
            borrower: f.borrower.clone(),
            expected_auction_block: f.auction_block,
            max_ledger: f.auction_block + 205,
            fill_percent: 50,
            collateral_bounds: map![
                &f.env,
                (
                    0u32,
                    DeltaBound {
                        min: 1,
                        max: 600_0000000
                    }
                )
            ],
            liability_bounds: map![&f.env],
        };

        assert_eq!(
            guard.try_guarded_fill(&f.op_a, &envelope),
            Err(Ok(err_code(GuardError::LiabilityDeltaOutOfBounds)))
        );
    }

    #[test]
    fn inv5_rejects_invalid_percent_expired_ledger_and_block_mismatch() {
        let f = setup_fixture(200);
        let guard = BlendLiquidationFillGuardClient::new(&f.env, &f.guard_id);

        let base = FillEnvelope {
            pool: f.pool_id.clone(),
            borrower: f.borrower.clone(),
            expected_auction_block: f.auction_block,
            max_ledger: f.auction_block + 200,
            fill_percent: 50,
            collateral_bounds: map![
                &f.env,
                (
                    0u32,
                    DeltaBound {
                        min: 1,
                        max: 600_0000000
                    }
                )
            ],
            liability_bounds: map![
                &f.env,
                (
                    1u32,
                    DeltaBound {
                        min: 0,
                        max: 300_0000000
                    }
                )
            ],
        };

        for bad_pct in [0u32, 101u32] {
            let mut e = base.clone();
            e.fill_percent = bad_pct;
            assert_eq!(
                guard.try_guarded_fill(&f.op_a, &e),
                Err(Ok(err_code(GuardError::InvalidPercent)))
            );
        }

        let mut expired = base.clone();
        expired.max_ledger = f.auction_block + 199;
        assert_eq!(
            guard.try_guarded_fill(&f.op_a, &expired),
            Err(Ok(err_code(GuardError::ExpiredEnvelope)))
        );

        let mut wrong_block = base.clone();
        wrong_block.expected_auction_block = f.auction_block + 1;
        assert_eq!(
            guard.try_guarded_fill(&f.op_a, &wrong_block),
            Err(Ok(err_code(GuardError::AuctionBlockMismatch)))
        );

        let mut bad_bounds = base.clone();
        bad_bounds.collateral_bounds = map![&f.env, (0u32, DeltaBound { min: 100, max: 50 })];
        assert_eq!(
            guard.try_guarded_fill(&f.op_a, &bad_bounds),
            Err(Ok(err_code(GuardError::InvalidBounds)))
        );

        let mut non_positive_min = base;
        non_positive_min.collateral_bounds = map![
            &f.env,
            (
                0u32,
                DeltaBound {
                    min: 0,
                    max: 600_0000000
                }
            )
        ];
        assert_eq!(
            guard.try_guarded_fill(&f.op_a, &non_positive_min),
            Err(Ok(err_code(GuardError::InvalidBounds)))
        );
    }

    #[test]
    fn boundary_block_difs_and_fill_percents() {
        // Complete mandatory Dutch auction matrix: block_dif 0, 1, 199, 200, 201, 399, 400, 401
        // At block_dif = 0, lot_modifier = 0 so collateral delta is 0 -> rejected by min >= 1
        {
            let f0 = setup_fixture(0);
            let guard0 = BlendLiquidationFillGuardClient::new(&f0.env, &f0.guard_id);
            let env0 = FillEnvelope {
                pool: f0.pool_id.clone(),
                borrower: f0.borrower.clone(),
                expected_auction_block: f0.auction_block,
                max_ledger: f0.auction_block,
                fill_percent: 50,
                collateral_bounds: map![
                    &f0.env,
                    (
                        0u32,
                        DeltaBound {
                            min: 1,
                            max: 2_000_0000000
                        }
                    )
                ],
                liability_bounds: map![
                    &f0.env,
                    (
                        1u32,
                        DeltaBound {
                            min: 0,
                            max: 2_000_0000000
                        }
                    )
                ],
            };
            assert_eq!(
                guard0.try_guarded_fill(&f0.op_a, &env0),
                Err(Ok(err_code(GuardError::CollateralDeltaOutOfBounds)))
            );
        }

        for (block_dif, pct) in [
            (1u32, 50u32),
            (199, 1),
            (200, 99),
            (201, 50),
            (399, 50),
            (400, 100),
            (401, 100),
        ] {
            let f = setup_fixture(block_dif);
            let guard = BlendLiquidationFillGuardClient::new(&f.env, &f.guard_id);
            // Upstream `auction.rs` sets `bid_modifier = 0` once `block_dif >= 400`, so the
            // pool transfers no bid assets and the liability delta is exactly zero there.
            // Enforce that exactly instead of accepting any non-negative delta.
            let liability_bound = if block_dif >= 400 {
                DeltaBound { min: 0, max: 0 }
            } else {
                DeltaBound {
                    min: 0,
                    max: 2_000_0000000,
                }
            };
            let before = blend_pool::Client::new(&f.env, &f.pool_id).get_positions(&f.op_a);
            let envelope = FillEnvelope {
                pool: f.pool_id.clone(),
                borrower: f.borrower.clone(),
                expected_auction_block: f.auction_block,
                max_ledger: f.auction_block + block_dif,
                fill_percent: pct,
                collateral_bounds: map![
                    &f.env,
                    (
                        0u32,
                        DeltaBound {
                            min: 1,
                            max: 2_000_0000000
                        }
                    )
                ],
                liability_bounds: map![&f.env, (1u32, liability_bound)],
            };
            let res = guard.try_guarded_fill(&f.op_a, &envelope);
            assert!(
                res.is_ok(),
                "failed at block_dif={block_dif}, pct={pct}: {res:?}"
            );
            // Independent assertion through the pool (not the guard): the tight [0, 0]
            // bound is honest, so the pool must have moved exactly zero liability.
            let after = blend_pool::Client::new(&f.env, &f.pool_id).get_positions(&f.op_a);
            let liability_delta =
                after.liabilities.get(1).unwrap_or(0) - before.liabilities.get(1).unwrap_or(0);
            if block_dif >= 400 {
                assert_eq!(
                    liability_delta, 0,
                    "block_dif={block_dif} moved liabilities despite a zero bid modifier"
                );
            } else {
                assert!(
                    liability_delta > 0,
                    "block_dif={block_dif} moved no liabilities"
                );
            }
        }
    }

    #[test]
    fn inv1_negative_missing_operator_auth_is_rejected() {
        let f = setup_fixture(200);
        let guard = BlendLiquidationFillGuardClient::new(&f.env, &f.guard_id);
        let envelope = FillEnvelope {
            pool: f.pool_id.clone(),
            borrower: f.borrower.clone(),
            expected_auction_block: f.auction_block,
            max_ledger: f.auction_block + 200,
            fill_percent: 50,
            collateral_bounds: map![
                &f.env,
                (
                    0u32,
                    DeltaBound {
                        min: 1,
                        max: 600_0000000
                    }
                )
            ],
            liability_bounds: map![
                &f.env,
                (
                    1u32,
                    DeltaBound {
                        min: 0,
                        max: 300_0000000
                    }
                )
            ],
        };
        // Explicit empty auth list -> must fail auth check
        let res = guard.mock_auths(&[]).try_guarded_fill(&f.op_a, &envelope);
        assert!(res.is_err());
    }

    #[test]
    fn inv2_and_inv3_exact_min_eq_max_and_one_share_boundaries() {
        // Probe exact deltas on a clean 50% fill at block_dif=200
        let probe = setup_fixture(200);
        let probe_pool = blend_pool::Client::new(&probe.env, &probe.pool_id);
        let b0 = probe_pool.get_positions(&probe.op_a);
        let a0 = probe_pool.submit(
            &probe.op_a,
            &probe.op_a,
            &probe.op_a,
            &vec![
                &probe.env,
                blend_pool::Request {
                    request_type: REQUEST_TYPE_FILL_USER_LIQ,
                    address: probe.borrower.clone(),
                    amount: 50,
                },
            ],
        );
        let exact_c = a0.collateral.get(0).unwrap_or(0) - b0.collateral.get(0).unwrap_or(0);
        let exact_l = a0.liabilities.get(1).unwrap_or(0) - b0.liabilities.get(1).unwrap_or(0);
        assert!(exact_c > 0 && exact_l > 0);

        // Exact [exact_c, exact_c] and [exact_l, exact_l] MUST PASS
        let f_ok = setup_fixture(200);
        let g_ok = BlendLiquidationFillGuardClient::new(&f_ok.env, &f_ok.guard_id);
        let env_ok = FillEnvelope {
            pool: f_ok.pool_id.clone(),
            borrower: f_ok.borrower.clone(),
            expected_auction_block: f_ok.auction_block,
            max_ledger: f_ok.auction_block + 200,
            fill_percent: 50,
            collateral_bounds: map![
                &f_ok.env,
                (
                    0u32,
                    DeltaBound {
                        min: exact_c,
                        max: exact_c
                    }
                )
            ],
            liability_bounds: map![
                &f_ok.env,
                (
                    1u32,
                    DeltaBound {
                        min: exact_l,
                        max: exact_l
                    }
                )
            ],
        };
        assert!(g_ok.try_guarded_fill(&f_ok.op_a, &env_ok).is_ok());

        // One-share boundary violations on collateral min/max and liability min/max
        for (c_bound, l_bound, expected_err) in [
            (
                DeltaBound {
                    min: exact_c + 1,
                    max: exact_c + 10,
                },
                DeltaBound {
                    min: exact_l,
                    max: exact_l,
                },
                GuardError::CollateralDeltaOutOfBounds,
            ),
            (
                DeltaBound {
                    min: 1,
                    max: exact_c - 1,
                },
                DeltaBound {
                    min: exact_l,
                    max: exact_l,
                },
                GuardError::CollateralDeltaOutOfBounds,
            ),
            (
                DeltaBound {
                    min: exact_c,
                    max: exact_c,
                },
                DeltaBound {
                    min: exact_l + 1,
                    max: exact_l + 10,
                },
                GuardError::LiabilityDeltaOutOfBounds,
            ),
            (
                DeltaBound {
                    min: exact_c,
                    max: exact_c,
                },
                DeltaBound {
                    min: 0,
                    max: exact_l - 1,
                },
                GuardError::LiabilityDeltaOutOfBounds,
            ),
        ] {
            let f = setup_fixture(200);
            let g = BlendLiquidationFillGuardClient::new(&f.env, &f.guard_id);
            let e = FillEnvelope {
                pool: f.pool_id.clone(),
                borrower: f.borrower.clone(),
                expected_auction_block: f.auction_block,
                max_ledger: f.auction_block + 200,
                fill_percent: 50,
                collateral_bounds: map![&f.env, (0u32, c_bound)],
                liability_bounds: map![&f.env, (1u32, l_bound)],
            };
            assert_eq!(
                g.try_guarded_fill(&f.op_a, &e),
                Err(Ok(err_code(expected_err)))
            );
        }
    }

    // Minimal malicious/synthetic pool to directly test SupplyModified and removed-key branches
    #[contract]
    pub struct SyntheticPool;

    #[contractimpl]
    impl SyntheticPool {
        pub fn set_mode(env: Env, mode: u32) {
            env.storage()
                .instance()
                .set(&Symbol::new(&env, "mode"), &mode);
        }

        pub fn get_auction(
            env: Env,
            _auction_type: u32,
            _user: Address,
        ) -> blend_pool::AuctionData {
            blend_pool::AuctionData {
                bid: map![&env],
                block: 1000,
                lot: map![&env],
            }
        }

        pub fn get_positions(env: Env, _address: Address) -> blend_pool::Positions {
            let mode: u32 = env
                .storage()
                .instance()
                .get(&Symbol::new(&env, "mode"))
                .unwrap_or(0);
            if mode == 4 {
                // Mode 4: pre-fill collateral sits at the i128 upper limit so that the
                // post-fill delta cannot be represented (must trigger ArithmeticOverflow)
                return blend_pool::Positions {
                    collateral: map![&env, (0u32, i128::MAX)],
                    liabilities: map![&env],
                    supply: map![&env],
                };
            }
            blend_pool::Positions {
                collateral: map![&env, (0u32, 100), (2u32, 50)],
                liabilities: map![&env],
                supply: map![&env, (0u32, 10)],
            }
        }

        pub fn submit(
            env: Env,
            _from: Address,
            _spender: Address,
            _to: Address,
            _requests: Vec<blend_pool::Request>,
        ) -> blend_pool::Positions {
            let mode: u32 = env
                .storage()
                .instance()
                .get(&Symbol::new(&env, "mode"))
                .unwrap_or(0);
            match mode {
                // Mode 1: modifies supply (must trigger SupplyModified)
                1 => blend_pool::Positions {
                    collateral: map![&env, (0u32, 150), (2u32, 50)],
                    liabilities: map![&env],
                    supply: map![&env, (0u32, 11)],
                },
                // Mode 2: removes pre-existing collateral key 2 (delta = -50, unspecified -> [0,0])
                2 => blend_pool::Positions {
                    collateral: map![&env, (0u32, 150)],
                    liabilities: map![&env],
                    supply: map![&env, (0u32, 10)],
                },
                // Mode 3: adds unexpected new collateral reserve 3 (delta = +5, unspecified -> [0,0])
                3 => blend_pool::Positions {
                    collateral: map![&env, (0u32, 150), (2u32, 50), (3u32, 5)],
                    liabilities: map![&env],
                    supply: map![&env, (0u32, 10)],
                },
                // Mode 4: post-fill collateral at the i128 lower limit; MAX -> MIN is
                // not representable, so the guard must fail with ArithmeticOverflow
                4 => blend_pool::Positions {
                    collateral: map![&env, (0u32, i128::MIN)],
                    liabilities: map![&env],
                    supply: map![&env],
                },
                // Mode 5: representable collateral delta with unchanged supply
                5 => blend_pool::Positions {
                    collateral: map![&env, (0u32, 150), (2u32, 50)],
                    liabilities: map![&env],
                    supply: map![&env, (0u32, 10)],
                },
                _ => blend_pool::Positions {
                    collateral: map![&env, (0u32, 150), (2u32, 50), (3u32, 5)],
                    liabilities: map![&env],
                    supply: map![&env, (0u32, 10)],
                },
            }
        }
    }

    #[test]
    fn inv4_supply_modified_removed_key_and_unexpected_new_key_all_rejected() {
        let env = Env::default();
        env.mock_all_auths();
        env.ledger().with_mut(|li| li.sequence_number = 1000);
        let pool_id = env.register(SyntheticPool, ());
        let pool = SyntheticPoolClient::new(&env, &pool_id);
        let guard_id = env.register(BlendLiquidationFillGuard, ());
        let guard = BlendLiquidationFillGuardClient::new(&env, &guard_id);
        let op = Address::generate(&env);
        let borrower = Address::generate(&env);

        let envelope = FillEnvelope {
            pool: pool_id.clone(),
            borrower,
            expected_auction_block: 1000,
            max_ledger: 1000,
            fill_percent: 50,
            collateral_bounds: map![&env, (0u32, DeltaBound { min: 10, max: 100 })],
            liability_bounds: map![&env],
        };

        pool.set_mode(&1u32);
        assert_eq!(
            guard.try_guarded_fill(&op, &envelope),
            Err(Ok(err_code(GuardError::SupplyModified)))
        );

        pool.set_mode(&2u32);
        assert_eq!(
            guard.try_guarded_fill(&op, &envelope),
            Err(Ok(err_code(GuardError::CollateralDeltaOutOfBounds)))
        );

        pool.set_mode(&3u32);
        assert_eq!(
            guard.try_guarded_fill(&op, &envelope),
            Err(Ok(err_code(GuardError::CollateralDeltaOutOfBounds)))
        );
    }

    #[test]
    fn i128_delta_overflow_is_rejected_with_arithmetic_overflow() {
        // A huge pre-fill balance and an i128::MIN post-fill balance make the signed
        // collateral delta unrepresentable. The guard must fail closed with its own
        // ArithmeticOverflow code instead of letting a wrapped/saturated/zeroed delta
        // be compared against the caller's bounds.
        let env = Env::default();
        env.mock_all_auths();
        env.ledger().with_mut(|li| li.sequence_number = 1000);
        let pool_id = env.register(SyntheticPool, ());
        let pool = SyntheticPoolClient::new(&env, &pool_id);
        let guard_id = env.register(BlendLiquidationFillGuard, ());
        let guard = BlendLiquidationFillGuardClient::new(&env, &guard_id);
        let op = Address::generate(&env);
        let borrower = Address::generate(&env);

        let envelope = FillEnvelope {
            pool: pool_id.clone(),
            borrower,
            expected_auction_block: 1000,
            max_ledger: 1000,
            fill_percent: 50,
            // min > 0 keeps the bounds map valid, so the only failure left is the delta
            collateral_bounds: map![
                &env,
                (
                    0u32,
                    DeltaBound {
                        min: 1,
                        max: i128::MAX
                    }
                )
            ],
            liability_bounds: map![&env],
        };

        pool.set_mode(&4u32);
        assert_eq!(
            guard.try_guarded_fill(&op, &envelope),
            Err(Ok(err_code(GuardError::ArithmeticOverflow)))
        );

        // Control: the same bounds and the same guard accept a representable delta,
        // so the previous failure is caused by the overflow, not by the bounds.
        pool.set_mode(&5u32);
        assert!(guard.try_guarded_fill(&op, &envelope).is_ok());
    }

    #[test]
    fn compiled_guard_wasm_integration_against_pinned_blend_wasm() {
        const GUARD_WASM: &[u8] =
            include_bytes!("../../../target/wasm32v1-none/release/blend_fill_guard.wasm");

        let f = setup_fixture(200);
        let pool = blend_pool::Client::new(&f.env, &f.pool_id);
        let wasm_guard_id = f.env.register(GUARD_WASM, ());
        let guard = BlendLiquidationFillGuardClient::new(&f.env, &wasm_guard_id);

        pool.submit(
            &f.op_b,
            &f.op_b,
            &f.op_b,
            &vec![
                &f.env,
                blend_pool::Request {
                    request_type: REQUEST_TYPE_FILL_USER_LIQ,
                    address: f.borrower.clone(),
                    amount: 60,
                },
            ],
        );

        let a_before = pool.get_positions(&f.op_a);
        let envelope = FillEnvelope {
            pool: f.pool_id.clone(),
            borrower: f.borrower.clone(),
            expected_auction_block: f.auction_block,
            max_ledger: f.auction_block + 200,
            fill_percent: 50,
            collateral_bounds: map![
                &f.env,
                (
                    0u32,
                    DeltaBound {
                        min: 450_0000000,
                        max: 550_0000000
                    }
                )
            ],
            liability_bounds: map![
                &f.env,
                (
                    1u32,
                    DeltaBound {
                        min: 0,
                        max: 300_0000000
                    }
                )
            ],
        };

        assert_eq!(
            guard.try_guarded_fill(&f.op_a, &envelope),
            Err(Ok(err_code(GuardError::CollateralDeltaOutOfBounds)))
        );
        assert_eq!(pool.get_positions(&f.op_a), a_before);

        // Success path through the same compiled WASM guard: with bounds that accept the
        // remaining auction, the guard must return Ok and actually move positions. Without
        // this, a WASM-only regression that rejected every fill would still pass above.
        let accepting = FillEnvelope {
            pool: f.pool_id.clone(),
            borrower: f.borrower.clone(),
            expected_auction_block: f.auction_block,
            max_ledger: f.auction_block + 200,
            fill_percent: 100,
            collateral_bounds: map![
                &f.env,
                (
                    0u32,
                    DeltaBound {
                        min: 1,
                        max: i128::MAX
                    }
                )
            ],
            liability_bounds: map![
                &f.env,
                (
                    1u32,
                    DeltaBound {
                        min: 0,
                        max: i128::MAX
                    }
                )
            ],
        };
        let after = guard
            .try_guarded_fill(&f.op_a, &accepting)
            .expect("invocation must complete")
            .expect("compiled guard must accept a fill inside the declared bounds");
        assert_ne!(after.collateral, a_before.collateral);
        assert_eq!(pool.get_positions(&f.op_a), after);
    }

    #[test]
    fn multi_reserve_dust_rounding_enforces_independent_per_reserve_bounds() {
        let env = Env::default();
        env.mock_all_auths_allowing_non_root_auth();
        env.ledger().with_mut(|li| {
            li.sequence_number = 1000;
            li.timestamp = 1_700_000_000;
        });

        let admin = Address::generate(&env);
        let backstop_id = env.register(MockBackstop, ());
        let blnd_id = Address::generate(&env);
        let borrower = Address::generate(&env);
        let lender = Address::generate(&env);
        let op_a = Address::generate(&env);

        let col0 = env
            .register_stellar_asset_contract_v2(admin.clone())
            .address();
        let col1 = env
            .register_stellar_asset_contract_v2(admin.clone())
            .address();
        let debt2 = env
            .register_stellar_asset_contract_v2(admin.clone())
            .address();
        let debt3 = env
            .register_stellar_asset_contract_v2(admin.clone())
            .address();

        let big = 100_000_0000000i128;
        for tok in [&col0, &col1, &debt2, &debt3] {
            let sac = StellarAssetClient::new(&env, tok);
            for u in [&lender, &borrower, &op_a] {
                sac.mint(u, &big);
            }
        }

        let oracle_id = env.register(MockOracle, ());
        let oracle = MockOracleClient::new(&env, &oracle_id);
        for tok in [&col0, &col1, &debt2, &debt3] {
            oracle.set_price(tok, &1_0000000);
        }

        let pool_id = env.register(
            blend_pool::WASM,
            (
                admin.clone(),
                String::from_str(&env, "MultiReservePool"),
                oracle_id.clone(),
                0u32,
                6u32,
                1_0000000i128,
                backstop_id,
                blnd_id,
            ),
        );
        let pool = blend_pool::Client::new(&env, &pool_id);
        for (idx, tok) in [(&col0), (&col1), (&debt2), (&debt3)].iter().enumerate() {
            pool.queue_set_reserve(tok, &default_reserve_config(idx as u32));
            pool.set_reserve(tok);
        }
        pool.set_status(&0u32);

        // Lender supplies both debt reserves; op_a supplies collateral cushion
        pool.submit(
            &lender,
            &lender,
            &lender,
            &vec![
                &env,
                blend_pool::Request {
                    request_type: 0,
                    address: debt2.clone(),
                    amount: 50_000_0000000,
                },
                blend_pool::Request {
                    request_type: 0,
                    address: debt3.clone(),
                    amount: 50_000_0000000,
                },
            ],
        );
        pool.submit(
            &op_a,
            &op_a,
            &op_a,
            &vec![
                &env,
                blend_pool::Request {
                    request_type: 2,
                    address: col0.clone(),
                    amount: 10_000_0000000,
                },
            ],
        );

        // Borrower has 2 collateral reserves (odd/dust amounts) and 2 debt reserves (odd/dust amounts)
        pool.submit(
            &borrower,
            &borrower,
            &borrower,
            &vec![
                &env,
                blend_pool::Request {
                    request_type: 2,
                    address: col0.clone(),
                    amount: 503_0000007,
                },
                blend_pool::Request {
                    request_type: 2,
                    address: col1.clone(),
                    amount: 507_0000013,
                },
                blend_pool::Request {
                    request_type: 4,
                    address: debt2.clone(),
                    amount: 251_0000003,
                },
                blend_pool::Request {
                    request_type: 4,
                    address: debt3.clone(),
                    amount: 253_0000009,
                },
            ],
        );

        // Price crash on both collaterals -> unhealthy
        oracle.set_price(&col0, &0_6000000);
        oracle.set_price(&col1, &0_6000000);

        let auction = pool.new_auction(
            &AUCTION_TYPE_USER_LIQ,
            &borrower,
            &vec![&env, debt2.clone(), debt3.clone()],
            &vec![&env, col0.clone(), col1.clone()],
            &100u32,
        );

        // Advance to block_dif = 199 (99.5% lot modifier, 100% bid modifier) and fill 1% (maximizes rounding dust)
        env.ledger().with_mut(|li| {
            li.sequence_number = auction.block + 199;
            li.timestamp += 199 * 5;
        });

        let guard_id = env.register(BlendLiquidationFillGuard, ());
        let guard = BlendLiquidationFillGuardClient::new(&env, &guard_id);

        // Tightly reject if reserve 1 is omitted (implicit [0,0] rejects non-zero col1 acquisition)
        let omit_col1 = FillEnvelope {
            pool: pool_id.clone(),
            borrower: borrower.clone(),
            expected_auction_block: auction.block,
            max_ledger: auction.block + 199,
            fill_percent: 1,
            collateral_bounds: map![
                &env,
                (
                    0u32,
                    DeltaBound {
                        min: 1,
                        max: 100_0000000
                    }
                )
            ],
            liability_bounds: map![
                &env,
                (
                    2u32,
                    DeltaBound {
                        min: 0,
                        max: 100_0000000
                    }
                ),
                (
                    3u32,
                    DeltaBound {
                        min: 0,
                        max: 100_0000000
                    }
                )
            ],
        };
        assert_eq!(
            guard.try_guarded_fill(&op_a, &omit_col1),
            Err(Ok(err_code(GuardError::CollateralDeltaOutOfBounds)))
        );

        // Accept when all 4 reserves are explicitly bounded under dust rounding
        let full_multi = FillEnvelope {
            pool: pool_id.clone(),
            borrower: borrower.clone(),
            expected_auction_block: auction.block,
            max_ledger: auction.block + 199,
            fill_percent: 1,
            collateral_bounds: map![
                &env,
                (
                    0u32,
                    DeltaBound {
                        min: 1,
                        max: 10_0000000
                    }
                ),
                (
                    1u32,
                    DeltaBound {
                        min: 1,
                        max: 10_0000000
                    }
                )
            ],
            liability_bounds: map![
                &env,
                (
                    2u32,
                    DeltaBound {
                        min: 1,
                        max: 10_0000000
                    }
                ),
                (
                    3u32,
                    DeltaBound {
                        min: 1,
                        max: 10_0000000
                    }
                )
            ],
        };
        let after = guard.guarded_fill(&op_a, &full_multi);
        assert!(after.collateral.get(1).unwrap_or(0) > 0);
        assert!(after.liabilities.get(2).unwrap_or(0) > 0);
        assert!(after.liabilities.get(3).unwrap_or(0) > 0);
    }
}
