"""Offline tests for scripts/blend_auction_census.py with synthetic getEvents responses."""
import base64
import contextlib
import io
import json
import os
import struct
import tempfile
import unittest

from scripts import blend_auction_census as bc

POOL = bc.strkey(bc.CONTRACT_VB, b"\x01" * 32)
POOL2 = bc.strkey(bc.CONTRACT_VB, b"\x02" * 32)
USER = bc.strkey(bc.ACCOUNT_VB, b"\x10" * 32)
USER2 = bc.strkey(bc.ACCOUNT_VB, b"\x11" * 32)
FILLER_A = bc.strkey(bc.ACCOUNT_VB, b"\xaa" * 32)
FILLER_B = bc.strkey(bc.ACCOUNT_VB, b"\xbb" * 32)
XLM = bc.strkey(bc.CONTRACT_VB, b"\x30" * 32)
USDC = bc.strkey(bc.CONTRACT_VB, b"\x31" * 32)


# Minimal ScVal encoder, the inverse of the decoder under test.
def _pad(b):
    return b + b"\0" * ((4 - len(b) % 4) % 4)


def sym(s):
    return struct.pack(">iI", 15, len(s)) + _pad(s.encode())


def u32(v):
    return struct.pack(">iI", 3, v)


def i128(v):
    return struct.pack(">iqQ", 10, v >> 64, v & ((1 << 64) - 1))


def addr(key):
    vb, payload = bc.strkey_decode(key)
    if vb == bc.ACCOUNT_VB:
        return struct.pack(">iii", 18, 0, 0) + payload
    return struct.pack(">ii", 18, 1) + payload


def vec(items):
    return struct.pack(">iII", 16, 1, len(items)) + b"".join(items)


def scmap(pairs):
    return struct.pack(">iII", 17, 1, len(pairs)) + b"".join(k + v for k, v in pairs)


def void():
    return struct.pack(">i", 1)


def b64(x):
    return base64.b64encode(x).decode()


def auction_data(block, bid, lot):
    return scmap([(sym("bid"), scmap([(addr(k), i128(v)) for k, v in bid.items()])),
                  (sym("block"), u32(block)),
                  (sym("lot"), scmap([(addr(k), i128(v)) for k, v in lot.items()]))])


_seq = [0]


def event(name, ledger, user=USER, pool=POOL, atype=0, data=None, ok=True):
    _seq[0] += 1
    return {"type": "contract", "ledger": ledger, "contractId": pool, "id": f"{ledger:010d}-{_seq[0]:04d}",
            "pagingToken": f"{ledger:010d}-{_seq[0]:04d}", "txHash": f"tx{_seq[0]}",
            "topic": [b64(sym(name)), b64(u32(atype)), b64(addr(user))],
            "value": b64(data if data is not None else void()), "inSuccessfulContractCall": ok}


def new_auction(ledger, block, percent=100, **kw):
    return event("new_auction", ledger, data=vec([u32(percent), auction_data(block, {USDC: 1000}, {XLM: 5000})]), **kw)


def fill(ledger, filler, percent, block=101, lot=2500, bid=500, **kw):
    # scale_auction keeps the original AuctionData.block in the filled part, so `block` names the instance.
    return event("fill_auction", ledger,
                 data=vec([addr(filler), i128(percent), auction_data(block, {USDC: bid}, {XLM: lot})]), **kw)


