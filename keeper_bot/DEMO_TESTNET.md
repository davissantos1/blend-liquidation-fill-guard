# Testnet runbook: the official auctioneer bot with and without the fill guard

Status: **runbook.** It was run once, on 2026-12-25, with the deviations listed in the
[run record](../docs/testnet/demo-20261226T0247Z.md); only recorded outputs count as evidence.
The steps below are what the operator runs on their own machine.

What the guard does, and what this run must show: `guarded_fill` reverts when the fill would
land outside the envelope built from a simulation, or on a different auction. A fill that moved
**within** the tolerance is accepted; that is expected behaviour, not a failure of the demo.

## 0. Safety and environment checks (before anything else)

- Use **dedicated Testnet accounts** created for this run. Never put a mainnet secret, or an
  account that holds mainnet funds, in either bot's config.
- Confirm you are on Testnet: `stellar network ls` / your RPC must answer `getNetwork` with
  passphrase `Test SDF Network ; September 2015`.
- Treat every historical ID in this repository (the guard deployed on 2026-12-15, the pool used
  on 2026-12-15, earlier transaction hashes) as **not revalidated** on today's Testnet. Testnet
  is reset periodically. Before relying on one, confirm that the contract exists and that its
  WASM hash matches the reproducible build (`TESTNET_DEPLOYMENT.md`); otherwise deploy fresh with
  `scripts/testnet_redeploy.sh`, which records the new IDs.
- Every `fillguard.py send` call below stays in **simulation mode** (the default; `--broadcast`
  is never used in this runbook).
- Approve each step yourself; nothing here should run unattended.

## 1. Requirements

- Node >= 22.12 (required by the bot and by `@stellar/stellar-sdk` 17.4.0), npm >= 11.10 (so the
  copied `.npmrc` `min-release-age=7` applies; CI pins npm 11.21.3; check with `npm --version`),
  git, the Stellar CLI, Python 3.
- The bot patch must include the unknown-send-outcome handling (pending row before broadcast, no
  refill until the hash is resolved). `apply_patch.sh` applies it. Without it a timeout after
  broadcast could lead the bot to send a second fill.
- Two funded Testnet accounts: **A** (guarded bot) and **B** (unguarded competitor). Secret keys
  stay out of git; the bot reads them from its gitignored `data/config.json`.
- A Blend V2 pool running the pinned official `pool_v2.0.0.wasm`, with a user position you can
  push under water (oracle price move) to start a user-liquidation auction. Seeding the auction
  is the operator's step and is not scripted here.
- The guard contract, verified as in section 0. Below it is `<GUARD>`.

## 2. Build the patched bot twice

```bash
# both paths must not exist yet: the script refuses an existing directory, even an empty one
BOT_A=/tmp/bot-guarded-$(date +%s); BOT_B=/tmp/bot-plain-$(date +%s)
bash keeper_bot/scripts/apply_patch.sh "$BOT_A"
bash keeper_bot/scripts/apply_patch.sh "$BOT_B"
```

Below, `/tmp/bot-guarded` means `$BOT_A` and `/tmp/bot-plain` means `$BOT_B`. Each run clones the bot at `717bd62`, verifies the commit, applies the patch, audits the
production lockfile and runs the bot's test suite. Follow the bot's own README for pools,
assets, profit settings and database.

## 3. Configure

`/tmp/bot-guarded/data/config.json` (account A):

```json
"rpcURL": "<your Testnet RPC>",
"networkPassphrase": "Test SDF Network ; September 2015",
"interestFillerAddress": "",
"fillGuardAddress": "<GUARD>",
"fillGuardToleranceBps": 200,
"fillGuardAllowUnguardedFallback": false
```

`/tmp/bot-plain/data/config.json` (account B): the same without the `fillGuard*` fields.
Adopting the guard in a real keeper also means reviewing the routes in `keeper_bot/README.md`
(blocked fills, no automatic unwind on the guarded route, refused restores, fills blocked after
an unknown send outcome), not only setting these fields.

## 4. Scenarios: one evidence class each

Run each scenario separately and record it under its own heading. Do not count one class as
another, and do not report any failure as a win.

### 4a. Guarded success

Start only bot A. When it fills, the log shows `Using fill guard <GUARD> ... (snapshot ledger L)`
and `Fill guard envelope: {...}`. Record: the envelope JSON, snapshot ledger `L`, the
transaction hash, the `GuardedFillEvent`, the bot's `Guarded fill sent` notification and its
`guarded_fills` row (`sqlite3 <bot db> "SELECT * FROM guarded_fills"`). The reconciliation status
must be read from that explicit record: `consistent_with_simulation` means the returned positions
minus the snapshot equal the simulated deltas (a conservative check, not proof of the executed
amount); `differs` or `indeterminate` must be reported as such. The absence of a warning proves
nothing; with no record, the reconciliation is "indeterminate". A row in `send_outcome_unknown`
means the send may still land: record it as such, do not count it as success or rejection, and do
not restart the bot to force a new fill. Guarded fills are never unwound
automatically; unwind manually from the executed positions.

### 4b. Stale envelope rejected (the case the guard exists for)

1. **Freeze the plan first, without sending.** With a fresh auction and bot A stopped, simulate
   A's bare fill (`pool.submit` with the single fill request, simulation only) and build the
   envelope from those deltas with `fillguard.py build-envelope` (same tolerance as the bot,
   200 bps). Save it as `envelope.json` and record: the ledger of the simulation, auction
   `borrower`, `expected_auction_block`, and the collateral/liability bounds.
2. Let B fill part of the same auction with a plain `pool.submit`. Record B's hash and ledger.
3. **Measure the change before expecting a rejection.** Read A's positions and the auction again
   and simulate A's same bare fill now. Compare the new expected deltas with the frozen bounds.
   Only if a collateral delta is now below its `min` (or a liability above its `max`) is a
   rejection expected.
4. Re-simulate the frozen envelope, simulation only:

   ```bash
   # simulation only: no --broadcast; network and guard ID always explicit (never the
   # historical default ID), using the guard verified in section 1
   PYTHONPATH=. python3 fillguard_cli/fillguard.py send \
     --network testnet --contract-id <GUARD verified in section 1> \
     --source <A public key> --operator <A public key> --envelope-file envelope.json
   ```

   Expected when step 3 showed the delta outside the bounds: `Error(Contract, #5)`
   (`CollateralDeltaOutOfBounds`) or `#6` (liability out of bounds), and nothing is sent. If
   step 3 showed the change **within** the bounds, the simulation succeeding is the correct
   outcome; record it as "within tolerance, accepted", not as a rejection.

### 4c. Expired envelope

Re-simulate a saved envelope after its `max_ledger` has passed. Expected `#2`
(`ExpiredEnvelope`). This shows the time limit, not slippage protection.

### 4d. Replaced auction

After an auction is deleted and a new one starts for the same borrower, re-simulate an envelope
from the old auction. Expected `#3` (`AuctionBlockMismatch`). If B filled the whole auction and
none exists, the pool itself rejects the call; record that as "auction gone", not as the guard.

## 5. What to record in `docs/`

For each scenario: date, network passphrase, guard contract ID and its verified WASM hash, pool
ID, accounts (public keys only), auction borrower and block, envelope JSON, snapshot ledger,
every transaction hash, and the exact simulation output. Without these records the claims stay
"not done" for the judges.
