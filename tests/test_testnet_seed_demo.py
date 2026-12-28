"""Offline tests for scripts/testnet_seed_demo.sh: stubbed CLI and rustup, local RPC and
friendbot. No real network and no real account."""

from __future__ import annotations

import hashlib
import http.server
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path

from tests.test_testnet_redeploy import DATE_STUB, RUSTUP_STUB, TESTNET, FakeNetwork

ROOT = Path(__file__).resolve().parents[1]
GUARD_BYTES = b"\x00asm\x01\x00\x00\x00guard-selftest"
POOL_BYTES = b"\x00asm\x01\x00\x00\x00pool-selftest"
GUARD_SHA = hashlib.sha256(GUARD_BYTES).hexdigest()
POOL_SHA = hashlib.sha256(POOL_BYTES).hexdigest()

STELLAR_STUB = r'''#!/usr/bin/env python3
import hashlib, json, os, sys
from pathlib import Path
args = sys.argv[1:]
log = Path(os.environ["STUB_LOG"])
with log.open("a") as fh:
    fh.write(json.dumps(args) + "\n")
count = len(log.read_text().splitlines())
mode = os.environ.get("STUB_MODE", "")
def strkey(prefix, seed):
    digest = hashlib.sha256(seed.encode()).hexdigest().upper()
    return prefix + "".join(c if c in "ABCDEF234567" else "A" for c in digest)[:55].ljust(55, "A")
def signed():
    print("Signing transaction: " + hashlib.sha256(str(count).encode()).hexdigest(), file=sys.stderr)
def opt(name):
    return args[args.index(name) + 1]
TWO_TX = ["a" * 64, "b" * 64]
if args[:3] == ["contract", "asset", "deploy"] and mode in ("two-tx", "two-tx-cli-fails"):
    for tx in TWO_TX:
        print("Signing transaction: " + tx, file=sys.stderr)
    print(strkey("C", opt("--asset")))
    sys.exit(1 if mode == "two-tx-cli-fails" else 0)
if args[:1] == ["--version"]:
    print("stellar 30.0.1 (stub)")
elif args[:2] == ["contract", "build"]:
    out = Path("target/wasm32v1-none/release"); out.mkdir(parents=True, exist_ok=True)
    (out / "blend_fill_guard.wasm").write_bytes(bytes.fromhex(os.environ["STUB_GUARD_HEX"]))
    out = Path("contracts/testnet-doubles/target/wasm32v1-none/release")
    out.mkdir(parents=True, exist_ok=True)
    (out / "test_oracle.wasm").write_bytes(b"oracle")
    (out / "test_backstop.wasm").write_bytes(b"backstop")
    (out / "test_filler.wasm").write_bytes(b"filler")
elif args[:2] == ["keys", "generate"]:
    pass
elif args[:2] == ["keys", "address"]:
    print(strkey("G", args[2]))
elif args[:3] == ["tx", "new", "change-trust"]:
    signed()
elif args[:3] == ["contract", "asset", "deploy"]:
    signed(); print(strkey("C", opt("--asset")))
elif args[:2] == ["contract", "deploy"]:
    signed(); print(strkey("C", opt("--wasm") + " ".join(args)))
elif args[:2] == ["contract", "invoke"]:
    fn = args[args.index("--") + 1]
    if fn == "get_auction":
        col = strkey("C", "FGCOL:" + strkey("G", "admin"))
        debt = strkey("C", "FGDEBT:" + strkey("G", "admin"))
        lot = {} if mode == "empty-auction" else {col: "1"}
        print(json.dumps({"bid": {debt: "1"}, "block": 4321, "lot": lot}))
    elif not (mode == "no-hash" and fn == "set_status"):
        signed(); print("null")
else:
    print("unexpected stub call: " + " ".join(args), file=sys.stderr); sys.exit(99)
'''


class AllSuccess(dict):
    def get(self, key, *_):
        return self[key] if key in self else "SUCCESS"


TX_A, TX_B = "a" * 64, "b" * 64


class SeedNetwork(FakeNetwork):
    def do_GET(self):  # noqa: N802
        FakeNetwork.hits.append("friendbot")
        addr = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)["addr"][0]
        self._send(json.dumps(
            {"hash": hashlib.sha256(addr.encode()).hexdigest(), "successful": True}).encode())


class SeedScriptTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SeedNetwork)
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        FakeNetwork.network_name = TESTNET
        FakeNetwork.raw_network = None
        FakeNetwork.redirect_network = False
        FakeNetwork.headers_seen = []
        FakeNetwork.hits = []
        FakeNetwork.tx_status = AllSuccess()
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.tree = self.tmp / "tree"
        (self.tree / "scripts").mkdir(parents=True)
        for name in ("testnet_seed_demo.sh", "testnet_lib.sh", "testnet_rpc.py"):
            shutil.copy(ROOT / "scripts" / name, self.tree / "scripts" / name)
        wasm_dir = self.tree / "contracts" / "fill-guard" / "wasm"
        wasm_dir.mkdir(parents=True)
        (wasm_dir / "pool_v2.0.0.wasm").write_bytes(POOL_BYTES)
        subprocess.run(["git", "init", "-q"], cwd=self.tree, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                        "--allow-empty", "-m", "t"], cwd=self.tree, check=True)
        bindir = self.tmp / "bin"
        bindir.mkdir()
        for name, body in (("stellar", STELLAR_STUB), ("rustup", RUSTUP_STUB), ("date", DATE_STUB),
                           ("sleep", "#!/usr/bin/env bash\n")):
            (bindir / name).write_text(body)
            (bindir / name).chmod(0o755)
        self.log = self.tmp / "calls.jsonl"
        self.records = self.tmp / "records"
        self.env = {
            "PATH": f"{bindir}:{os.environ['PATH']}",
            "HOME": str(self.tmp / "home"),
            "FILLGUARD_SELFTEST": "1",
            "FILLGUARD_SELFTEST_WASM_SHA256": GUARD_SHA,
            "FILLGUARD_SELFTEST_POOL_SHA256": POOL_SHA,
            "FILLGUARD_TESTNET_RPC": self.url,
            "FILLGUARD_FRIENDBOT_URL": self.url,
            "FILLGUARD_RECORD_ROOT": str(self.records),
            "STUB_LOG": str(self.log),
            "STUB_GUARD_HEX": GUARD_BYTES.hex(),
        }

    def run_script(self, *args, mode="", answer="SEED TESTNET\n"):
        return subprocess.run(
            ["bash", str(self.tree / "scripts" / "testnet_seed_demo.sh"), *args],
            input=answer, capture_output=True, text=True,
            env=dict(self.env, STUB_MODE=mode), timeout=240,
        )

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def invoked(self):
        return [c[c.index("--") + 1:] for c in self.calls() if c[:2] == ["contract", "invoke"]]

    def state(self):
        [run] = sorted(self.records.iterdir())
        return (run / "state.env").read_text()

    def summaries(self):
        return sorted((self.tree / "docs" / "testnet").glob("seed-*.md"))

    def test_dry_run_makes_no_network_call(self):
        r = self.run_script("--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(FakeNetwork.hits, [])
        self.assertFalse(self.records.exists())

    def test_unpinned_pool_wasm_refused(self):
        (self.tree / "contracts/fill-guard/wasm/pool_v2.0.0.wasm").write_bytes(b"other")
        r = self.run_script()
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(FakeNetwork.hits, [])

    def test_confirmation_refused_creates_nothing(self):
        r = self.run_script(answer="DEPLOY TESTNET\n")
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("friendbot", FakeNetwork.hits)
        self.assertFalse(self.records.exists())

    def test_mainnet_rpc_refused(self):
        FakeNetwork.network_name = "Public Global Stellar Network ; September 2015"
        r = self.run_script()
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(self.records.exists())

    def test_success_reproduces_the_fixture(self):
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        state = self.state()
        self.assertIn("result=SUCCESS", state)
        self.assertIn("auction_block=4321", state)
        self.assertEqual(FakeNetwork.hits.count("friendbot"), 7)
        calls = self.invoked()
        self.assertEqual([c[0] for c in calls].count("mint"), 8)
        self.assertEqual([c[c.index("--price") + 1] for c in calls if c[0] == "set_price"],
                         ["10000000", "10000000", "6000000"])
        requests = [json.loads(c[c.index("--requests") + 1]) for c in calls if c[0] == "submit"]
        self.assertEqual(
            [[(q["request_type"], q["amount"]) for q in batch] for batch in requests],
            [[(0, "500000000000")], [(2, "100000000000")], [(2, "100000000000")],
             [(2, "10000000000"), (4, "5000000000")]])
        [auction] = [c for c in calls if c[0] == "new_auction"]
        self.assertEqual(auction[auction.index("--percent") + 1], "100")
        deploys = [c for c in self.calls() if c[:2] == ["contract", "deploy"]]
        constructed = {Path(c[c.index("--wasm") + 1]).stem: c[c.index("--") + 1:]
                       for c in deploys if "--" in c}
        # the bot reads the backstop LP token and asks a filler contract who owns it
        self.assertEqual(constructed["test_backstop"][0::2], ["--blnd", "--usdc"])
        owners = [c[c.index("--") + 2] for c in deploys
                  if c[c.index("--wasm") + 1].endswith("test_filler.wasm")]
        self.assertEqual(len(set(owners)), 2)
        for needle in ("filler_op_a_contract", "filler_op_b_contract", "worker_a_account"):
            self.assertIn(needle, state)
        [summary] = self.summaries()
        text = summary.read_text()
        self.assertIn("test LP token", text)
        for needle in ("4321", "not a production Blend pool", "set_price", "new_auction_1_tx"):
            self.assertIn(needle, text)
        self.assertNotIn(str(self.tmp), text)
        recorded = [line for line in state.splitlines() if "_tx=" in line]
        # every signed transaction and funding is confirmed
        self.assertEqual(FakeNetwork.hits.count("getTransaction"), len(recorded))

    def test_write_without_a_transaction_hash_fails(self):
        r = self.run_script(mode="no-hash")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("FAILED at set_status", self.state())
        self.assertEqual(self.summaries(), [])

    def test_auction_without_the_expected_lot_fails(self):
        r = self.run_script(mode="empty-auction")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("FAILED at get_auction", self.state())
        self.assertEqual(self.summaries(), [])

    def recorded_status(self):
        """Last value wins: a hash is written as unknown first and resolved afterwards."""
        return dict(line.split("=", 1) for line in self.state().splitlines())

    def test_cli_failure_after_two_signatures_keeps_both_hashes(self):
        r = self.run_script(mode="two-tx-cli-fails")
        self.assertNotEqual(r.returncode, 0)
        state = self.recorded_status()
        self.assertEqual(state["asset-FGCOL_1_tx"], TX_A)
        self.assertEqual(state["asset-FGCOL_2_tx"], TX_B)
        self.assertEqual(state["asset-FGCOL_1_status"], "confirmed")
        self.assertEqual(state["asset-FGCOL_2_status"], "confirmed")
        self.assertIn("asset-FGCOL_contract_id", state)
        self.assertIn("FAILED at asset-FGCOL", self.state())
        self.assertEqual(self.summaries(), [])

    def test_partial_confirmation_marks_failed_and_still_checks_the_rest(self):
        FakeNetwork.tx_status = AllSuccess({TX_A: "FAILED"})
        r = self.run_script(mode="two-tx")
        self.assertNotEqual(r.returncode, 0)
        state = self.recorded_status()
        self.assertEqual(state["asset-FGCOL_1_status"], "FAILED")
        self.assertEqual(state["asset-FGCOL_2_status"], "confirmed")
        self.assertEqual(self.summaries(), [])

    def test_unconfirmed_transaction_stays_unknown(self):
        FakeNetwork.tx_status = AllSuccess({TX_B: "NOT_FOUND"})
        r = self.run_script(mode="two-tx")
        self.assertNotEqual(r.returncode, 0)
        state = self.recorded_status()
        self.assertEqual(state["asset-FGCOL_1_status"], "confirmed")
        self.assertEqual(state["asset-FGCOL_2_status"], "unknown")


class AuctionParserTest(unittest.TestCase):
    DEBT, COL = "CDEBT", "CCOL"

    def parse(self, bid, lot, block=7):
        return subprocess.run(
            ["python3", str(ROOT / "scripts" / "testnet_rpc.py"), "auction", self.DEBT, self.COL],
            input=json.dumps({"bid": bid, "lot": lot, "block": block}),
            capture_output=True, text=True,
        )

    def test_positive_integer_quantities_accepted(self):
        for amount in ("5000000000", 1):
            r = self.parse({self.DEBT: amount}, {self.COL: amount})
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "7"), r.stderr)

    def test_malformed_quantities_refused(self):
        for amount in ("0", 0, "-1", -1, "1.5", 1.5, "abc", "", " 1", "01", True, None, [], {}):
            for bid, lot in (({self.DEBT: amount}, {self.COL: "1"}),
                             ({self.DEBT: "1"}, {self.COL: amount})):
                with self.subTest(bid=bid, lot=lot):
                    self.assertNotEqual(self.parse(bid, lot).returncode, 0)


if __name__ == "__main__":
    unittest.main()