class FakeRpc(bc.RpcClient):
    """Serves getHealth and paginated getEvents from a fixed list."""

    def __init__(self, events, page=2, latest=1000, oldest=100, overlap=0, stuck=False,
                 oldest_by_page=None, passphrase=bc.MAINNET_PASSPHRASE, page_latest=None):
        super().__init__("https://rpc.example", sleep=0, nap=lambda s: None)
        self.events, self.page, self.latest, self.oldest, self.requests = events, page, latest, oldest, []
        self.overlap, self.stuck, self.oldest_by_page = overlap, stuck, oldest_by_page or []
        self.event_pages = 0
        self.passphrase, self.page_latest = passphrase, page_latest

    def call(self, method, params=None):
        self.calls += 1
        self.requests.append((method, params))
        if method == "getHealth":
            return {"latestLedger": self.latest, "oldestLedger": self.oldest}
        if method == "getNetwork":
            return {"passphrase": self.passphrase, "protocolVersion": 23}
        assert method == "getEvents"
        pools = set(params["filters"][0]["contractIds"])
        rows = [e for e in self.events if e["contractId"] in pools]
        if "startLedger" in params or self.stuck:
            rows = [e for e in rows if e["ledger"] >= params.get("startLedger", 0)]
        else:
            cur = params["pagination"]["cursor"]
            before = [e for e in rows if e["pagingToken"] <= cur]
            after = [e for e in rows if e["pagingToken"] > cur]
            # overlap: resend the previous page's tail together with new events
            rows = (before[len(before) - self.overlap:] + after) if self.overlap and after else after
        page = rows[: self.page]
        oldest = self.oldest_by_page[self.event_pages] if self.event_pages < len(self.oldest_by_page) else self.oldest
        self.event_pages += 1
        cursor = page[-1]["pagingToken"] if page else None
        latest = self.page_latest if self.page_latest is not None else self.latest
        return {"events": page, "latestLedger": latest, "oldestLedger": oldest, "cursor": cursor}


class DecodeTests(unittest.TestCase):
    def test_strkey_roundtrip_and_checksum(self):
        vb, payload = bc.strkey_decode(POOL)
        self.assertEqual((vb, payload), (bc.CONTRACT_VB, b"\x01" * 32))
        self.assertTrue(POOL.startswith("C") and USER.startswith("G"))
        broken = POOL[:-1] + ("A" if POOL[-1] != "A" else "B")
        with self.assertRaises(ValueError):
            bc.strkey_decode(broken)

    def test_fill_event_decodes(self):
        name, atype, user, data = bc.parse_event(fill(200, FILLER_A, 40))
        self.assertEqual((name, atype, user), ("fill_auction", 0, USER))
        self.assertEqual(data[0], FILLER_A)
        self.assertEqual(data[1], 40)
        self.assertEqual(data[2]["lot"], {XLM: 2500})

    def test_negative_i128(self):
        self.assertEqual(bc.decode_scval_b64(b64(i128(-5))), -5)

    def test_symbol_filter_matches_encoder(self):
        self.assertEqual(bc.symbol_xdr_b64("fill_auction"), b64(sym("fill_auction")))


