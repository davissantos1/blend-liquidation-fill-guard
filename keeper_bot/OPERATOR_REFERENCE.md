# Keeper operator and integration reference

[Keeper overview](README.md) · [Project overview](../README.md) · [Testnet runbook](DEMO_TESTNET.md)

`src/fill_guard.ts` turns the share deltas a keeper simulated for a user-liquidation fill into
the guard's `FillEnvelope`, and builds the `guarded_fill(operator, envelope)` invoke operation
(base64 XDR) for `BlendLiquidationFillGuard`. It has no relative imports, so a keeper can copy
it into its own source tree; the integration with Blend's official auctioneer bot uses it.

- `computeDeltas(before, after)`: per-reserve change of the filler's Blend positions.
- `buildEnvelope(...)`: widens the deltas with the same tolerance rule as
  `fillguard_cli/fillguard.py` (`apply_bps_tolerance`), and fails closed on a simulated fill the
  guard would reject (supply change, negative delta, no collateral, bad percent or ledger).
- `validateEnvelope(envelope)`: whole-envelope check, run by `buildEnvelope` and again before any
  serialization, mirroring `validate_envelope` in fillguard.py and the contract: pool is a C...
  contract, borrower and operator are G... or C... addresses, percent 1..100, ledgers are u32 with
  `maxLedger >= expectedAuctionBlock`, reserve indices are canonical u32, bounds are i128 with
  `min <= max`, and at least one collateral bound has `min > 0`. A zero delta is dropped, because the
  contract already treats an unlisted reserve as `[0, 0]`; widening it would open the ceiling.
- `FillGuardContract.guarded_fill(operator, envelope)`: the operation to simulate and submit.

```bash
# Node >= 22.12 (required by @stellar/stellar-sdk 17.4.0; enforced by .npmrc engine-strict).
# npm >= 11.10 to honour .npmrc min-release-age=7 (older npm ignores it; CI pins npm 11.21.3).
npm ci && npm run audit:prod && npx tsc --noEmit && npx jest
```

`package.json` overrides the SDK's pinned `axios` 1.20.0 with 1.21.0 (GHSA-6746-99mh-37fc, high,
affects >=1.7.6 <1.21.0). CI fails on any high or critical advisory in production dependencies;
dev-only advisories are reported separately.

`test/tolerance_parity.json` was generated from `fillguard.py`; CI re-checks every row against
the Python CLI so the two cannot drift. Nothing here signs, submits or deploys.

## Integration with Blend's official auctioneer bot

`patches/auctioneer-bot-717bd62.patch` adds an opt-in fill guard to
[`blend-capital/auctioneer-bot`](https://github.com/blend-capital/auctioneer-bot) at the pinned
commit `717bd62` (v3.1.5). `scripts/apply_patch.sh` clones that commit, checks it, copies
`src/fill_guard.ts` in, applies the patch, installs from the bot's lockfile and runs the bot's
whole test suite plus the new tests (CI job `keeper-bot-integration`).

With the patch, `data/config.json` takes three optional fields:

- `fillGuardAddress`: the guard contract. Absent or empty turns the guard off and the bot behaves
  exactly as before; any other value must be a valid `C...` contract address or the config is
  rejected.
- `fillGuardToleranceBps`: tolerance on the simulated share deltas, 0 to 10000 (default 200).
- `fillGuardAllowUnguardedFallback`: default `false`. See the routes below.

Routes when the guard is on:

- **guard**: the planned fill is exactly one user-liquidation fill request. The bot reads the
  filler's positions, the auction and the simulated bare fill, all from the same ledger (it does
  not use its cached `loadUser`; mismatched ledgers are retried up to 3 times, then nothing is
  sent; an auction whose block is not the planned one sends nothing). It builds the envelope from
  those deltas (valid for 5 ledgers after the planned one) and submits `guarded_fill` with
  footprint restore refused: a restore would be a separate, unguarded transaction.
- **blocked**: a user-liquidation fill the guard cannot wrap (extra repay/withdraw/supply requests
  the bot planned for its health factor, or a request that is not the planned fill). Nothing is
  sent and the operator is notified, unless `fillGuardAllowUnguardedFallback` is `true`, in which
  case it goes out unguarded as before, labelled in the log. The extra requests are never
  modified or dropped.
