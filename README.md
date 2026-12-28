# Fill Guard for Blend V2

**Liquidation fills within the limits you simulated, or an atomic revert.**

[![Network: Stellar Testnet](https://img.shields.io/badge/Stellar-Testnet-blue)](https://lab.stellar.org/r/testnet/contract/CCEP4QHTXW6VVREPGVTNJDQXMUIHPCYLIUAXOTW4GWB5V6B3DMPRGJYJ)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Demo: 2m24s](https://img.shields.io/badge/demo-2m24s-00a99d)](https://drive.google.com/file/d/1-i_4Xn27IQygBhhRa_mzFQd1RG3TiGKf/view)

Stellar Hacks: Full Orbit · Soroban smart contract · Python CLI · opt-in Blend auctioneer bot integration

## The problem

A liquidation keeper simulates a Blend V2 fill, then broadcasts it. Another keeper can partially fill the auction first. Blend accepts the original percentage against the smaller remaining lot, without checking the auction identity or the minimum collateral and maximum liability specified by the keeper.

**Fill Guard** wraps Blend's existing permissionless liquidation operation in one Soroban invocation. It checks auction identity, expiry, per-reserve position deltas and unchanged supply. If any bound is violated, the entire invocation reverts. No pool upgrade or migration is required.

## See it work

| Evidence | Result |
|---|---|
| Offline replay against official Blend pool WASM | Unguarded fill received **67.4% fewer collateral shares** than simulated; guarded replay reverted with error #5 and preserved tracked state. |
| Stellar Testnet, self-deployed pool | [Competing 50% fill](https://stellar.expert/explorer/testnet/tx/36377cedb3afec18a5bde11f3d50f6c1a2f98e15272bf925a243fa8690e11d7a); stale envelope rejected in RPC simulation (#5), expired envelope rejected (#2). |
| Actual guarded bot transaction | [SUCCESS on Testnet](https://stellar.expert/explorer/testnet/tx/a31cdadfac0a13131829da5eff3ea0690784b076a346c3a6568ab16f67ce3337); **+0.57% collateral** vs plan, unchanged liability delta, within the 2% envelope. |
| Verification | 19 contract tests, 19/19 local mutants killed, 20 CLI tests, 292 patched-bot tests; deployed WASM matches the local build. |

Different scenarios, not a like-for-like financial benchmark. The percentages describe share quantities, not profit.

**[Watch the demo (2:24)](https://drive.google.com/file/d/1-i_4Xn27IQygBhhRa_mzFQd1RG3TiGKf/view)** · **[Verify the deployed guard](https://stellar.expert/explorer/testnet/tx/ab815a98dce49111853708159e26ad777f3806594666ac709a37176e1b8bbfdf)** · **[Read the full Testnet record](docs/testnet/demo-20261226T0247Z.md)**

## How it works

```mermaid
flowchart LR
    A[Keeper simulates fill] --> B[Build share-delta envelope]
    B --> C[Guard checks auction and snapshots positions]
    C --> D[Existing Blend V2 submit]
    D --> E{All bounds satisfied?}
    E -->|Yes| F[Accept fill]
    E -->|No| G[Atomic revert]
```

## Explore the project

| Start here | What you will find |
|---|---|
| [Judges' brief](docs/JUDGES_BRIEF.md) | Rubric, evidence and verification links |
| [Architecture](docs/ARCHITECTURE.md) | Threat model, contract invariants and alternatives |
| [Results & limitations](docs/RESULTS.md) | Executed comparison, Testnet proof, mainnet applicability |
| [Reproduce](docs/REPRODUCE.md) | Pinned builds, tests, WASM checks and safe simulation |
| [Keeper integration](keeper_bot/README.md) | Opt-in bot patch, TypeScript API and operator controls |
| [Evidence index](docs/EVIDENCE.md) | Artifact hashes, provenance and historical records |

## Limits

Testnet only, self-deployed pool with test components, one patched bot and a CLI competitor; rejection cases were simulations. No external users, security audit, mainnet deployment or proven market contention. The guard checks inventory deltas, not profitability, and trusts the pool code. See [full limits](docs/RESULTS.md#limits).

[MIT license](LICENSE) · [Submission write-up](SUBMISSION.md) · [DoraHacks](https://dorahacks.io/hackathon/stellar-hacks-full-orbit)
