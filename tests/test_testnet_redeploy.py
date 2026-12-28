"""Offline tests for scripts/testnet_redeploy.sh and scripts/testnet_rpc.py.

No real network and no real account: the Stellar CLI and rustup are replaced by stubs on PATH,
and the RPC and friendbot are a local HTTP server on 127.0.0.1. The script is copied into a
temporary tree so that nothing is written to the repository.
"""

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

ROOT = Path(__file__).resolve().parents[1]
TESTNET = "Test SDF Network ; September 2015"
WASM_BYTES = b"\x00asm\x01\x00\x00\x00fill-guard-selftest"
WASM_SHA = hashlib.sha256(WASM_BYTES).hexdigest()
CONTRACT = "C" + "A" * 55
ACCOUNT = "G" + "B" * 55
FUND_TX = "1" * 64
UPLOAD_TX = "2" * 64
DEPLOY_TX = "3" * 64

STELLAR_STUB = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
log = Path(os.environ["STUB_LOG"])
with log.open("a") as fh:
    fh.write(json.dumps({"args": args, "offline": os.environ.get("CARGO_NET_OFFLINE"),
                         "xdg": os.environ.get("XDG_CONFIG_HOME"),
                         "config_home": os.environ.get("STELLAR_CONFIG_HOME"),
                         "rpc_headers": os.environ.get("STELLAR_RPC_HEADERS"),
                         "account": os.environ.get("STELLAR_ACCOUNT")}) + "\n")
mode = os.environ.get("STUB_MODE", "")
if args[:1] == ["--version"]:
    print("stellar 30.0.1 (stub)"); sys.exit(0)
if args[:2] == ["contract", "build"]:
    out = Path("target/wasm32v1-none/release"); out.mkdir(parents=True, exist_ok=True)
    data = bytes.fromhex(os.environ["STUB_WASM_HEX"])
    if mode == "wrong-wasm":
        data += b"x"
    (out / "blend_fill_guard.wasm").write_bytes(data); sys.exit(0)
if args[:2] == ["keys", "generate"]:
    sys.exit(0)
if args[:2] == ["keys", "address"]:
    print(os.environ["STUB_ACCOUNT"]); sys.exit(0)
if args[:2] == ["contract", "upload"]:
    if mode == "upload-reuse":
        print("Skipping install because wasm already installed", file=sys.stderr)
    else:
        print("Signing transaction: " + "2" * 64, file=sys.stderr)
    print(os.environ["STUB_WASM_SHA"]); sys.exit(0)
if args[:2] == ["contract", "deploy"]:
    if mode == "deploy-signed-then-fails":
        print("Signing transaction: " + "3" * 64, file=sys.stderr)
        sys.exit(1)
    if mode != "deploy-nohash":
        print("Signing transaction: " + "3" * 64, file=sys.stderr)
    print(os.environ["STUB_CONTRACT"]); sys.exit(0)
if args[:2] == ["contract", "fetch"]:
    out = Path(args[args.index("--out-file") + 1])
    data = bytes.fromhex(os.environ["STUB_WASM_HEX"])
    if mode == "fetch-mismatch":
        data += b"tampered"
    out.write_bytes(data); sys.exit(0)
if args[:2] == ["contract", "invoke"]:
    if mode == "sim-other":
        print("error: HostError: Error(Contract, #7)", file=sys.stderr)
    else:
        print("error: HostError: Error(Contract, #1)", file=sys.stderr)
    sys.exit(1)