class AnalysisTests(unittest.TestCase):
    def build(self, events, types=frozenset({0})):
        auctions, skipped, anomalies, failed = bc.build_auctions(events, set(types))
        self.anomalies, self.failed = anomalies, failed
        return auctions, skipped

    def test_multi_fill_distinct_fillers_and_gap(self):
        events = [new_auction(100, 101), fill(110, FILLER_A, 50), fill(113, FILLER_B, 100)]
        auctions, skipped = self.build(events)
        s = bc.summarize(auctions)
        self.assertEqual(skipped, 0)
        self.assertEqual(s["auctions_with_2plus_fills"], 1)
        self.assertEqual(s["auctions_with_2plus_distinct_fillers"], 1)
        self.assertEqual(s["median_ledgers_first_to_second_fill"], 3)
        self.assertEqual(s["median_ledgers_auction_start_to_first_fill"], 9)
        self.assertEqual(s["partial_fills"], 1)
        self.assertEqual(auctions[0].end, "full_fill")

    def test_same_filler_twice_is_not_competition(self):
        events = [new_auction(100, 101), fill(110, FILLER_A, 50), fill(110, FILLER_A, 100)]
        s = bc.summarize(self.build(events)[0])
        self.assertEqual(s["auctions_with_2plus_fills"], 1)
        self.assertEqual(s["auctions_with_2plus_distinct_fillers"], 0)
        self.assertEqual(s["auctions_with_2plus_fillers_same_ledger"], 0)

    def test_same_ledger_two_fillers(self):
        events = [new_auction(100, 101), fill(120, FILLER_A, 60), fill(120, FILLER_B, 100),
                  new_auction(130, 131, user=USER2), fill(140, FILLER_A, 100, block=131, user=USER2)]
        s = bc.summarize(self.build(events)[0])
        self.assertEqual(s["auctions_with_1plus_fill"], 2)
        self.assertEqual(s["auctions_with_2plus_fillers_same_ledger"], 1)
        self.assertEqual(s["share_of_filled_with_2plus_fillers_same_ledger"], 0.5)

    def test_denominators_one_filled_one_never_filled(self):
        events = [new_auction(100, 101), fill(110, FILLER_A, 100),
                  new_auction(120, 121, user=USER2)]
        s = bc.summarize(self.build(events)[0])
        self.assertEqual(s["auctions_created_in_window"], 2)
        self.assertEqual(s["auctions_created_in_window_never_filled"], 1)
        self.assertEqual(s["auctions_with_1plus_fill"], 1)
        self.assertEqual(s["auctions_with_1plus_fill_created_before_window"], 0)
        self.assertEqual(s["share_of_filled_with_2plus_fills"], 0.0)

    def test_full_fill_then_new_auction_for_same_user_is_separate(self):
        events = [new_auction(100, 101), fill(105, FILLER_A, 100), new_auction(200, 201),
                  fill(205, FILLER_B, 100, block=201)]
        auctions, _ = self.build(events)
        self.assertEqual(len(auctions), 2)
        self.assertEqual(bc.summarize(auctions)["auctions_with_2plus_fills"], 0)

    def test_fill_without_new_auction_counts_with_creation_not_seen(self):
        auctions, _ = self.build([fill(150, FILLER_A, 30, block=90), fill(151, FILLER_B, 100, block=90)])
        s = bc.summarize(auctions)
        self.assertEqual(s["auctions_created_in_window"], 0)
        self.assertEqual(s["auctions_with_1plus_fill_created_before_window"], 1)
        self.assertEqual(s["auctions_with_2plus_distinct_fillers"], 1)
        self.assertIsNone(s["median_ledgers_auction_start_to_first_fill"])

    def test_block_separates_instances_when_events_are_missing(self):
        # Two partial fills of different auction instances for the same user, with no new_auction or
        # end event in between (incomplete pages, or rounding closed the first). They must not merge.
        auctions, _ = self.build([fill(150, FILLER_A, 40, block=90), fill(300, FILLER_B, 40, block=290)])
        self.assertEqual(len(auctions), 2)
        self.assertEqual([a.end for a in auctions], ["replaced", None])
        self.assertEqual(bc.summarize(auctions)["auctions_with_2plus_distinct_fillers"], 0)

    def test_partial_fill_does_not_claim_open(self):
        auctions, _ = self.build([new_auction(100, 101), fill(110, FILLER_A, 99)])
        self.assertIsNone(auctions[0].end)  # rounding may have closed it; no end is claimed either way

    def test_fill_after_end_is_an_anomaly_not_a_merge(self):
        events = [new_auction(100, 101), fill(110, FILLER_A, 100), fill(111, FILLER_B, 50)]
        auctions, _ = self.build(events)
        self.assertEqual(self.anomalies, 1)
        self.assertEqual(bc.summarize(auctions)["fills"], 1)

    def test_delete_closes_and_other_types_filtered(self):
        events = [new_auction(100, 101), event("delete_auction", 102), fill(103, FILLER_A, 100, atype=2)]
        auctions, _ = self.build(events)
        self.assertEqual([a.end for a in auctions], ["delete"])
        all_types, _ = self.build(events, {0, 1, 2})
        self.assertEqual(len(all_types), 2)

    def test_malformed_and_failed_events_are_skipped(self):
        bad_b64 = dict(fill(110, FILLER_A, 50), value="%%%not-base64")
        truncated = dict(fill(111, FILLER_A, 50))
        truncated["value"] = truncated["value"][:12]
        wrong_shape = event("fill_auction", 112, data=vec([u32(1)]))
        failed_call = fill(113, FILLER_B, 100, ok=False)
        auctions, skipped = self.build([new_auction(100, 101), bad_b64, truncated, wrong_shape, failed_call])
        self.assertEqual(skipped, 3)  # malformed only; the failed call is counted apart
        self.assertEqual(self.failed, 1)
        self.assertEqual(bc.summarize(auctions)["fills"], 0)

    def test_percent_and_amounts_are_validated(self):
        bad = [fill(110, FILLER_A, 0), fill(111, FILLER_A, 101), fill(112, FILLER_A, 50, lot=-1),
               new_auction(113, 114, percent=0, user=USER2)]
        auctions, skipped = self.build([new_auction(100, 101)] + bad)
        self.assertEqual(skipped, 4)
        self.assertEqual(bc.summarize(auctions)["fills"], 0)

    def test_value_totals_per_asset(self):
        events = [new_auction(100, 101), fill(110, FILLER_A, 50, lot=10, bid=2), fill(111, FILLER_B, 100, lot=7, bid=1)]
        s = bc.summarize(self.build(events)[0])
        self.assertEqual(s["lot_total_raw_by_asset"], {XLM: 17})
        self.assertEqual(s["bid_total_raw_by_asset"], {USDC: 3})


