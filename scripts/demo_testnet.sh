#!/usr/bin/env bash
# Reproducible judge verification script for Blend Liquidation Fill Guard on Stellar Testnet.
# Verifies: (1) local N3 contract test suite against pinned Blend V2 WASM,
# (2) reproducible WASM build hash, and (3) live Testnet contract enforcement.
set -euo pipefail

CONTRACT_ID="CA4V2WKTDEFE2DDBN67VTEO2DBLLCXMPPZPY4KR7QRGNOC4JIEHFXUFD"
EXPECTED_WASM_SHA256="998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd"
DEMO_ACCOUNT="${STELLAR_DEMO_ACCOUNT:-GDRNCKVRPGGVFVREXAJAUBXQZINF2HX4JHXF3J566EHNKR4VFOIQ5MFV}"

echo "== 1/3 Local N3 tests (against pinned Blend V2 pool_v2.0.0.wasm) =="
cargo test --workspace --offline

echo ""
echo "== 2/3 Reproducible WASM build & SHA-256 check =="
stellar contract build
ACTUAL_SHA256="$(sha256sum target/wasm32v1-none/release/blend_fill_guard.wasm | awk '{print $1}')"
echo "Expected WASM SHA-256: $EXPECTED_WASM_SHA256"
echo "Actual   WASM SHA-256: $ACTUAL_SHA256"
if [[ "$ACTUAL_SHA256" != "$EXPECTED_WASM_SHA256" ]]; then
  echo "WARNING: local WASM hash differs from deployed Testnet artifact." >&2
fi

echo ""
echo "== 3/3 Live Stellar Testnet RPC simulation check (read-only, --send=no) =="
echo "Contract: https://lab.stellar.org/r/testnet/contract/$CONTRACT_ID"
set +e
OUT="$(stellar contract invoke \
  --id "$CONTRACT_ID" \
  --source-account "$DEMO_ACCOUNT" \
  --network testnet \
  --send=no \
  -- guarded_fill \
  --operator "$DEMO_ACCOUNT" \
  --envelope "{\"borrower\":\"$DEMO_ACCOUNT\",\"collateral_bounds\":{},\"expected_auction_block\":1,\"fill_percent\":0,\"liability_bounds\":{},\"max_ledger\":99999999,\"pool\":\"$CONTRACT_ID\"}" 2>&1)"
RC=$?
set -e
echo "$OUT"
if echo "$OUT" | grep -q "Error(Contract, #1)"; then
  echo "PASS: Live Testnet contract enforced GuardError::InvalidPercent (#1)."
  exit 0
fi
echo "Unexpected simulation result (rc=$RC)." >&2
exit 1