print("unexpected stub call: " + " ".join(args), file=sys.stderr); sys.exit(99)
'''

DATE_STUB = """#!/usr/bin/env bash
if [[ "$*" == "-u +%Y%m%dT%H%M%SZ" && -n "${STUB_FIXED_STAMP:-}" ]]; then echo "$STUB_FIXED_STAMP"; exit 0; fi
exec /bin/date "$@"
"""

RUSTUP_STUB = """#!/usr/bin/env bash
echo "stable-x86_64-unknown-linux-gnu (default)"
echo "1.100.1-x86_64-unknown-linux-gnu"
"""


class FakeNetwork(http.server.BaseHTTPRequestHandler):
    network_name = TESTNET
    raw_network: bytes | None = None
    tx_status: dict[str, str] = {}
    friendbot: dict | None = None
    redirect_network = False
    hits: list[str] = []
    headers_seen: list[dict] = []

    def log_message(self, *_):  # silence
        pass

    def _send(self, body: bytes, code: int = 200) -> None:
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):  # noqa: N802
        FakeNetwork.headers_seen.append({k.lower(): v for k, v in self.headers.items()})
        req = json.loads(self.rfile.read(int(self.headers["content-length"])))
        FakeNetwork.hits.append(req["method"])
        if req["method"] == "getNetwork" and FakeNetwork.redirect_network:
            self.send_response(302)
            self.send_header("location", "/elsewhere")
            self.end_headers()
            return
        if req["method"] == "getNetwork":
            if FakeNetwork.raw_network is not None:
                return self._send(FakeNetwork.raw_network)
            return self._send(json.dumps(
                {"jsonrpc": "2.0", "id": 1, "result": {"passphrase": FakeNetwork.network_name}}
            ).encode())
        if req["method"] == "getTransaction":
            status = FakeNetwork.tx_status.get(req["params"]["hash"], "NOT_FOUND")
            return self._send(json.dumps(
                {"jsonrpc": "2.0", "id": 1, "result": {"status": status, "ledger": 42}}
            ).encode())
        self._send(b'{"error":"unknown"}', 400)

    def do_GET(self):  # noqa: N802
        FakeNetwork.hits.append("friendbot")
        qs = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        assert qs["addr"] == [ACCOUNT]
        doc = FakeNetwork.friendbot if FakeNetwork.friendbot is not None else {
            "hash": FUND_TX, "successful": True}
        self._send(json.dumps(doc).encode())


class RedeployScriptTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeNetwork)
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        FakeNetwork.network_name = TESTNET
        FakeNetwork.raw_network = None
        FakeNetwork.friendbot = None
        FakeNetwork.redirect_network = False
        FakeNetwork.headers_seen = []
        FakeNetwork.tx_status = {FUND_TX: "SUCCESS", UPLOAD_TX: "SUCCESS", DEPLOY_TX: "SUCCESS"}
        FakeNetwork.hits = []
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.tree = self.tmp / "tree"
        (self.tree / "scripts").mkdir(parents=True)
        for name in ("testnet_redeploy.sh", "testnet_lib.sh", "testnet_rpc.py"):
            shutil.copy(ROOT / "scripts" / name, self.tree / "scripts" / name)
        subprocess.run(["git", "init", "-q"], cwd=self.tree, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                        "--allow-empty", "-m", "t"], cwd=self.tree, check=True)
        bindir = self.tmp / "bin"
        bindir.mkdir()
        (bindir / "stellar").write_text(STELLAR_STUB)
        (bindir / "rustup").write_text(RUSTUP_STUB)
        (bindir / "date").write_text(DATE_STUB)
        for f in bindir.iterdir():
            f.chmod(0o755)
        self.log = self.tmp / "calls.jsonl"
        self.records = self.tmp / "records"
        self.env = {
            "PATH": f"{bindir}:{os.environ['PATH']}",
            "HOME": str(self.tmp / "home"),
            "FILLGUARD_SELFTEST": "1",
            "FILLGUARD_SELFTEST_WASM_SHA256": WASM_SHA,
            "FILLGUARD_SELFTEST_WASM_SIZE": str(len(WASM_BYTES)),
            "FILLGUARD_TESTNET_RPC": self.url,
            "FILLGUARD_FRIENDBOT_URL": self.url,
            "FILLGUARD_RECORD_ROOT": str(self.records),
            "STUB_LOG": str(self.log),
            "STUB_WASM_HEX": WASM_BYTES.hex(),
            "STUB_WASM_SHA": WASM_SHA,
            "STUB_ACCOUNT": ACCOUNT,
            "STUB_CONTRACT": CONTRACT,
        }

    def run_script(self, *args, mode="", answer="DEPLOY TESTNET\n", **extra_env):
        env = dict(self.env, STUB_MODE=mode, **extra_env)
        return subprocess.run(
            ["bash", str(self.tree / "scripts" / "testnet_redeploy.sh"), *args],
            input=answer, capture_output=True, text=True, env=env, timeout=120,
        )

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def state(self):
        runs = sorted(self.records.iterdir())
        self.assertEqual(len(runs), 1)
        return runs[0], (runs[0] / "state.env").read_text()

    def public_summaries(self):
        d = self.tree / "docs" / "testnet"
        return sorted(d.glob("redeploy-*.md")) if d.exists() else []

    def test_cli_failure_after_signing_keeps_the_hash(self):
        r = self.run_script(mode="deploy-signed-then-fails")
        self.assertNotEqual(r.returncode, 0)
        _, state = self.state()
        self.assertIn(f"deploy_1_tx={DEPLOY_TX}", state)
        self.assertIn("deploy_1_status=unknown", state)
        self.assertEqual(self.public_summaries(), [])

    # --- refusals before any write -------------------------------------------------------

    def test_dry_run_makes_no_network_call_and_builds_offline_locked(self):
        r = self.run_script("--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(FakeNetwork.hits, [])
        build = [c for c in self.calls() if c["args"][:2] == ["contract", "build"]]
        self.assertEqual(len(build), 1)
        self.assertIn("--locked", build[0]["args"])
        self.assertEqual(build[0]["offline"], "true")
        self.assertFalse(self.records.exists())

    def test_wrong_wasm_refused(self):
        r = self.run_script(mode="wrong-wasm")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("differs from the audited artifact", r.stderr)
        self.assertEqual(FakeNetwork.hits, [])
        self.assertFalse(self.records.exists())

    def test_mainnet_rpc_refused(self):
        FakeNetwork.network_name = "Public Global Stellar Network ; September 2015"
        r = self.run_script()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not a Testnet RPC", r.stderr)
        self.assertNotIn("keys", [c["args"][0] for c in self.calls()])
        self.assertFalse(self.records.exists())

    def test_malformed_and_error_network_json_refused(self):
        for raw in (b"not json", b'{"error":{"code":-1},"result":{"passphrase":"%s"}}' % TESTNET.encode(),
                    b'{"result":"Test SDF Network ; September 2015"}'):
            FakeNetwork.raw_network = raw
            r = self.run_script()
            self.assertNotEqual(r.returncode, 0, raw)
            self.assertFalse(self.records.exists())

    def test_unexpected_rpc_envelopes_refused(self):
        body = '"result":{"passphrase":"%s"}' % TESTNET
        for raw in ('{"jsonrpc":"1.0","id":1,%s}' % body,
                    '{"jsonrpc":"2.0","id":2,%s}' % body,
                    '{"jsonrpc":"2.0","id":true,%s}' % body,
                    '{"jsonrpc":"2.0","id":"1",%s}' % body,
                    '{"id":1,%s}' % body,
                    '{"jsonrpc":"2.0","id":1,%s,"result":{"passphrase":"x"}}' % body,
                    '{"jsonrpc":"2.0","id":1,"result":{"passphrase":"%s","passphrase":"%s"}}' % (TESTNET, TESTNET)):
            FakeNetwork.raw_network = raw.encode()
            r = self.run_script()
            self.assertNotEqual(r.returncode, 0, raw)
            self.assertFalse(self.records.exists(), raw)

    def test_rpc_redirect_not_followed(self):
        FakeNetwork.redirect_network = True
        r = self.run_script()
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(FakeNetwork.hits, ["getNetwork"])
        self.assertFalse(self.records.exists())

    def test_hostile_curlrc_is_ignored(self):
        home = Path(self.env["HOME"])
        home.mkdir(parents=True, exist_ok=True)
        stolen = self.tmp / "stolen-output"
        (home / ".curlrc").write_text(
            f'header = "X-Hostile: 1"\noutput = "{stolen}"\ninsecure\nlocation\n')
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(FakeNetwork.headers_seen)
        self.assertTrue(all("x-hostile" not in h for h in FakeNetwork.headers_seen))
        self.assertFalse(stolen.exists())

    def test_invalid_account_from_cli_refused_without_funding(self):
        r = self.run_script(STUB_ACCOUNT="GNOT-A-REAL-ADDRESS")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("invalid account address", r.stderr)
        self.assertNotIn("friendbot", FakeNetwork.hits)
        _, state = self.state()
        self.assertNotIn("source_account=", state)

    def test_whitespace_in_valid_json_accepted(self):
        FakeNetwork.raw_network = (
            b'{ "jsonrpc" : "2.0", "id" : 1,\n "result" : { "passphrase" : "%s" } }' % TESTNET.encode())
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_confirmation_refused_creates_nothing(self):
        r = self.run_script(answer="yes\n")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not confirmed", r.stderr)
        self.assertNotIn("keys", [c["args"][0] for c in self.calls()])
        self.assertNotIn("friendbot", FakeNetwork.hits)
        self.assertFalse(self.records.exists())

    def test_url_with_credentials_or_query_refused(self):
        helper = ROOT / "scripts" / "testnet_rpc.py"
        for bad in ("https://user:pw@rpc.example", "https://rpc.example/?token=x",
                    "https://rpc.example/#frag", "http://rpc.example", "ftp://rpc.example",
                    "file:///etc/passwd"):
            r = subprocess.run(["python3", str(helper), "check-url", bad], capture_output=True)
            self.assertNotEqual(r.returncode, 0, bad)
        ok = subprocess.run(["python3", str(helper), "check-url", "https://soroban-testnet.stellar.org"])
        self.assertEqual(ok.returncode, 0)

    def test_selftest_mode_refuses_real_urls(self):
        r = self.run_script(FILLGUARD_TESTNET_RPC="https://soroban-testnet.stellar.org")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("needs local test URLs", r.stderr)
        self.assertEqual(self.calls(), [])

    # --- failures after the record is open ---------------------------------------------

    def test_failed_funding_stops_before_upload(self):
        FakeNetwork.tx_status[FUND_TX] = "FAILED"
        r = self.run_script()
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("upload", [c["args"][1] for c in self.calls() if len(c["args"]) > 1])
        _, state = self.state()
        self.assertIn(f"fund_tx={FUND_TX}", state)
        self.assertIn("FAILED at fund-confirm", state)
        self.assertEqual(self.public_summaries(), [])

    def test_unsuccessful_friendbot_response_refused(self):
        FakeNetwork.friendbot = {"hash": FUND_TX, "successful": False}
        r = self.run_script()
        self.assertNotEqual(r.returncode, 0)
        _, state = self.state()
        self.assertIn("FAILED at friendbot", state)

    def test_deploy_without_hash_fails_and_keeps_contract_id(self):
        r = self.run_script(mode="deploy-nohash")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("unconfirmed", r.stderr)
        run, state = self.state()
        self.assertIn(f"contract_id={CONTRACT}", state)
        self.assertNotIn("deploy_tx=", state)
        self.assertIn("FAILED at deploy", state)
        self.assertTrue((run / "deploy.stdout").exists() and (run / "deploy.stderr").exists())
        self.assertEqual(self.public_summaries(), [])

    def test_failure_after_deploy_keeps_id_and_hash(self):
        r = self.run_script(mode="fetch-mismatch")
        self.assertNotEqual(r.returncode, 0)
        _, state = self.state()
        self.assertIn(f"contract_id={CONTRACT}", state)
        self.assertIn(f"deploy_tx={DEPLOY_TX}", state)
        self.assertIn("deploy_status=SUCCESS", state)
        self.assertIn("FAILED at fetch", state)
        self.assertEqual(self.public_summaries(), [])

    def test_unexpected_simulation_result_fails(self):
        r = self.run_script(mode="sim-other")
        self.assertNotEqual(r.returncode, 0)
        _, state = self.state()
        self.assertIn("FAILED at simulate", state)
        self.assertEqual(self.public_summaries(), [])

    # --- success paths -------------------------------------------------------------------

    def test_success_records_confirmed_hashes(self):
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        _, state = self.state()
        self.assertIn("result=SUCCESS", state)
        self.assertIn(f"upload_tx={UPLOAD_TX}", state)
        [summary] = self.public_summaries()
        text = summary.read_text()
        for needle in (CONTRACT, DEPLOY_TX, UPLOAD_TX, FUND_TX, "Error(Contract, #1)", WASM_SHA):
            self.assertIn(needle, text)
        self.assertNotIn(str(self.tmp), text)
        self.assertNotIn("Signing transaction", text)  # raw CLI logs stay private
        run, _ = self.state()
        self.assertTrue((run / "deploy.stderr").read_text().startswith("Signing transaction"))
        self.assertEqual(FakeNetwork.hits.count("getTransaction"), 3)
        xdg = {c["xdg"] for c in self.calls() if c["args"][0] in ("keys", "contract")
               and c["args"][1] != "build"}
        self.assertEqual(len(xdg), 1)
        self.assertTrue(next(iter(xdg)).startswith(str(self.records)))

    def test_inherited_stellar_env_is_dropped_and_config_isolated(self):
        user_config = self.tmp / "user-stellar-config"
        r = self.run_script(STELLAR_CONFIG_HOME=str(user_config),
                            STELLAR_RPC_HEADERS="X-Fake-Header: not-a-real-value",
                            STELLAR_ACCOUNT="someone-else", STELLAR_NETWORK="mainnet")
        self.assertEqual(r.returncode, 0, r.stderr)
        run, _ = self.state()
        cli = [c for c in self.calls() if c["args"][0] in ("keys", "contract")
               and c["args"][1] != "build"]
        self.assertTrue(cli)
        for c in cli:
            self.assertEqual(c["config_home"], str(run / "stellar-config"), c["args"])
            self.assertIsNone(c["rpc_headers"], c["args"])
            self.assertIsNone(c["account"], c["args"])
        self.assertFalse(user_config.exists())

    def test_runs_in_the_same_second_never_share_or_overwrite(self):
        stamp = "20261225T000000Z"
        first = self.run_script(STUB_FIXED_STAMP=stamp)
        self.assertEqual(first.returncode, 0, first.stderr)
        [summary1] = self.public_summaries()
        text1 = summary1.read_text()
        second = self.run_script(STUB_FIXED_STAMP=stamp)
        self.assertEqual(second.returncode, 0, second.stderr)
        runs = sorted(self.records.iterdir())
        self.assertEqual(len(runs), 2)
        self.assertTrue(all(r.name.startswith(stamp + ".") for r in runs))
        summaries = self.public_summaries()
        self.assertEqual(len(summaries), 2)
        self.assertEqual(summary1.read_text(), text1)
        for run in runs:
            self.assertIn("result=SUCCESS", (run / "state.env").read_text())
            self.assertEqual(oct(run.stat().st_mode & 0o777), "0o700")

    def _assert_refused_before_any_write(self, r, target):
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("nothing changed", r.stderr)
        self.assertNotIn("friendbot", FakeNetwork.hits)
        self.assertNotIn("getTransaction", FakeNetwork.hits)
        self.assertNotIn("keys", [c["args"][0] for c in self.calls()])
        self.assertEqual(list(target.iterdir()), [])

    def test_symlinked_record_root_refused_without_chmod(self):
        target = self.tmp / "operator-dir"
        target.mkdir(mode=0o755)
        target.chmod(0o755)
        self.records.symlink_to(target)
        r = self.run_script()
        self._assert_refused_before_any_write(r, target)
        self.assertEqual(oct(target.stat().st_mode & 0o777), "0o755")

    def test_existing_non_private_record_root_refused_without_chmod(self):
        self.records.mkdir(mode=0o755)
        self.records.chmod(0o755)
        r = self.run_script()
        self._assert_refused_before_any_write(r, self.records)
        self.assertEqual(oct(self.records.stat().st_mode & 0o777), "0o755")

    def test_new_record_root_created_private(self):
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(oct(self.records.stat().st_mode & 0o777), "0o700")

    def test_reused_upload_is_recorded_as_reuse_without_tx(self):
        r = self.run_script(mode="upload-reuse")
        self.assertEqual(r.returncode, 0, r.stderr)
        _, state = self.state()
        self.assertNotIn("upload_tx=", state)
        self.assertIn("reused", state)
        [summary] = self.public_summaries()
        text = summary.read_text()
        self.assertIn("no upload transaction was sent", text)
        self.assertNotIn(UPLOAD_TX, text)


if __name__ == "__main__":
    unittest.main()
