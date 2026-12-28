#!/usr/bin/env python3
"""Count Blend V2 liquidation auctions on mainnet and how often different fillers hit the same one.

Why: the guard's market-fit claim is that a keeper's simulated fill can land on an auction
another filler already shrank. This script measures how often two fillers hit the same auction
on mainnet, from the pool contracts' own events. That is observed competition in time; events do
not record simulations, so it does not prove a stale quote or any loss.
It only READS public events through a Stellar RPC; it signs nothing and needs no secret.

Events used (blend-capital/blend-contracts-v2, tag v2.0.0_pool_cli22.0.1, commit c19abee):
  pool/src/events.rs:319-338  new_auction    topics [Symbol "new_auction",  auction_type u32, user Address]
                                             data   (percent u32, AuctionData)
  pool/src/events.rs:340-362  fill_auction   topics [Symbol "fill_auction", auction_type u32, user Address]
                                             data   (filler Address, fill_percent i128, filled AuctionData)
  pool/src/events.rs:364-375  delete_auction topics [Symbol "delete_auction", auction_type u32, user Address]
                                             data   ()
  pool/src/auctions/auction.rs:19-23   AuctionType: 0 UserLiquidation, 1 BadDebt, 2 Interest
  pool/src/auctions/auction.rs:38-58   AuctionData {bid: Map<Address,i128> (dTokens for user
                                       liquidations), lot: Map<Address,i128> (bTokens), block: u32}
  pool/src/auctions/auction.rs:140-172 fill(): when the scaled remainder is empty the auction is
                                       deleted WITHOUT a delete_auction event, so a fill below 100%
                                       can still close it by rounding (scale_auction, 259-262).
  pool/src/auctions/auction.rs:189-206 scale_auction keeps the original AuctionData.block in the
                                       filled part, so fill_auction's `block` names the instance.
  pool/src/pool/actions.rs:207-225     fill_percent is relative to what is LEFT of the auction.
  pool/src/contract.rs:584-590, pool/src/pool/actions.rs:267-276  delete_auction emitters.

An auction instance is (pool, auction_type, user, AuctionData.block). A fill whose block matches no
new_auction seen in the window belongs to an auction created before the window (or whose
creation event was not returned); it is counted with `creation_seen: false`.

The output is marked complete only when ALL of these hold: the RPC's getNetwork passphrase is the
official mainnet one; the requested window is inside the RPC retention for every page and its end
was not clamped to the RPC's latest ledger; every page reports a latestLedger at or past the fixed
end; pagination advanced to the end; no conflicting duplicate was seen; and no auction event was
dropped as malformed or inconsistent (events from failed contract calls are expected and counted
apart). Otherwise the report says `complete: false` with the reasons, and the exit code is 3.

Limits, stated in the output too:
  - getEvents only reaches the RPC's retention window (often about 7 days on public RPCs);
    --days is clamped to it. Longer history needs an indexer, not this script.
  - --days converts to ledgers at --ledgers-per-day (default 17280 = 5 s ledgers), an estimate.
  - Amounts are raw token units (7 decimals) per asset; no prices, so no USD value.

  python3 scripts/blend_auction_census.py --rpc <mainnet RPC URL> --pool <C...> [--pool <C...>] \
      --days 7 --out census.json --summary census.md
"""
from __future__ import annotations

import argparse
import base64
import binascii
import json
import statistics
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable


EVENT_NAMES = ("new_auction", "fill_auction", "delete_auction")
USER_LIQUIDATION = 0
PAGE_LIMIT = 200  # stellar-rpc getEvents maximum is 10000; keep pages small and polite


# --------------------------------------------------------------------------- strkey / XDR