- **legacy (unguarded)**: bad-debt and interest auctions are outside the guard's scope and keep
  the bot's original `pool.submit`, labelled in the log as unguarded.

Before building the envelope, the bot re-reads the auction on the snapshot ledger and compares the
whole stored auction (block, bid and lot) with the one it planned the fill from. A competitor's
partial fill keeps the block but shrinks bid/lot, so any change aborts the send; the bot replans
from the current auction on a later round.

After a guarded fill is on chain, the bot never queues an automatic unwind from the pre-trade
quote. It records the fill in a separate `guarded_fills` table (amounts are `est_*`, the pre-trade
estimate, never written to `filled_auctions` as executed) with a reconciliation status:
`consistent_with_simulation` (the returned positions minus the snapshot equal the simulated deltas;
a conservative check, not proof of the executed amount, since the snapshot is from an earlier
ledger), `differs`, or `indeterminate` (no or undecodable return value). Anything that fails after
the send is recorded as indeterminate with the tx hash and the submission is acknowledged, so the
queue cannot resend the fill. The operator is notified and unwinds manually.

**Unknown send outcome.** Before broadcasting, the bot writes the fill's tx hash to `guarded_fills`
as `pending_send`; if that write fails, nothing is sent. If the outcome is then unknown (the RPC
accepted it but `getTransaction` stayed `NOT_FOUND` until the 12 s wait ran out, the RPC answered
`DUPLICATE`, the RPC answered for another hash, or the transport failed while sending or polling),
the row becomes `send_outcome_unknown`, the operator is notified with the hash, the submission is
acknowledged (no queue retry), and **no new user-liquidation fill is sent for that pool and
borrower by any route** (guarded, the explicit unguarded fallback, or the legacy route after the
guard is switched off) until the hash is resolved; other auction types are not blocked. Once the
intent is persisted, any error that is not a definitive failure for exactly that hash (RPC
`ERROR`/`TRY_AGAIN_LATER` at send, or `FAILED` from `getTransaction` for the hash the bot computed)
is treated as unknown, never as failed. A `getTransaction` answer counts only when the hash of the
envelope it returns, computed for the configured network, equals the persisted hash: the SDK fills
its `txHash` field from the request, so that field proves nothing. A missing, undecodable or
different envelope keeps the outcome unknown, for `FAILED` and `SUCCESS` alike. Transport messages
are reduced to scheme and host before they are stored or notified.
Each later round first re-reads the hash on chain: `FAILED` for that exact hash (proven not applied) frees replanning;
`SUCCESS` is recorded as `indeterminate` (positions not reconciled, operator review) and nothing is
re-sent; `NOT_FOUND`, an unverified answer (envelope check above) or an RPC error keeps the block. `NOT_FOUND` is not proof of failure (the
transaction may land later, or the RPC may no longer keep it), so a stale block needs the operator.
A failure before the intent is persisted (simulation error) writes no row, and a definitive failure
for the persisted hash marks it `send_failed`; in both cases the queue may replan as before.

No automatic reconciliation here guarantees a profit or the executed amounts. This mode assumes an
operator who reviews every guarded fill and unwinds positions by hand.

The guarded path logs the
envelope in the `fillguard_cli` JSON format, so a fill can be re-simulated later with
`fillguard.py send` (simulation only by default).

`scripts/apply_patch.sh` requires Node >= 22.12 (the bot's and `@stellar/stellar-sdk`'s
engines) and npm >= 11.10 (it copies this package's `.npmrc` into the bot so `min-release-age=7`
applies; `ALLOW_OLD_NPM=1` runs without that policy and says so), installs with install scripts off and `--engine-strict`, fails on any high or
critical production advisory in the bot's installed lockfile (the patch overrides `axios` to
1.21.0 for GHSA-6746-99mh-37fc), and then rebuilds only the pinned `better-sqlite3` native
module the bot's database tests need. That rebuild runs third-party build code: run it only in
a throwaway environment without credentials (CI has none). A moderate dev-tooling advisory
(`semver` under `better-sqlite3`'s prebuild) remains in the bot's lockfile and is reported, not
shipped in the guarded path.

The unit and integration suites are offline: RPC, signing and sending are mocked. The [recorded Testnet demo](../docs/testnet/demo-20261226T0247Z.md) separately proves one guarded bot fill on our own pool. Neither is a production audit or proof of financial safety.

The bot's code predates the hackathon window; only this package and the patch are our work.
