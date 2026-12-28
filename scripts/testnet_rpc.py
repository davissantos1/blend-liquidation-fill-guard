#!/usr/bin/env python3
"""Strict parsers for scripts/testnet_redeploy.sh. This module makes no network call: the shell
script fetches with curl (https only) and pipes each JSON answer here, so JSON is parsed
structurally instead of grepped. Every command exits non-zero on anything unexpected.

  testnet_rpc.py check-url <url>                    # refuses credentials, query, fragment
  testnet_rpc.py network <expected_passphrase>      # stdin: getNetwork answer
  testnet_rpc.py tx <tx_hash>                       # stdin: getTransaction answer; prints status
  testnet_rpc.py friendbot                          # stdin: friendbot answer; prints tx hash
  testnet_rpc.py host <url>                         # prints scheme://host[:port] for records
  testnet_rpc.py auction <debt> <collateral>        # stdin: get_auction answer; prints the block
"""

from __future__ import annotations

import json
import re
import sys
import urllib.parse
from typing import NoReturn

TX_HASH = re.compile(r"^[0-9a-f]{64}$")
POSITIVE_DECIMAL = re.compile(r"[1-9][0-9]*")


def fail(msg: str) -> NoReturn:
    print(f"testnet_rpc: {msg}", file=sys.stderr)
    sys.exit(1)


def check_url(url: str) -> urllib.parse.SplitResult:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("https", "http") or not parts.hostname:
        fail(f"not an http(s) URL: {url!r}")
    if parts.username or parts.password or "@" in parts.netloc:
        fail("URL carries credentials; use a public endpoint without them")
    if parts.query or parts.fragment:
        fail("URL carries a query or fragment; use a plain endpoint")
    if parts.scheme == "http" and parts.hostname not in ("127.0.0.1", "localhost"):
        fail("plain http is only accepted for a local test server")
    return parts


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict:
    keys = [k for k, _ in pairs]
    dup = sorted({k for k in keys if keys.count(k) > 1})
    if dup:
        raise ValueError(f"duplicate JSON keys {dup}")
    return dict(pairs)


def read_json(what: str) -> object:
    raw = sys.stdin.read()
    try:
        return json.loads(raw, object_pairs_hook=_no_duplicates)
    except (json.JSONDecodeError, ValueError) as exc:
        fail(f"{what}: response is not unambiguous JSON ({exc})")


def rpc_result(what: str) -> dict:
    """Accept only a JSON-RPC 2.0 success envelope answering request id 1 (the id rpc_call
    sends): exactly one of result/error, no duplicate keys anywhere."""
    doc = read_json(what)
    if not isinstance(doc, dict):
        fail(f"{what}: response is not a JSON object")
    if doc.get("jsonrpc") != "2.0":
        fail(f"{what}: not a JSON-RPC 2.0 response")
    rid = doc.get("id")
    if type(rid) is not int or rid != 1:
        fail(f"{what}: response id {rid!r} does not match request id 1")
    if "error" in doc:
        fail(f"{what}: RPC error {doc['error']!r}")
    result = doc.get("result")
    if not isinstance(result, dict):
        fail(f"{what}: response has no result object")
    return result


def cmd_network(expected: str) -> None:
    result = rpc_result("getNetwork")
    if result.get("passphrase") != expected:
        fail(f"network passphrase is {result.get('passphrase')!r}, expected {expected!r}")
    print(expected)


def cmd_tx(tx_hash: str) -> None:
    if not TX_HASH.match(tx_hash):
        fail(f"not a transaction hash: {tx_hash!r}")
    status = rpc_result("getTransaction").get("status")
    if status not in ("SUCCESS", "FAILED", "NOT_FOUND"):
        fail(f"transaction {tx_hash}: unexpected status {status!r}")
    print(status)


def cmd_friendbot() -> None:
    doc = read_json("friendbot")
    tx_hash = doc.get("hash") if isinstance(doc, dict) else None
    if not isinstance(tx_hash, str) or not TX_HASH.match(tx_hash):
        fail("friendbot response has no transaction hash")
    if doc.get("successful") is False:
        fail(f"friendbot transaction {tx_hash} was not successful")
    print(tx_hash)


def is_positive_quantity(value: object) -> bool:
    """i128 amounts arrive as decimal strings; small ones may arrive as JSON integers."""
    if type(value) is int:
        return value > 0
    return isinstance(value, str) and POSITIVE_DECIMAL.fullmatch(value) is not None


def cmd_auction(debt: str, collateral: str) -> None:
    """stdin: the CLI's `get_auction` JSON. Require exactly that bid and lot, print the block."""
    doc = read_json("get_auction")
    if not isinstance(doc, dict):
        fail("get_auction: not a JSON object")
    bid, lot, block = doc.get("bid"), doc.get("lot"), doc.get("block")
    if not isinstance(bid, dict) or set(bid) != {debt}:
        fail(f"get_auction: bid is {bid!r}, expected only the debt asset")
    if not isinstance(lot, dict) or set(lot) != {collateral}:
        fail(f"get_auction: lot is {lot!r}, expected only the collateral asset")
    for side, amounts in (("bid", bid), ("lot", lot)):
        if not all(is_positive_quantity(v) for v in amounts.values()):
            fail(f"get_auction: {side} quantities must be positive integers, got {amounts!r}")
    if type(block) is not int or block <= 0:
        fail(f"get_auction: invalid block {block!r}")
    print(block)


def main(argv: list[str]) -> None:
    if len(argv) == 2 and argv[0] == "check-url":
        check_url(argv[1])
    elif len(argv) == 2 and argv[0] == "host":
        parts = check_url(argv[1])
        print(f"{parts.scheme}://{parts.netloc}")
    elif len(argv) == 2 and argv[0] == "network":
        cmd_network(argv[1])
    elif len(argv) == 2 and argv[0] == "tx":
        cmd_tx(argv[1])
    elif len(argv) == 1 and argv[0] == "friendbot":
        cmd_friendbot()
    elif len(argv) == 3 and argv[0] == "auction":
        cmd_auction(argv[1], argv[2])
    else:
        fail("bad arguments; see the module docstring")


if __name__ == "__main__":
    main(sys.argv[1:])
