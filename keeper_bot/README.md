# Keeper integration

[Project overview](../README.md) · [Operator reference](OPERATOR_REFERENCE.md) · [Testnet runbook](DEMO_TESTNET.md)

This package adds **opt-in liquidation fill protection** to Blend's
[official auctioneer bot](https://github.com/blend-capital/auctioneer-bot) at pinned commit `717bd62` (v3.1.5).
The pool contract stays unchanged. The [Testnet demo](../docs/testnet/demo-20261226T0247Z.md)
contains a successful guarded fill using the patched bot.

## Components

| File | Purpose |
|---|---|
| [src/fill_guard.ts](src/fill_guard.ts) | TypeScript client: position deltas, validated envelope, serialized Soroban invocation. |
| [patches/auctioneer-bot-717bd62.patch](patches/auctioneer-bot-717bd62.patch) | Integrates the guard into eligible single user-liquidation fills. |
| [scripts/apply_patch.sh](scripts/apply_patch.sh) | Clones and verifies the pinned bot, applies the patch and runs tests. |
| [OPERATOR_REFERENCE.md](OPERATOR_REFERENCE.md) | Configuration, routes, reconciliation, unknown sends, dependencies and safety limits. |

## Verify locally

Use Node 22.12–24 and npm >= 11.10. Run this from this directory, in a disposable environment without credentials:

```bash
npm ci --ignore-scripts
npm run audit:prod
npx tsc --noEmit
npx jest
bash scripts/apply_patch.sh "/tmp/fillguard-bot-$(date +%s)"
```

The patch script requires a non-existing target directory and rebuilds the pinned native SQLite module.
The patched bot suite recorded **292 tests passing**. See [reproduction guide](../docs/REPRODUCE.md).

## Fail-closed behavior

The bot uses matching ledger snapshots. Incompatible user-liquidation requests are blocked unless an
operator explicitly enables the unguarded fallback. Bad-debt and interest auctions retain their
legacy path. Before broadcast, the transaction hash is persisted; an unresolved send blocks new
user-liquidation fills for that pool and borrower. Guarded fills are reconciled separately and never
automatically unwound.

Read the [operator reference](OPERATOR_REFERENCE.md) before configuring the guard. This integration
is a Testnet candidate, not audited or recommended for production funds. The upstream bot predates
the hackathon: only this client and patch are the submitted integration.
