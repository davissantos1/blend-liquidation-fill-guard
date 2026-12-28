# Demo script — Blend Liquidation Fill Guard (90–130 s)

Status: recording script. **No demo video exists yet**; this file is what the owner records.
A static single-page version with the executed replay output and the Testnet transaction links is
in [`DEMO.html`](DEMO.html).
The local command results are recorded in `docs/VERIFICATION_2026-12-18.md`. Every number,
hash and link below is already in this repository or on Testnet, so the
recording does not depend on a new deployment, a new auction or a funded key for the
read-only parts.

Two shapes are possible:

- **A. Live replay (preferred while the Testnet auction from 2026-12-15 is still active).**
  Uses the already deployed contract and the already seeded auction. Everything in section A
  is offline or read-only (`--send=no`); no private key is needed — the
  read-only simulation only needs a funded Testnet public `G...` address (checked with the
  already-funded `GDGTHUMEQTVCP34F4ZAXNLA7CIYNSFC67DYCUPUUWPEEBNQNWDIH2TYW`).
- **B. Evidence walkthrough (always possible).** Screen recording of the terminal and the
  Stellar Expert pages below. No network write at all.

## Storyboard

| Time | Shot | What to say (one line) |
|---|---|---|
| 0:00–0:10 | `README.md` top: problem paragraph | "Blend V2's liquidation `fill()` takes only a percentage. It has no expected auction block and no collateral or liability limits." |
| 0:10–0:25 | The one-line failure mode | "If a competing keeper fills part of the auction first, the unchanged transaction still lands — against a smaller lot, at a different collateral/liability mix." |
| 0:25–0:40 | [On-Chain Invariant](ARCHITECTURE.md#on-chain-invariant) | "The guard wraps the same permissionless `submit` in one atomic call and checks per-reserve share deltas, the auction block and supply invariance." |
| 0:40–0:55 | `cargo test --workspace --offline` → `19 passed` | "Nineteen offline invariant tests, including the `block_dif` 0..=401 matrix, multi-reserve dust, the auction-block mismatch revert and the executed guarded-versus-unguarded replay." |
| 0:55–1:10 | `cargo test --workspace --offline executed_guard_vs_unguarded -- --nocapture` | "Executed on the pinned pool WASM: the unguarded fill lands with 67.4% less collateral; the guarded one reverts with error 5." |
| 1:10–1:20 | `python3 scripts/mutation_check.py` → `19/19 killed` | "Nineteen mutants, each killed by a named test; the source hash is restored and verified." |
| 1:20–1:35 | Stellar Expert: success TX `39ee23c6…` then frontrun TX `0a27364b…` | "A live guarded fill succeeded; a competing operator then took 60% of the remaining auction directly on Blend." |
| 1:35–1:50 | Terminal: CLI simulation rejection (`Error(Contract, #5)`) | "The next guarded fill is rejected before it can acquire the changed inventory. Zero unwanted shares." |
| 1:50–2:10 | `SUBMISSION.md` §Limits | "What is not claimed: no audit, no mainnet, no external users, self-deployed Testnet pool." |

## A. Live replay commands

All commands in this section are offline or read-only (`--send=no`); none
writes state or spends a fee. No private key is used: `--source` is a funded Testnet public
address.

```bash
# 1. Offline suite (needs a populated Cargo cache; see docs/REPRODUCE.md §Build and verify locally)
stellar contract build
cargo test --workspace --offline            # 19 passed
cargo test --workspace --offline executed_guard_vs_unguarded -- --nocapture
                                            # executed before/after table (pinned pool WASM)
python3 scripts/mutation_check.py           # 19/19 killed, source hash restored
PYTHONPATH=. python3 -m unittest fillguard_cli/test_fillguard.py -v  # 20/20 CLI tests

# 2. Read-only rejection against the deployed contract (no fee, no state change)
stellar contract invoke --id CA4V2WKTDEFE2DDBN67VTEO2DBLLCXMPPZPY4KR7QRGNOC4JIEHFXUFD \
  --network testnet --source-account GDGTHUMEQTVCP34F4ZAXNLA7CIYNSFC67DYCUPUUWPEEBNQNWDIH2TYW \
  --send=no -- guarded_fill --operator GDGTHUMEQTVCP34F4ZAXNLA7CIYNSFC67DYCUPUUWPEEBNQNWDIH2TYW \
  --envelope '{"pool":"CBPT6O4XHBXC5JEPOEWFZJDOSHVOUU6NPYB2VLRP6Y2WY6IEAUUNTTS7",
  "borrower":"GBC3BC2OL3ISELNGXO7SPSHWAI6MVFIFEXPZWMTMFKTDVFF4LHY4QY3N",
  "expected_auction_block":6270209,"max_ledger":6290188,"fill_percent":0,
  "collateral_bounds":{"0":{"min":"1","max":"1000"}},"liability_bounds":{}}'
# exit 1: ❌ error: transaction simulation failed: HostError: Error(Contract, #1)  (InvalidPercent)
# fill_percent is checked before expiry, so this result does not depend on max_ledger.

# 3. CLI envelope build + post-frontrun rejection (same auction, block 6270209)
# For a fresh simulation, max_ledger MUST be in the future: use current Testnet ledger + 200
# (JSON-RPC POST https://soroban-testnet.stellar.org, method "getHealth" -> latestLedger).
# The historical run below used 6290188 on 2026-12-16 (ledger 6,289,988, auction still
# active) and reported #5; its raw terminal transcript is not preserved. With any expired max_ledger the guard rejects earlier with
# Error(Contract, #2) ExpiredEnvelope (checked before get_auction). With a future max_ledger,
# if a new auction replaced block 6270209 it rejects with Error(Contract, #3)
# AuctionBlockMismatch (or a pool error if no auction is active) before reaching #5.
PYTHONPATH=. python3 fillguard_cli/fillguard.py build-envelope \
  --pool CBPT6O4XHBXC5JEPOEWFZJDOSHVOUU6NPYB2VLRP6Y2WY6IEAUUNTTS7 \
  --borrower GBC3BC2OL3ISELNGXO7SPSHWAI6MVFIFEXPZWMTMFKTDVFF4LHY4QY3N \
  --auction-block 6270209 --max-ledger 6290188 --fill-percent 50 \
  --collateral 0:2500000000 --liability 1:1500000000 --tolerance-bps 200 \
  --out /tmp/fg_live_env.json
PYTHONPATH=. python3 fillguard_cli/fillguard.py send \
  --source GDGTHUMEQTVCP34F4ZAXNLA7CIYNSFC67DYCUPUUWPEEBNQNWDIH2TYW \
  --operator GDGTHUMEQTVCP34F4ZAXNLA7CIYNSFC67DYCUPUUWPEEBNQNWDIH2TYW \
  --envelope-file /tmp/fg_live_env.json
# Reported historical 2026-12-16 error line (auction active at that ledger; raw transcript not preserved):
# exit 1: ❌ error: transaction simulation failed: HostError: Error(Contract, #5)
```

Both error lines above are reported historical outputs from a 2026-12-16 read-only run
(ledger 6,289,988 with `max_ledger=6290188`, auction `block=6270209` still active): `#1` for
step 2 and `#5` for step 3. The raw terminal transcripts are not preserved in this
repository. They are not fresh-run expectations. A fresh run requires a future `max_ledger`;
an expired one yields `#2`.

The same auction's live history, for the recording overlay:

| Step | TX |
|---|---|
| Auction created (`block=6270209`, lot 1000 col shares, bid 500 debt shares) | [`1d6f96c7…`](https://stellar.expert/explorer/testnet/tx/1d6f96c7da3c03e62b5c8d25671110c3405b89cdc6efd943e77eec826e034336) |
| Guarded fill succeeds (`+110.0` col, `+100.0` debt, `GuardedFillEvent`) | [`39ee23c6…`](https://stellar.expert/explorer/testnet/tx/39ee23c643b260b498ea5010e5d93344228d9aca0db28f592242ecbde5901fa1) |
| Competing 60% fill on Blend (`+268.8` col, `+240.0` debt) | [`0a27364b…`](https://stellar.expert/explorer/testnet/tx/0a27364b18d010ed86457450e0df6e39f4724a631dcdbd15bdae770552d5decd) |
| Next guarded fill rejected (`Error(Contract, #5)`) | RPC simulation, no on-chain TX |

If the Testnet auction has been closed by the time of recording, **do not re-seed it for the
video without the owner's decision** (it spends a fee and writes state). Record shape B
instead; the three TX links and the documented rejection error lines above are the same evidence (raw terminal transcripts are not preserved).

## B. Evidence walkthrough

Record the terminal and browser only, in this order:

1. [Problem](ARCHITECTURE.md#problem) and [Why this is new](ARCHITECTURE.md#why-this-is-new--and-what-it-is-not) (scroll).
2. `stellar contract build`, `cargo test --workspace --offline` (19 passed), the
   `executed_guard_vs_unguarded -- --nocapture` table, and `python3 scripts/mutation_check.py`.
3. `TESTNET_DEPLOYMENT.md` §Live test scenario, with the three Stellar Expert tabs open.
4. The CLI rejection notes (`TESTNET_DEPLOYMENT.md` §Reproduce read-only rejection).
5. `SUBMISSION.md` §Limits and unproven claims — close on what is not claimed.

## What must not appear in the video

- No key material, password file, mnemonic, seed or `keypass` path.
- No claim of an audit, mainnet deployment, users, or a prize.
- No statement that the Testnet pool is the production Blend pool: it is self-deployed and
  runs the pinned official `pool_v2.0.0.wasm`.