class RpcAndCliTests(unittest.TestCase):
    def test_pagination_follows_cursor_and_stops_at_end_ledger(self):
        events = [new_auction(100 + i, 101 + i, user=bc.strkey(bc.ACCOUNT_VB, bytes([i]) * 32)) for i in range(7)]
        rpc = FakeRpc(events, page=2)
        got, info = bc.fetch_events(rpc, [POOL], 100, 104)
        self.assertTrue(info.complete)
        self.assertEqual([e["ledger"] for e in got], [100, 101, 102, 103, 104])
        self.assertIn("startLedger", rpc.requests[0][1])
        self.assertNotIn("startLedger", rpc.requests[1][1])
        self.assertEqual(rpc.requests[1][1]["pagination"]["cursor"], got[1]["pagingToken"])

    def test_more_than_five_pools_are_split(self):
        pools = [bc.strkey(bc.CONTRACT_VB, bytes([i]) * 32) for i in range(1, 8)]
        rpc = FakeRpc([new_auction(150, 151, pool=pools[6])])
        got, _ = bc.fetch_events(rpc, pools, 100, 1000)
        self.assertEqual(len(got), 1)
        self.assertEqual(sorted(len(p["filters"][0]["contractIds"]) for m, p in rpc.requests if "startLedger" in p),
                         [2, 5])

    def test_retry_on_http_429(self):
        import urllib.error
        replies = [urllib.error.HTTPError("u", 429, "slow down", {}, None),
                   json.dumps({"result": {"latestLedger": 5}}).encode()]

        def post(url, body):
            r = replies.pop(0)
            if isinstance(r, Exception):
                raise r
            return r

        naps = []
        rpc = bc.RpcClient("https://x.example", sleep=0, post=post, nap=naps.append)
        self.assertEqual(rpc.call("getHealth"), {"latestLedger": 5})
        self.assertIn(1, naps)

    def test_http_refuses_non_https_schemes(self):
        for url in ("file:///etc/passwd", "http://example.org", "ftp://example.org/x"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                bc.RpcClient._http(url, b"{}")

    def test_https_opener_has_no_file_handler(self):
        import urllib.error
        import urllib.request
        captured = {}
        real = urllib.request.OpenerDirector.open

        def fake_open(self, req, timeout=None):
            captured["schemes"] = sorted(self.handle_open)
            raise urllib.error.URLError("offline")

        urllib.request.OpenerDirector.open = fake_open
        try:
            with self.assertRaises(urllib.error.URLError):
                bc.RpcClient._http("https://rpc.invalid", b"{}")
        finally:
            urllib.request.OpenerDirector.open = real
        self.assertEqual(captured["schemes"], ["https"])

    def test_duplicate_events_across_pages_are_dropped(self):
        events = [new_auction(100, 101), fill(110, FILLER_A, 50), fill(111, FILLER_B, 100)]
        rpc = FakeRpc(events, page=2, overlap=1)  # each page resends the previous page's last event
        got, info = bc.fetch_events(rpc, [POOL], 100, 1000)
        self.assertEqual(len(got), 3)
        self.assertGreaterEqual(info.duplicates, 1)
        self.assertTrue(info.complete)
        auctions, _, _, _ = bc.build_auctions(got, {0})
        s = bc.summarize(auctions)
        self.assertEqual(s["fills"], 2)
        self.assertEqual(s["lot_total_raw_by_asset"], {XLM: 5000})

    def test_repeated_pool_does_not_double_count(self):
        pools = [bc.strkey(bc.CONTRACT_VB, bytes([i]) * 32) for i in range(1, 6)] + [POOL]
        events = [new_auction(100, 101), fill(110, FILLER_A, 50), fill(111, FILLER_B, 100)]
        got, info = bc.fetch_events(FakeRpc(events, page=10), pools + [POOL], 100, 1000)
        self.assertEqual(len(got), 3)
        self.assertTrue(info.complete)

    def test_conflicting_payload_for_same_id_aborts(self):
        a = fill(110, FILLER_A, 50)
        b = dict(fill(110, FILLER_B, 50), id=a["id"], pagingToken=a["pagingToken"] + "x")
        with self.assertRaises(ValueError):
            bc.fetch_events(FakeRpc([new_auction(100, 101), a, b], page=10), [POOL], 100, 1000)

    def test_stuck_pagination_marks_incomplete(self):
        events = [new_auction(100 + i, 101 + i, user=bc.strkey(bc.ACCOUNT_VB, bytes([i]) * 32)) for i in range(5)]
        got, info = bc.fetch_events(FakeRpc(events, page=2, stuck=True), [POOL], 100, 1000)
        self.assertFalse(info.complete)
        self.assertEqual(len(got), 2)

    def test_retention_moving_while_paging_marks_incomplete(self):
        events = [new_auction(100 + i, 101 + i, user=bc.strkey(bc.ACCOUNT_VB, bytes([i]) * 32)) for i in range(5)]
        got, info = bc.fetch_events(FakeRpc(events, page=2, oldest_by_page=[100, 150]), [POOL], 100, 1000)
        self.assertFalse(info.complete)
        self.assertEqual(info.oldest_ledger_seen, 150)

    def test_resolve_window_validates(self):
        rpc = FakeRpc([])
        for kwargs in ({"days": 0}, {"days": -1}, {"start": 0}, {"start": 2000, "end": 1000},
                       {"start": 5000, "end": None}):
            with self.subTest(**kwargs), self.assertRaises(ValueError):
                bc.resolve_window(rpc, kwargs.get("days"), kwargs.get("start"), kwargs.get("end"), 17280)
        self.assertEqual(bc.resolve_window(rpc, None, 200, 300, 17280), (200, 300, False, 100, False, 1000))

    def test_sanitize_rpc_keeps_scheme_and_host_only(self):
        url = "https://user:s3cret@rpc.example.org:8443/v1/APIKEY123?token=TOPSECRET#frag"
        self.assertEqual(bc.sanitize_rpc(url), "https://rpc.example.org:8443")
        self.assertEqual(bc.sanitize_rpc("not a url"), "<invalid URL>")

    def test_error_messages_do_not_leak_url(self):
        import urllib.error
        url = "https://rpc.example.org/v1/APIKEY123?token=TOPSECRET"

        def post(u, body):
            raise urllib.error.HTTPError(u, 403, "forbidden", {}, None)

        rpc = bc.RpcClient(url, sleep=0, post=post, nap=lambda s: None)
        with self.assertRaises(RuntimeError) as ctx:
            rpc.call("getHealth")
        self.assertNotIn("APIKEY123", str(ctx.exception))
        self.assertNotIn("TOPSECRET", str(ctx.exception))
        self.assertIsNone(ctx.exception.__cause__)
        with self.assertRaises(ValueError) as ctx2:
            bc.RpcClient._http("http://u:pw@rpc.example.org/APIKEY123?t=TOPSECRET", b"{}")
        self.assertNotIn("TOPSECRET", str(ctx2.exception))
        self.assertNotIn("pw", str(ctx2.exception))

    def test_main_writes_sanitized_reports(self):
        secret_url = "https://user:pw@rpc.example.org/v1/APIKEY123?token=TOPSECRET"
        events = [new_auction(100, 101), fill(110, FILLER_A, 50), fill(110, FILLER_B, 100),
                  new_auction(120, 121, pool=POOL2), fill(125, FILLER_A, 100, block=121, pool=POOL2)]
        rpc = FakeRpc(events, page=3, latest=1000, oldest=100)
        with tempfile.TemporaryDirectory() as tmp:
            out, md = os.path.join(tmp, "c.json"), os.path.join(tmp, "c.md")
            code = bc.main(["--rpc", secret_url, "--pool", POOL, "--pool", POOL2, "--start-ledger", "100",
                            "--end-ledger", "900", "--out", out, "--summary", md], rpc=rpc)
            self.assertEqual(code, 0)
            raw = open(out, encoding="utf-8").read() + open(md, encoding="utf-8").read()
            report = json.loads(open(out, encoding="utf-8").read())
        for leak in ("APIKEY123", "TOPSECRET", "pw@", "/v1"):
            self.assertNotIn(leak, raw)
        self.assertEqual(report["meta"]["rpc"], "https://rpc.example.org")
        self.assertTrue(report["meta"]["complete"])
        self.assertEqual(report["summary"]["auctions_with_1plus_fill"], 2)
        self.assertEqual(report["summary"]["auctions_with_2plus_fillers_same_ledger"], 1)
        self.assertIn("Status: COMPLETE", raw)
        self.assertNotIn("most likely", raw)

    def test_main_marks_clamped_window_incomplete(self):
        rpc = FakeRpc([new_auction(150, 151)], latest=1000, oldest=100)
        with tempfile.TemporaryDirectory() as tmp:
            out, md = os.path.join(tmp, "c.json"), os.path.join(tmp, "c.md")
            code = bc.main(["--rpc", "https://rpc.example.org", "--pool", POOL, "--days", "1",
                            "--out", out, "--summary", md], rpc=rpc)
            report = json.loads(open(out, encoding="utf-8").read())
            text = open(md, encoding="utf-8").read()
        self.assertEqual(code, 3)
        self.assertFalse(report["meta"]["complete"])
        self.assertTrue(report["meta"]["clamped"])
        self.assertIn("Status: INCOMPLETE", text)

    def test_main_invalid_window_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, md = os.path.join(tmp, "c.json"), os.path.join(tmp, "c.md")
            code = bc.main(["--rpc", "https://rpc.example.org", "--pool", POOL, "--start-ledger", "2000",
                            "--end-ledger", "1000", "--out", out, "--summary", md], rpc=FakeRpc([]))
            self.assertEqual(code, 2)
            self.assertFalse(os.path.exists(out) or os.path.exists(md))

    def test_main_refuses_non_https_rpc(self):
        with self.assertRaises(SystemExit):
            bc.main(["--rpc", "http://rpc.example.org", "--pool", POOL, "--days", "1"])

    def test_rejects_non_contract_pool(self):
        for bad in (USER, "not-a-key"):
            with self.subTest(bad=bad), self.assertRaises(SystemExit):
                bc.main(["--rpc", "x", "--pool", bad, "--days", "1"], rpc=FakeRpc([]))


    def _run_main(self, rpc, extra=()):
        with tempfile.TemporaryDirectory() as tmp:
            out, md = os.path.join(tmp, "c.json"), os.path.join(tmp, "c.md")
            code = bc.main(["--rpc", "https://rpc.example.org", "--pool", POOL, "--start-ledger", "100",
                            "--end-ledger", "900", "--out", out, "--summary", md, *extra], rpc=rpc)
            report = json.loads(open(out, encoding="utf-8").read())
            text = open(md, encoding="utf-8").read()
        return code, report, text

    def test_malformed_or_inconsistent_events_make_report_incomplete(self):
        bad = dict(new_auction(105, 106), value="!!notbase64", id="bad1", pagingToken="0000000105-bad")
        late = fill(130, FILLER_B, 100)  # after the instance already ended at 110
        events = [new_auction(100, 101), bad, fill(110, FILLER_A, 100), late]  # RPC order: by ledger
        code, report, text = self._run_main(FakeRpc(events, page=10))
        self.assertEqual(code, 3)
        self.assertFalse(report["meta"]["complete"])
        reasons = " ".join(report["meta"]["incomplete_reasons"])
        self.assertIn("malformed", reasons)
        self.assertIn("inconsistent", reasons)

    def test_failed_call_events_alone_keep_report_complete(self):
        events = [new_auction(100, 101), fill(110, FILLER_A, 100), fill(111, FILLER_B, 100, ok=False)]
        code, report, _ = self._run_main(FakeRpc(events, page=10))
        self.assertEqual(code, 0)
        self.assertTrue(report["meta"]["complete"])
        self.assertEqual(report["meta"]["failed_call_events"], 1)

    def test_end_ledger_clamped_to_latest_is_recorded(self):
        code, report, _ = self._run_main(FakeRpc([new_auction(150, 151)], latest=500, page=10))
        self.assertEqual(code, 3)
        self.assertTrue(report["meta"]["end_clamped"])
        self.assertEqual(report["meta"]["end_ledger"], 500)
        self.assertIn("clamped to 500", " ".join(report["meta"]["incomplete_reasons"]))

    def test_page_behind_fixed_end_marks_incomplete(self):
        rpc = FakeRpc([new_auction(150, 151)], latest=1000, page_latest=800, page=10)
        code, report, _ = self._run_main(rpc)
        self.assertEqual(code, 3)
        self.assertIn("behind the fixed end ledger 900", " ".join(report["meta"]["incomplete_reasons"]))

    def test_non_mainnet_network_is_stamped_and_incomplete(self):
        rpc = FakeRpc([new_auction(150, 151)], passphrase="Test SDF Network ; September 2015", page=10)
        code, report, text = self._run_main(rpc)
        self.assertEqual(code, 3)
        self.assertFalse(report["meta"]["network_verified"])
        self.assertIn("NETWORK NOT VERIFIED", text)

    def test_getnetwork_failure_is_not_verified(self):
        class NoNetwork(FakeRpc):
            def call(self, method, params=None):
                if method == "getNetwork":
                    raise RuntimeError("RPC getNetwork at https://rpc.example.org: HTTP 404")
                return super().call(method, params)
        code, report, _ = self._run_main(NoNetwork([new_auction(150, 151)], page=10))
        self.assertEqual(code, 3)
        self.assertFalse(report["meta"]["network_verified"])

    def test_jsonrpc_error_body_is_not_echoed(self):
        body = json.dumps({"jsonrpc": "2.0", "id": 1,
                           "error": {"code": -32600, "message": "bad key APIKEY123 at https://x/TOPSECRET"}})
        rpc = bc.RpcClient("https://rpc.example.org", sleep=0, post=lambda u, b: body.encode(), nap=lambda s: None)
        with self.assertRaises(RuntimeError) as ctx:
            rpc.call("getEvents")
        msg = str(ctx.exception)
        self.assertIn("-32600", msg)
        self.assertNotIn("APIKEY123", msg)
        self.assertNotIn("TOPSECRET", msg)


class SchemaHardeningTests(unittest.TestCase):
    """Round 4: missing fields are no proof; remote values never reach messages."""

    CANARY = "canary-marker-not-a-credential"

    def _page_rpc(self, page):
        class OnePage(FakeRpc):
            def call(inner, method, params=None):
                if method == "getEvents":
                    inner.calls += 1
                    return page
                return super().call(method, params)
        return OnePage([], page=10)

    def test_page_without_oldest_or_events_aborts(self):
        for page in ({"latestLedger": 1000},
                     {"latestLedger": 1000, "oldestLedger": 100},
                     {"latestLedger": 1000, "events": []},
                     {"oldestLedger": 100, "events": []},
                     {"latestLedger": 1000, "oldestLedger": 100, "events": None}):
            with self.subTest(page=page):
                with self.assertRaises(bc.SchemaError):
                    bc.fetch_events(self._page_rpc(page), [POOL], 100, 900)

    def test_proven_empty_page_is_complete(self):
        page = {"latestLedger": 1000, "oldestLedger": 100, "events": []}
        got, info = bc.fetch_events(self._page_rpc(page), [POOL], 100, 900)
        self.assertEqual(got, [])
        self.assertTrue(info.complete)

    def test_event_outside_filter_or_before_start_aborts(self):
        other = "C" + POOL[1:-1] + ("B" if POOL[-1] != "B" else "C")
        outside = dict(new_auction(150, 151), contractId=other)
        early = new_auction(50, 51)
        for ev in (outside, early):
            with self.subTest(ev=ev["ledger"]):
                page = {"latestLedger": 1000, "oldestLedger": 10, "events": [ev]}
                with self.assertRaises(bc.SchemaError):
                    bc.fetch_events(self._page_rpc(page), [POOL], 100, 900)

    def test_event_without_official_id_aborts(self):
        ev = new_auction(150, 151)
        ev.pop("id")
        page = {"latestLedger": 1000, "oldestLedger": 100, "events": [ev]}
        with self.assertRaises(bc.SchemaError):
            bc.fetch_events(self._page_rpc(page), [POOL], 100, 900)

    def test_invalid_ledger_value_is_never_echoed(self):
        bad_pages = [
            {"latestLedger": self.CANARY, "oldestLedger": 100, "events": []},
            {"latestLedger": 1000, "oldestLedger": 100, "events": [dict(new_auction(150, 151), ledger=self.CANARY)]},
        ]
        for page in bad_pages:
            with self.subTest(page=str(page)[:40]):
                with self.assertRaises(bc.SchemaError) as ctx:
                    bc.fetch_events(self._page_rpc(page), [POOL], 100, 900)
                self.assertNotIn(self.CANARY, str(ctx.exception))

    def test_invalid_health_value_is_never_echoed_by_main(self):
        class BadHealth(FakeRpc):
            def call(inner, method, params=None):
                if method == "getHealth":
                    inner.calls += 1
                    return {"latestLedger": SchemaHardeningTests.CANARY, "oldestLedger": 100}
                return super().call(method, params)
        with tempfile.TemporaryDirectory() as tmp:
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                code = bc.main(["--rpc", "https://rpc.example/" + self.CANARY, "--pool", POOL, "--days", "1",
                                "--out", os.path.join(tmp, "c.json"), "--summary", os.path.join(tmp, "c.md")],
                               rpc=BadHealth([], page=10))
            self.assertEqual(code, 2)
            self.assertNotIn(self.CANARY, err.getvalue())
            self.assertFalse(os.path.exists(os.path.join(tmp, "c.json")))

    def test_new_events_out_of_order_abort(self):
        page = {"latestLedger": 1000, "oldestLedger": 100,
                "events": [new_auction(200, 201), dict(new_auction(150, 151), id="later-but-earlier")]}
        with self.assertRaises(bc.SchemaError):
            bc.fetch_events(self._page_rpc(page), [POOL], 100, 900)


class PageTailTests(unittest.TestCase):
    """Round 5: the whole page is validated in order before stopping at the end ledger."""

    def _rpc(self, events):
        page = {"latestLedger": 1000, "oldestLedger": 100, "events": events}

        class OnePage(FakeRpc):
            def call(inner, method, params=None):
                if method == "getEvents":
                    inner.calls += 1
                    return page
                return super().call(method, params)
        return OnePage([], page=10)

    def test_out_of_order_tail_after_end_fails_closed(self):
        # [110, 901, 111] with window 100..900: 111 must not be silently dropped.
        events = [new_auction(110, 111), new_auction(901, 902), new_auction(111, 112)]
        with self.assertRaises(bc.SchemaError):
            bc.fetch_events(self._rpc(events), [POOL], 100, 900)

    def test_other_pool_in_tail_after_end_fails_closed(self):
        other = "C" + POOL[1:-1] + ("B" if POOL[-1] != "B" else "C")
        events = [new_auction(110, 111), new_auction(901, 902), dict(new_auction(950, 951), contractId=other)]
        with self.assertRaises(bc.SchemaError):
            bc.fetch_events(self._rpc(events), [POOL], 100, 900)

    def test_malformed_tail_after_end_fails_closed(self):
        broken = new_auction(950, 951)
        broken.pop("id")
        events = [new_auction(110, 111), new_auction(901, 902), broken]
        with self.assertRaises(bc.SchemaError):
            bc.fetch_events(self._rpc(events), [POOL], 100, 900)

    def test_ordered_tail_collects_only_events_up_to_end(self):
        events = [new_auction(110, 111), new_auction(900, 901), new_auction(901, 902), new_auction(950, 951)]
        got, info = bc.fetch_events(self._rpc(events), [POOL], 100, 900)
        self.assertEqual([e["ledger"] for e in got], [110, 900])
        self.assertTrue(info.complete)


if __name__ == "__main__":
    unittest.main()
