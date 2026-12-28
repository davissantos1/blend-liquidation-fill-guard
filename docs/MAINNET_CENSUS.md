# Mainnet auction census (known limit of the market case)

`scripts/blend_auction_census.py` measures, from the Blend V2 pool contracts' own events, how often
two different fillers hit the same user-liquidation auction on mainnet. That is the precondition for
the case the guard protects against (a keeper simulates a fill, another filler shrinks the auction
first, and the unchanged transaction still lands on what is left). Events do not record simulations,
so the census shows competition in time, not that any fill was built on a stale quote or lost value.

The script only reads public events through a Stellar RPC. It signs nothing, needs no key and
sends nothing.

## Result (2026-12-23)

The owner ran it on 2026-12-23 at 19:50 UTC through `https://rpc.lightsail.network`, over ledgers
`66032441..66152800` (about one week). Both runs ended with `complete: true` and `network_verified: true`.

| Run | Pools | User-liquidation auctions | With a fill | 2+ distinct fillers |
|---|---|---|---|---|
| [V2](census_2026-12-23.md) ([JSON](census_2026-12-23.json)) | Fixed, YieldBlox, Etherfuse, Solv (on ice or frozen in the Blend app, owner-reported) | 0 | 0 | 0 |
| [Fixed v2.1](census_2026-12-23_v2_1.md) ([JSON](census_2026-12-23_v2_1.json)) | `CBAKAZUEJBAFA2DCGBRS2WKJT3FNIMJBHTFL76AY7XMAVEINQNNIQWAO` | 1 | 1 (one filler, a contract) | 0 |

This does not support a claim of contention, and one week does not rule it out either. README and
SUBMISSION cite it only as a known limit.

## Run (Davi's notebook)

1. Pick a mainnet RPC that serves `getEvents` from Stellar's list of RPC providers
   (developers.stellar.org, "RPC providers"). Public RPCs usually keep about 7 days of events.
2. Get the Blend V2 pool contract IDs from the Blend app (each pool page shows its contract ID) or
   from Blend's official documentation, and confirm on stellar.expert that each one is a Blend V2
   pool. Do not take addresses from this repository or from an example config.
3. From `blend_fill_guard/`:

```bash
python3 scripts/blend_auction_census.py \
  --rpc <mainnet RPC URL> \
  --pool <C... pool 1> --pool <C... pool 2> \
  --days 7 \
  --out docs/census_$(date -u +%F).json \
  --summary docs/census_$(date -u +%F).md
```

`--start-ledger/--end-ledger` replace `--days` for an exact range. The RPC URL must be `https://`;
only its scheme and host are written to the JSON, the markdown and error messages, so a provider
key in the path or query never lands in the repository. `--all-types` also counts
bad-debt and interest auctions (the guard only covers user liquidations). `--sleep` sets the pause
between RPC calls (default 0.25 s); HTTP 429/5xx are retried with backoff.

## What the numbers mean

| Field | Meaning |
|---|---|
| `meta.complete` | `true` only if: `getNetwork` returned the official mainnet passphrase (`meta.network_verified`); the window is inside RPC retention on every page and its end was not clamped to the RPC's latest ledger (`meta.end_clamped`); every page reported a `latestLedger` at or past the fixed end; pagination reached the end; no conflicting duplicate appeared; and no auction event was dropped as malformed or inconsistent (`events_skipped`, `anomalies`). Events from failed contract calls are expected and counted apart (`failed_call_events`). Otherwise `incomplete_reasons` says why and the exit code is 3. An invalid window (start after end, non-positive bounds) aborts with exit code 2 and writes nothing. A response that breaks the schema also aborts with exit code 2 and writes nothing: a page without integer `oldestLedger`/`latestLedger` or without an `events` list (a missing list is not an empty page), an event without the official `id`, from a contract outside the queried pools, before the start ledger, or out of ledger order. These messages are fixed text and never repeat a remote value |
| `meta.network_verified` | `false` when the RPC did not prove it serves mainnet; the markdown then opens with **NETWORK NOT VERIFIED** and the numbers must not be cited as mainnet data |
| `auctions_created_in_window` | auctions whose `new_auction` event is inside the window |
| `auctions_created_in_window_never_filled` | of those, how many got no fill in the window |
| `auctions_with_1plus_fill` | auctions that got at least one fill in the window; **the denominator of every share** |
| `auctions_with_1plus_fill_created_before_window` | of those, how many have no `new_auction` in the window (created earlier, or the event was not returned) |
| `partial_fills` | fills below 100% of what was left; the auction may still be open, or rounding may have emptied the remainder and closed it without an event |
| `auctions_with_2plus_fills` | auctions filled more than once |
| `auctions_with_2plus_distinct_fillers` | auctions filled by two or more different addresses: observed competition between fillers |
| `auctions_with_2plus_fillers_same_ledger` | two different fillers in the same ledger: competition close in time; it does not prove that either fill used a stale simulation |
| `median_ledgers_first_to_second_fill` | how fast the second fill follows the first |
| `median_ledgers_auction_start_to_first_fill` | how long auctions created in the window wait before the first fill |
| `lot_total_raw_by_asset` / `bid_total_raw_by_asset` | raw 7-decimal token units (bTokens received / dTokens taken on); no prices applied |

Events are deduplicated by RPC event id (a repeated id with a different payload aborts the run),
and auction instances are keyed by `(pool, type, user, AuctionData.block)`: `fill_auction` keeps the
original auction block, so two auctions for the same user are never merged even when events between
them are missing.

## Limits

- Only events inside the RPC retention window are counted; the output says whether `--days` was
  clamped. Longer history needs an indexer.
- `--days` converts to ledgers at 17280 per day (5 s ledgers), an estimate.
- A high share of multi-filler auctions shows that fillers compete on the same auctions; it does not
  show that a simulation went stale or how much value a keeper lost. Say exactly that when citing it.
- Cite numbers only from a run whose `meta.complete` is `true`, together with the command, date, pool
  IDs and the sanitized RPC origin.
- Event layout comes from `blend-capital/blend-contracts-v2` tag `v2.0.0_pool_cli22.0.1`
  (`pool/src/events.rs` 319-375, `pool/src/auctions/auction.rs` 140-263); a pool on a different contract version may emit other events.

## What the network check proves

`getNetwork` returning the official mainnet passphrase proves only what that endpoint declares about
itself; it does not authenticate the history it serves. Trust in the census is limited to the RPC
provider you chose. Pick a provider from Stellar's list and record which one in the PR that adds the
output.

