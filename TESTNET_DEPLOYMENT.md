# Stellar Testnet deployment — Blend Liquidation Fill Guard

**Current instance (2026-12-25):** guard `CCEP4QHTXW6VVREPGVTNJDQXMUIHPCYLIUAXOTW4GWB5V6B3DMPRGJYJ`; see
[Runs of 2026-12-25](#runs-of-2026-12-25-2026-12-26-utc). The rest of this first section describes
the earlier instance.

- **Deployed:** 2026-12-15 01:19 UTC
- **Network:** Stellar Testnet (`Test SDF Network ; September 2015`)
- **Guard contract:** `CA4V2WKTDEFE2DDBN67VTEO2DBLLCXMPPZPY4KR7QRGNOC4JIEHFXUFD`
- **WASM:** 6,664 bytes; SHA-256 `998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd`
- **Upload transaction:** [`a8266e03…`](https://stellar.expert/explorer/testnet/tx/a8266e036049ba90dcde266a783ee02904627aa68cfe9778215f3779d3c4079a)
- **Deploy transaction:** [`2a4be54a…`](https://stellar.expert/explorer/testnet/tx/2a4be54ad4c142466092072233083937079c319136fdf6ed828f4041c5588609)
- **Contract explorer:** [Stellar Lab](https://lab.stellar.org/r/testnet/contract/CA4V2WKTDEFE2DDBN67VTEO2DBLLCXMPPZPY4KR7QRGNOC4JIEHFXUFD)

## Live test scenario

The guard was exercised against a self-deployed Testnet pool running the pinned official
`pool_v2.0.0.wasm`. The pool is not the production Blend pool. Its oracle, backstop, assets
and auction were also deployed or seeded for this scenario.

| Step | Result | Transaction |
|---|---|---|
| Auction created after collateral price changed from $1.00 to $0.60; block 6,270,209 | Active auction with 1,000 collateral shares and 500 debt shares | [`1d6f96c7…`](https://stellar.expert/explorer/testnet/tx/1d6f96c7da3c03e62b5c8d25671110c3405b89cdc6efd943e77eec826e034336) |
| Guarded 20% fill | On-chain success; +110 collateral shares, +100 debt shares; `GuardedFillEvent` emitted | [`39ee23c6…`](https://stellar.expert/explorer/testnet/tx/39ee23c643b260b498ea5010e5d93344228d9aca0db28f592242ecbde5901fa1) |
| Competing direct 60% fill | On-chain success; +268.8 collateral shares, +240 debt shares | [`0a27364b…`](https://stellar.expert/explorer/testnet/tx/0a27364b18d010ed86457450e0df6e39f4724a631dcdbd15bdae770552d5decd) |
| Guarded fill against changed inventory | RPC simulation rejected with `Error(Contract, #5)`; no transaction was submitted | Read-only `--send=no` simulation |

The equivalent offline replay against the pinned pool WASM shows an unguarded late fill
delivering 35.84 collateral shares and 32 debt shares, compared with 110 and 100 before the
competing fill. The guarded envelope reverts and leaves the simulated state unchanged. These
values describe this seeded auction and timing gap.

## Current local verification (2026-12-18)

- Rust contract suite: 19 passed.
- CLI suite: 20 passed.
- Formatting and Clippy with warnings denied: passed.
- Mutation suite: 19/19 killed; source restored to its original hash.
- Release WASM: 6,664 bytes, SHA-256
  `998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd`, identical to
  the deployed code artifact.

Commands and captured output are in [`docs/VERIFICATION_2026-12-18.md`](docs/VERIFICATION_2026-12-18.md).
The latest contract-source additions are tests, and the CLI changes are off-chain. Neither
changes deployed contract behavior. The local verification files are not yet synchronized
to the public repository; see [`docs/PUSH_SET.md`](docs/PUSH_SET.md).

## Reproduce read-only rejection

The reported `Error(Contract, #5)` came from an RPC simulation, with no transaction submitted.
A fresh read-only replay requires a future `max_ledger`, a funded public Testnet source
address, and an active auction. Expired ledger bounds produce `Error(Contract, #2)` before
the guard evaluates collateral bounds.

The rejection results documented in this repository are `Error(Contract, #1)`
(`InvalidPercent`), `Error(Contract, #2)` (`ExpiredEnvelope`) and the post-frontrun
`Error(Contract, #5)` (`CollateralDeltaOutOfBounds`). Raw terminal transcripts for those
`#1`/`#2`/`#5` runs and for the `stellar contract fetch` WASM comparison are **not preserved
in this repository**; no command output is reproduced here beyond those error identifiers.
The wasm artifact hash recorded above is the provenance for the byte comparison.

## Fresh redeploy from the current commit

The IDs in the first section are from 2026-12-15 and have not been revalidated since; Testnet is reset
periodically. `scripts/testnet_redeploy.sh` deploys a new instance on Testnet only, from a new
friendbot-funded identity kept in its own CLI config directory; every inherited `STELLAR_*`
variable (config home, RPC headers, account) is dropped first. It refuses to deploy unless the
build matches the audited artifact above and the RPC answers with the Testnet passphrase. Each
run opens its own exclusive private record before the first network write; it keeps every ID,
transaction hash and CLI output (stdout and stderr apart) and is marked FAILED if a step fails,
so a partial run is never lost or shared with another run. Funding, upload and deploy transactions are each confirmed with
`getTransaction`; an upload skipped because the code is already on Testnet is recorded as reuse,
with no transaction. On success it fetches the code back, runs the read-only `#1` check and
writes a public summary to `docs/testnet/redeploy-<UTC>.<run id>.md`, never overwriting an
earlier one; raw CLI logs stay in the private record. `--dry-run` builds with Cargo
offline and `--locked` and makes no RPC or friendbot call. Its paths are tested offline with
stubs in `tests/test_testnet_redeploy.py`. The 2026-12-25 runs are recorded below.

## Runs of 2026-12-25 (2026-12-26 UTC)

- Redeploy: guard `CCEP4QHTXW6VVREPGVTNJDQXMUIHPCYLIUAXOTW4GWB5V6B3DMPRGJYJ`, same WASM
  ([record](docs/testnet/redeploy-20261226T022757Z.I8sgur.md)).
- Demo pool `CD2LY3LOQGQV6MEVGFT67JTNOOKE2SNLZTYRARFGRZG2XWE5QTLWTXUV`, our own instance of the pool
  WASM ([record](docs/testnet/seed-20261226T022825Z.TW5fp3.md)).
- Patched bot and competing fill: guarded bot fill [`a31cdada…`](https://stellar.expert/explorer/testnet/tx/a31cdadfac0a13131829da5eff3ea0690784b076a346c3a6568ab16f67ce3337) and competing 50% `pool.submit` [`36377ced…`](https://stellar.expert/explorer/testnet/tx/36377cedb3afec18a5bde11f3d50f6c1a2f98e15272bf925a243fa8690e11d7a); stale and expired envelopes rejected in simulation
  ([record](docs/testnet/demo-20261226T0247Z.md)).

## Limits

This is Testnet evidence using a self-deployed pool, not a production Blend pool. There is
no independent audit, mainnet deployment, external user validation or benchmark. The
contract trusts the pool it calls; the threat model covers a racing liquidation operator.