def _crc16_xmodem(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return crc


def strkey(version_byte: int, payload: bytes) -> str:
    body = bytes([version_byte]) + payload
    return base64.b32encode(body + struct.pack("<H", _crc16_xmodem(body))).decode()


def strkey_decode(key: str) -> tuple[int, bytes]:
    raw = base64.b32decode(key)
    body, checksum = raw[:-2], raw[-2:]
    if struct.pack("<H", _crc16_xmodem(body)) != checksum:
        raise ValueError(f"bad strkey checksum: {key}")
    return body[0], body[1:]


ACCOUNT_VB, CONTRACT_VB = 6 << 3, 2 << 3  # 'G...' and 'C...'


class XdrReader:
    def __init__(self, data: bytes):
        self.data, self.pos = data, 0

    def take(self, n: int) -> bytes:
        if self.pos + n > len(self.data):
            raise ValueError("truncated XDR")
        out = self.data[self.pos:self.pos + n]
        self.pos += n
        return out

    def u32(self) -> int:
        return struct.unpack(">I", self.take(4))[0]

    def i32(self) -> int:
        return struct.unpack(">i", self.take(4))[0]

    def u64(self) -> int:
        return struct.unpack(">Q", self.take(8))[0]

    def i64(self) -> int:
        return struct.unpack(">q", self.take(8))[0]

    def opaque(self) -> bytes:
        n = self.u32()
        out = self.take(n)
        self.take((4 - n % 4) % 4)
        return out


def _address(r: XdrReader) -> str:
    kind = r.i32()
    if kind == 0:  # SC_ADDRESS_TYPE_ACCOUNT -> PublicKey (ed25519 only)
        if r.i32() != 0:
            raise ValueError("unsupported account key type")
        return strkey(ACCOUNT_VB, r.take(32))
    if kind == 1:  # SC_ADDRESS_TYPE_CONTRACT
        return strkey(CONTRACT_VB, r.take(32))
    raise ValueError(f"unsupported SCAddress type {kind}")


def read_scval(r: XdrReader) -> Any:
    """Decode the ScVal subset Blend pool events use."""
    t = r.i32()
    if t == 0:
        return bool(r.u32())
    if t == 1:
        return None
    if t == 3:
        return r.u32()
    if t == 4:
        return r.i32()
    if t == 5:
        return r.u64()
    if t == 6:
        return r.i64()
    if t == 9:
        hi, lo = r.u64(), r.u64()
        return (hi << 64) | lo
    if t == 10:
        hi, lo = r.i64(), r.u64()
        return (hi << 64) | lo
    if t in (13, 14):
        data = r.opaque()
        return data if t == 13 else data.decode()
    if t == 15:
        return r.opaque().decode()
    if t == 16:
        if not r.u32():
            return []
        return [read_scval(r) for _ in range(r.u32())]
    if t == 17:
        if not r.u32():
            return {}
        out = {}
        for _ in range(r.u32()):
            k = read_scval(r)
            out[k] = read_scval(r)
        return out
    if t == 18:
        return _address(r)
    raise ValueError(f"unsupported ScVal type {t}")


def decode_scval_b64(text: str) -> Any:
    try:
        raw = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError(f"not base64 XDR: {exc}") from exc
    r = XdrReader(raw)
    value = read_scval(r)
    if r.pos != len(raw):
        raise ValueError("trailing bytes after ScVal")
    return value


def symbol_xdr_b64(name: str) -> str:
    data = name.encode()
    pad = b"\0" * ((4 - len(data) % 4) % 4)
    return base64.b64encode(struct.pack(">iI", 15, len(data)) + data + pad).decode()


# --------------------------------------------------------------------------- RPC

MAINNET_PASSPHRASE = "Public Global Stellar Network ; September 2015"
FAILED_CALL = "failed_call"  # parse_event result for an event from a failed contract call (expected)


def sanitize_rpc(url: str) -> str:
    """Scheme and host only. Paths, queries and userinfo can carry a provider API key."""
    try:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname or ""
        port = f":{parts.port}" if parts.port else ""
    except ValueError:
        return "<invalid URL>"
    if not parts.scheme or not host:
        return "<invalid URL>"
    return f"{parts.scheme}://{host}{port}"


class RpcClient:
    def __init__(self, url: str, sleep: float = 0.25, retries: int = 4,
                 post: Callable[[str, bytes], bytes] | None = None, nap: Callable[[float], None] = time.sleep):
        self.url, self.sleep, self.retries, self._post, self._nap = url, sleep, retries, post or self._http, nap
        self.origin = sanitize_rpc(url)
        self.calls = 0

    @staticmethod
    def _http(url: str, body: bytes) -> bytes:
        # HTTPS only: an opener with no file:, ftp: or plain http: handler, so a mistyped or
        # hostile --rpc value cannot read local files or leave TLS. No redirect handler either.
        if urllib.parse.urlsplit(url).scheme != "https":
            raise ValueError(f"--rpc must be an https:// URL, got {sanitize_rpc(url)}")
        opener = urllib.request.OpenerDirector()
        for handler in (urllib.request.HTTPSHandler(), urllib.request.HTTPErrorProcessor(),
                        urllib.request.HTTPDefaultErrorHandler()):
            opener.add_handler(handler)
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        with opener.open(req, timeout=60) as resp:
            return resp.read()

    def call(self, method: str, params: dict | None = None) -> dict:
        body = json.dumps({"jsonrpc": "2.0", "id": self.calls + 1, "method": method,
                           "params": params or {}}).encode()
        for attempt in range(self.retries + 1):
            if self.calls:
                self._nap(self.sleep)
            self.calls += 1
            try:
                reply = json.loads(self._post(self.url, body))
            except urllib.error.HTTPError as exc:
                if exc.code in (429, 500, 502, 503, 504) and attempt < self.retries:
                    self._nap(2 ** attempt)
                    continue
                # `from None`: the original exception carries the full URL.
                raise RuntimeError(f"RPC {method} at {self.origin}: HTTP {exc.code}") from None
            except urllib.error.URLError as exc:
                raise RuntimeError(f"RPC {method} at {self.origin}: {type(exc.reason).__name__}") from None
            if "error" in reply:
                # The error body is server-controlled text and may echo a key or URL: keep the code only.
                err = reply.get("error")
                code = err.get("code") if isinstance(err, dict) else None
                code = code if isinstance(code, int) and not isinstance(code, bool) else "unknown"
                raise RuntimeError(f"RPC {method} at {self.origin}: JSON-RPC error code {code}")
            return reply["result"]
        raise RuntimeError(f"RPC {method} at {self.origin}: retries exhausted")


@dataclass
class FetchInfo:
    pages: int = 0
    duplicates: int = 0
    issues: list[str] = field(default_factory=list)
    oldest_ledger_seen: int | None = None  # max oldestLedger reported across pages (retention moving)

    @property
    def complete(self) -> bool:
        return not self.issues


class SchemaError(ValueError):
    """A remote response broke the getEvents/getHealth schema. Messages are fixed strings: they never
    echo a remote value, which could carry a provider token or arbitrary server text."""


def _ledger_field(obj: dict, key: str, what: str) -> int:
    """A required positive integer ledger field, or SchemaError with a fixed message."""
    value = obj.get(key) if isinstance(obj, dict) else None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise SchemaError(f"{what}: missing or invalid {key}")
    return value


def _payload(ev: dict) -> tuple:
    return (ev.get("contractId"), ev.get("ledger"), tuple(ev.get("topic") or ()), ev.get("value"),
            ev.get("txHash"), ev.get("inSuccessfulContractCall"))


def fetch_events(rpc: RpcClient, pools: list[str], start_ledger: int, end_ledger: int,
                 limit: int = PAGE_LIMIT, max_pages: int = 5000) -> tuple[list[dict], FetchInfo]:
    """Auction events of `pools` in [start_ledger, end_ledger], deduplicated by RPC event id.

    Raises ValueError when one id comes back with two different payloads. Pagination that stops
    advancing, a page budget that runs out, or retention moving past `start_ledger` while paging
    is recorded in FetchInfo.issues, which makes the census incomplete.

    Every page must carry integer oldestLedger and latestLedger and an events list (an empty list is a
    proven empty page; a missing field is no proof and aborts). Every event must carry the official
    event id, an integer ledger inside [start_ledger, ...], a contractId from the queried group, and
    ledgers must not go backwards. Any break raises SchemaError (fixed message, nothing remote echoed).
    """
    topics = [[symbol_xdr_b64(name), "*", "*"] for name in EVENT_NAMES]
    seen: dict[str, tuple] = {}
    out: list[dict] = []
    info = FetchInfo()
    unique_pools = sorted(set(pools))  # the same pool twice would fetch its events twice
    for i in range(0, len(unique_pools), 5):  # getEvents allows at most 5 contract IDs per filter
        group = unique_pools[i:i + 5]
        filters = [{"type": "contract", "contractIds": group, "topics": topics}]
        params: dict[str, Any] = {"startLedger": start_ledger, "filters": filters,
                                  "pagination": {"limit": limit}}
        prev_cursor = None
        last_ledger = start_ledger
        while True:
            if info.pages >= max_pages:
                info.issues.append(f"page budget of {max_pages} exhausted before the end ledger")
                break
            result = rpc.call("getEvents", params)
            info.pages += 1
            if not isinstance(result, dict):
                raise SchemaError("getEvents page is not an object")
            latest_here = _ledger_field(result, "latestLedger", "getEvents page")
            oldest = _ledger_field(result, "oldestLedger", "getEvents page")
            if "events" not in result or not isinstance(result["events"], list):
                raise SchemaError("getEvents page: missing or invalid events list")
            if latest_here < end_ledger:
                msg = f"a page reported a latestLedger behind the fixed end ledger {end_ledger}"
                if msg not in info.issues:
                    info.issues.append(msg)
            info.oldest_ledger_seen = max(info.oldest_ledger_seen or 0, oldest)
            if oldest > start_ledger and f"retention moved past start ledger {start_ledger}" not in info.issues:
                info.issues.append(f"retention moved past start ledger {start_ledger}")
            events = result["events"]
            done = False
            new_here = 0
            for ev in events:
                if not isinstance(ev, dict):
                    raise SchemaError("getEvents returned an event that is not an object")
                ev_id = ev.get("id")
                if not isinstance(ev_id, str) or not ev_id:
                    raise SchemaError("getEvents returned an event without the official id")
                ledger = _ledger_field(ev, "ledger", "getEvents event")
                if ev.get("contractId") not in group:
                    raise SchemaError("getEvents returned an event from a contract outside the queried group")
                if ledger < start_ledger:
                    raise SchemaError("getEvents returned an event before the start ledger")
                payload = _payload(ev)
                if ev_id in seen:  # a resent event: same id must mean the same payload
                    if seen[ev_id] != payload:
                        raise SchemaError("one event id was returned twice with different payloads")
                    info.duplicates += 1
                    continue
                if ledger < last_ledger:  # new events must not go back in ledger order
                    raise SchemaError("getEvents returned events out of ledger order")
                last_ledger = ledger
                if ledger > end_ledger:
                    # Past the window: keep validating the rest of the page (ids, pool, ordering)
                    # so a malformed tail fails closed, but collect nothing beyond the end.
                    done = True
                    continue
                seen[ev_id] = payload
                out.append(ev)
                new_here += 1
            # The cursor only drives pagination; event identity is always the official id above.
            cursor = result.get("cursor") or (events[-1].get("pagingToken") if events else None)
            if cursor is not None and not isinstance(cursor, str):
                raise SchemaError("getEvents page: invalid cursor")
            if done:
                break
            if not cursor:
                if events:  # a non-empty page with no way to continue: we cannot prove the rest
                    info.issues.append("a non-empty page gave no cursor to continue")
                break
            if cursor == prev_cursor:
                if events:  # the RPC handed back the same page again: we cannot tell what we missed
                    info.issues.append("pagination did not advance")
                break
            if events and new_here == 0:
                info.issues.append("a page held only events already seen")
                break
            prev_cursor = cursor
            params = {"filters": filters, "pagination": {"limit": limit, "cursor": cursor}}
    return out, info


# --------------------------------------------------------------------------- analysis

@dataclass
class Fill:
    ledger: int
    filler: str
    percent: int
    bid: dict[str, int]
    lot: dict[str, int]
    tx: str | None


@dataclass
class Auction:
    pool: str
    auction_type: int
    user: str
    start_block: int
    creation_seen: bool
    created_ledger: int | None = None
    fills: list[Fill] = field(default_factory=list)
    # "full_fill" (a 100% fill), "delete", "replaced" (a later instance for the same user was seen
    # without an end event for this one), or None: no end observed. A partial fill can also close
    # the auction by rounding without any event, so None does not mean "still open".
    end: str | None = None


def parse_event(ev: dict) -> tuple[str, int, str, Any] | str | None:
    """(name, auction_type, user, data); FAILED_CALL for a well-formed event of a failed contract
    call (expected, not an error); None for an event that is not a well-formed auction event."""
    try:
        topic = [decode_scval_b64(t) for t in ev["topic"]]
        if len(topic) != 3 or topic[0] not in EVENT_NAMES or not isinstance(topic[1], int) \
                or not isinstance(topic[2], str):
            return None
        data = decode_scval_b64(ev["value"])
    except (KeyError, ValueError, TypeError, UnicodeDecodeError):
        return None
    if ev.get("inSuccessfulContractCall") is False:
        return FAILED_CALL
    return topic[0], topic[1], topic[2], data


def _amounts(m: Any) -> dict[str, int]:
    if not isinstance(m, dict):
        raise ValueError("amount map expected")
    out = {}
    for k, v in m.items():
        if not isinstance(k, str) or isinstance(v, bool) or not isinstance(v, int) or v < 0:
            raise ValueError("amount map must be Address -> non-negative i128")
        out[k] = v
    return out


def _percent(v: Any) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 100:
        raise ValueError("percent must be an integer in 1..100")
    return v


def _block(data: Any) -> int:
    b = data["block"]
    if isinstance(b, bool) or not isinstance(b, int) or b < 0:
        raise ValueError("AuctionData.block must be a u32")
    return b


def build_auctions(events: list[dict], types: set[int]) -> tuple[list[Auction], int, int, int]:
    """Group events into auction instances keyed by (pool, type, user, AuctionData.block).

    Returns (auctions, skipped_malformed, anomalies, failed_calls). Failed-call events are expected
    and do not make the census incomplete; malformed and inconsistent events do. An anomaly is an event that contradicts the
    instance model (e.g. a fill after the instance it names already ended); it is skipped, never
    merged into another instance.
    """
    instances: dict[tuple[str, int, str, int], Auction] = {}
    current: dict[tuple[str, int, str], tuple[str, int, str, int]] = {}
    skipped = anomalies = failed_calls = 0
    ordered = sorted(events, key=lambda e: (int(e.get("ledger", 0)), str(e.get("id", ""))))
    for ev in ordered:
        parsed = parse_event(ev)
        if parsed == FAILED_CALL:
            failed_calls += 1
            continue
        if parsed is None:
            skipped += 1
            continue
        name, atype, user, data = parsed
        if atype not in types:
            continue
        slot = (ev["contractId"], atype, user)
        ledger = int(ev["ledger"])
        try:
            if name == "new_auction":
                _percent(data[0])
                block = _block(data[1])
                _amounts(data[1]["bid"]), _amounts(data[1]["lot"])
                key = slot + (block,)
                if key in instances:
                    anomalies += 1
                    continue
                if slot in current and instances[current[slot]].end is None:
                    instances[current[slot]].end = "replaced"
                instances[key] = Auction(slot[0], atype, user, block, True, ledger)
                current[slot] = key
            elif name == "fill_auction":
                filler, percent, filled = data[0], _percent(data[1]), data[2]
                block = _block(filled)
                fill = Fill(ledger, str(filler), percent, _amounts(filled["bid"]), _amounts(filled["lot"]),
                            ev.get("txHash"))
                key = slot + (block,)
                auction = instances.get(key)
                if auction is None:  # created before the window, or its new_auction was not returned
                    if slot in current and instances[current[slot]].end is None:
                        instances[current[slot]].end = "replaced"
                    auction = instances[key] = Auction(slot[0], atype, user, block, False)
                    current[slot] = key
                elif auction.end is not None:
                    anomalies += 1  # a fill on an instance that already ended or was replaced
                    continue
                auction.fills.append(fill)
                if percent == 100:
                    auction.end = "full_fill"
            else:  # delete_auction carries no block: it ends the current instance of that slot
                if slot in current and instances[current[slot]].end is None:
                    instances[current[slot]].end = "delete"
        except (KeyError, IndexError, TypeError, ValueError):
            skipped += 1
    return list(instances.values()), skipped, anomalies, failed_calls


def _median(values: list[int]) -> float | None:
    return statistics.median(values) if values else None


def summarize(auctions: list[Auction]) -> dict:
    created = [a for a in auctions if a.creation_seen]
    filled = [a for a in auctions if a.fills]
    multi = [a for a in filled if len(a.fills) >= 2]
    multi_filler = [a for a in filled if len({f.filler for f in a.fills}) >= 2]
    same_ledger = [a for a in filled
                   if any(len({f.filler for f in a.fills if f.ledger == ledger}) >= 2
                          for ledger in {f.ledger for f in a.fills})]
    gaps = [a.fills[1].ledger - a.fills[0].ledger for a in multi]
    delays = [a.fills[0].ledger - a.start_block for a in filled if a.creation_seen]
    lot_total: dict[str, int] = defaultdict(int)
    bid_total: dict[str, int] = defaultdict(int)
    for a in filled:
        for f in a.fills:
            for k, v in f.lot.items():
                lot_total[k] += v
            for k, v in f.bid.items():
                bid_total[k] += v
    share = (lambda part: round(len(part) / len(filled), 4) if filled else None)
    return {
        "auction_instances_seen": len(auctions),
        "auctions_created_in_window": len(created),
        "auctions_created_in_window_never_filled": sum(not a.fills for a in created),
        "auctions_with_1plus_fill": len(filled),
        "auctions_with_1plus_fill_created_before_window": sum(not a.creation_seen for a in filled),
        "fills": sum(len(a.fills) for a in filled),
        "partial_fills": sum(f.percent < 100 for a in filled for f in a.fills),
        "auctions_with_2plus_fills": len(multi),
        "auctions_with_2plus_distinct_fillers": len(multi_filler),
        "auctions_with_2plus_fillers_same_ledger": len(same_ledger),
        "share_of_filled_with_2plus_fills": share(multi),
        "share_of_filled_with_2plus_distinct_fillers": share(multi_filler),
        "share_of_filled_with_2plus_fillers_same_ledger": share(same_ledger),
        "median_ledgers_first_to_second_fill": _median(gaps),
        "median_ledgers_auction_start_to_first_fill": _median(delays),
        "distinct_fillers": len({f.filler for a in filled for f in a.fills}),
        "lot_total_raw_by_asset": dict(sorted(lot_total.items())),
        "bid_total_raw_by_asset": dict(sorted(bid_total.items())),
    }


def markdown(summary: dict, meta: dict) -> str:
    s = summary
    pct = (lambda v: "n/a" if v is None else f"{v * 100:.1f}%")
    status = "COMPLETE" if meta["complete"] else "INCOMPLETE: " + "; ".join(meta["incomplete_reasons"])
    lines = [
        "# Blend V2 user-liquidation auction census",
        "",
    ]
    if not meta.get("network_verified"):
        lines += ["**NETWORK NOT VERIFIED: the RPC did not prove it serves Stellar mainnet. Do not cite these "
                  "numbers as mainnet data.**", ""]
    lines += [
        f"- Status: {status}",
        f"- Pools: {', '.join(meta['pools'])}",
        f"- Ledgers {meta['start_ledger']}..{meta['end_ledger']} (RPC {meta['rpc']}, run {meta['generated_at']})",
        f"- Events: {meta['events_fetched']} unique, {meta['duplicates_dropped']} duplicates dropped, "
        f"{meta['events_skipped']} malformed dropped, {meta['anomalies']} inconsistent dropped, "
        f"{meta.get('failed_call_events', 0)} from failed contract calls (expected, ignored)",
        "",
        f"- Auctions created inside the window: {s['auctions_created_in_window']} "
        f"(never filled in the window: {s['auctions_created_in_window_never_filled']})",
        f"- Auctions with at least one fill: {s['auctions_with_1plus_fill']} "
        f"(created before the window or creation not seen: {s['auctions_with_1plus_fill_created_before_window']})",
        f"- Fills: {s['fills']}, of which below 100%: {s['partial_fills']}",
        "",
        "Shares below are of the auctions with at least one fill:",
        "",
        f"- 2+ fills: {s['auctions_with_2plus_fills']} ({pct(s['share_of_filled_with_2plus_fills'])})",
        f"- 2+ distinct fillers: {s['auctions_with_2plus_distinct_fillers']} "
        f"({pct(s['share_of_filled_with_2plus_distinct_fillers'])})",
        f"- 2+ distinct fillers in the same ledger: {s['auctions_with_2plus_fillers_same_ledger']} "
        f"({pct(s['share_of_filled_with_2plus_fillers_same_ledger'])})",
        f"- Median ledgers from first to second fill: {s['median_ledgers_first_to_second_fill']}",
        f"- Median ledgers from auction start to first fill: {s['median_ledgers_auction_start_to_first_fill']}",
        f"- Distinct fillers: {s['distinct_fillers']}",
        "",
        "Two fillers on one auction, or in one ledger, is observed competition in time. Events do not",
        "record simulations, so this does not show that a fill was built on a stale quote or that any",
        "keeper lost value. Amounts are raw 7-decimal token units per asset (lot = bTokens received,",
        "bid = dTokens taken on); no prices are applied.",
    ]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- CLI

def check_network(rpc: RpcClient) -> tuple[bool, str]:
    """(verified, reason). Verified only when getNetwork returns the official mainnet passphrase."""
    try:
        passphrase = rpc.call("getNetwork").get("passphrase")
    except RuntimeError as exc:
        return False, f"network not verified: getNetwork failed ({exc})"
    if passphrase != MAINNET_PASSPHRASE:
        return False, "network not verified: getNetwork passphrase is not the official mainnet passphrase"
    return True, ""


def resolve_window(rpc: RpcClient, days: float | None, start: int | None, end: int | None,
                   ledgers_per_day: int) -> tuple[int, int, bool, int, bool, int]:
    """(start, end, clamped, oldest, end_clamped, latest). Raises ValueError for an invalid request."""
    if days is not None and not days > 0:
        raise ValueError("--days must be > 0")
    if ledgers_per_day <= 0:
        raise ValueError("--ledgers-per-day must be > 0")
    for name, v in (("--start-ledger", start), ("--end-ledger", end)):
        if v is not None and v < 1:
            raise ValueError(f"{name} must be >= 1")
    if start is not None and end is not None and start > end:
        raise ValueError(f"--start-ledger {start} is after --end-ledger {end}")
    health = rpc.call("getHealth")
    latest = _ledger_field(health, "latestLedger", "getHealth")
    oldest = _ledger_field(health, "oldestLedger", "getHealth")
    end_clamped = end is not None and end > latest
    end = min(end if end is not None else latest, latest)
    if start is None:
        if days is None:
            raise ValueError("give --days or --start-ledger")
        start = end - int(days * ledgers_per_day)
    clamped = start < oldest
    start = max(start, oldest, 1)
    if start > end:
        raise ValueError(f"window is empty: start {start} > end {end} (RPC keeps {oldest}..{latest})")
    return start, end, clamped, oldest, end_clamped, latest


def main(argv: list[str] | None = None, rpc: RpcClient | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rpc", required=True,
                    help="Stellar mainnet RPC https:// URL that serves getEvents (Stellar's list of RPC providers); "
                         "only scheme and host are written to the reports")
    ap.add_argument("--pool", action="append", required=True, help="Blend V2 pool contract ID (C...), repeatable")
    ap.add_argument("--days", type=float)
    ap.add_argument("--start-ledger", type=int)
    ap.add_argument("--end-ledger", type=int)
    ap.add_argument("--ledgers-per-day", type=int, default=17280)
    ap.add_argument("--all-types", action="store_true", help="also count bad-debt and interest auctions")
    ap.add_argument("--sleep", type=float, default=0.25, help="seconds between RPC calls")
    ap.add_argument("--out", default="census.json")
    ap.add_argument("--summary", default="census.md")
    args = ap.parse_args(argv)
    for pool in args.pool:
        try:
            vb, payload = strkey_decode(pool)
        except (ValueError, binascii.Error):
            vb, payload = -1, b""
        if vb != CONTRACT_VB or len(payload) != 32:
            ap.error(f"--pool must be a contract ID (C...): {pool}")
    origin = sanitize_rpc(args.rpc)
    if rpc is None:
        if urllib.parse.urlsplit(args.rpc).scheme != "https":
            ap.error(f"--rpc must be an https:// URL, got {origin}")
        rpc = RpcClient(args.rpc, sleep=args.sleep)
    try:
        network_ok, network_reason = check_network(rpc)
        start, end, clamped, oldest, end_clamped, latest = resolve_window(
            rpc, args.days, args.start_ledger, args.end_ledger, args.ledgers_per_day)
        events, info = fetch_events(rpc, args.pool, start, end)
    except (ValueError, RuntimeError) as exc:
        print(f"census aborted, nothing written: {exc}", file=sys.stderr)
        return 2
    types = {0, 1, 2} if args.all_types else {USER_LIQUIDATION}
    auctions, skipped, anomalies, failed_calls = build_auctions(events, types)
    summary = summarize(auctions)
    reasons = list(info.issues)
    if end_clamped:
        reasons.insert(0, f"requested end ledger {args.end_ledger} is past the RPC's latest ledger {latest}; "
                          f"clamped to {end}")
    if clamped:
        reasons.insert(0, f"requested window starts before RPC retention (oldest ledger {oldest})")
    if skipped:
        reasons.append(f"{skipped} malformed auction events dropped")
    if anomalies:
        reasons.append(f"{anomalies} auction events inconsistent with the instance model dropped")
    if not network_ok:
        reasons.insert(0, network_reason)
    meta = {"rpc": origin, "pools": sorted(set(args.pool)), "start_ledger": start, "end_ledger": end,
            "network_verified": network_ok, "clamped": clamped, "end_clamped": end_clamped,
            "complete": not reasons, "incomplete_reasons": reasons,
            "oldest_ledger_at_start": oldest, "oldest_ledger_seen_while_paging": info.oldest_ledger_seen,
            "auction_types": sorted(types), "events_fetched": len(events), "duplicates_dropped": info.duplicates,
            "events_skipped": skipped, "anomalies": anomalies, "failed_call_events": failed_calls, "pages": info.pages, "rpc_calls": rpc.calls,
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    report = {"meta": meta, "summary": summary,
              "auctions": [{**a.__dict__, "fills": [f.__dict__ for f in a.fills]} for a in auctions]}
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
    md = markdown(summary, meta)
    with open(args.summary, "w", encoding="utf-8") as fh:
        fh.write(md)
    print(md, end="")
    if skipped or anomalies:
        print(f"warning: {skipped} malformed and {anomalies} inconsistent events dropped; report is incomplete",
              file=sys.stderr)
    return 0 if meta["complete"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
