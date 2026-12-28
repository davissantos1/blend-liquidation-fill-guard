#!/usr/bin/env bash
# Fresh Stellar Testnet deployment of the Fill Guard contract, from the current commit.
#
# Testnet only. It never touches mainnet, creates a new identity for every run in its own
# Stellar CLI config directory, and never prints a secret key. Run it on your own machine (the
# automated environment cannot reach Testnet). On-chain steps use free test XLM.
#
# Order of steps:
#   1. pinned toolchain check (Rust 1.100.1, stellar-cli 30.0.1);
#   2. build with --locked, Cargo offline in --dry-run; refuse unless the WASM is the audited
#      artifact (998dc91b…, 6,664 bytes);
#   3. Testnet check (getNetwork passphrase, parsed as JSON; curl limited to https) and typed
#      confirmation;
#   4. a private run record (a new, exclusive directory per run) is opened BEFORE the first
#      network write; every later step appends to it, with stdout and stderr kept apart, and a
#      failure leaves it marked FAILED. The CLI runs with its own config there: every inherited
#      STELLAR_* variable (config home, RPC headers, account...) is dropped first;
#   5. new identity, funded by friendbot; the funding transaction is confirmed with
#      getTransaction before anything else;
#   6. upload (a reused, already-installed WASM is recorded as reuse, with no transaction);
#      deploy of a new instance, whose transaction must be printed by the CLI and confirmed;
#   7. code fetched back and compared; read-only simulation must return Error(Contract, #1);
#   8. on success only, a public summary in docs/testnet/redeploy-<UTC>.<run id>.md, created
#      without ever overwriting an earlier one; raw CLI logs stay in the private record.
#
# Usage:
#   bash scripts/testnet_redeploy.sh             # full run (asks for "DEPLOY TESTNET")
#   bash scripts/testnet_redeploy.sh --dry-run   # toolchain + offline build + digest only:
#                                                # no RPC/friendbot call, Cargo offline
#                                                # (fails if the dependency cache is missing)
# Optional environment:
#   FILLGUARD_TESTNET_RPC      RPC URL (default https://soroban-testnet.stellar.org; no
#                              credentials, query or fragment accepted)
#   FILLGUARD_FRIENDBOT_URL    friendbot URL (default https://friendbot.stellar.org)
#   FILLGUARD_RECORD_ROOT      private record root (default ~/.fillguard-testnet)
#
# Self-test only (tests/test_testnet_redeploy.py): FILLGUARD_SELFTEST=1 lets the expected
# digest and size be replaced, and is refused unless both URLs point at 127.0.0.1.
set -euo pipefail

TESTNET_PASSPHRASE="Test SDF Network ; September 2015"
PINNED_RUST="1.100.1"
PINNED_CLI="30.0.1"
EXPECTED_WASM_SHA256="998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd"
EXPECTED_WASM_SIZE=6664
RPC_URL="${FILLGUARD_TESTNET_RPC:-https://soroban-testnet.stellar.org}"
FRIENDBOT_URL="${FILLGUARD_FRIENDBOT_URL:-https://friendbot.stellar.org}"
RECORD_ROOT="${FILLGUARD_RECORD_ROOT:-$HOME/.fillguard-testnet}"
WASM="target/wasm32v1-none/release/blend_fill_guard.wasm"

DRY_RUN=0
case "${1:-}" in
  "") ;;
  --dry-run) DRY_RUN=1 ;;
  *) echo "usage: $0 [--dry-run]" >&2; exit 2 ;;
esac

cd "$(dirname "$0")/.."
HERE="$(pwd)"
# shellcheck source=testnet_lib.sh
source "$HERE/scripts/testnet_lib.sh"
if [[ "${FILLGUARD_SELFTEST:-0}" == 1 ]]; then
  [[ "$RPC_URL" == http://127.0.0.1:* && "$FRIENDBOT_URL" == http://127.0.0.1:* ]] \
    || die "FILLGUARD_SELFTEST needs local test URLs"
  EXPECTED_WASM_SHA256="${FILLGUARD_SELFTEST_WASM_SHA256:?}"
  EXPECTED_WASM_SIZE="${FILLGUARD_SELFTEST_WASM_SIZE:?}"
  CURL_PROTO="=http"  # local test server only
fi

echo "== 1/8 Toolchain =="
command -v stellar >/dev/null || die "stellar-cli not found"
cli_version="$(stellar --version | head -1 | awk '{print $2}')"
[[ "$cli_version" == "$PINNED_CLI" ]] || die "stellar-cli $cli_version found; $PINNED_CLI is required for the audited build"
rustup toolchain list | grep -q "^${PINNED_RUST}-" \
  || die "Rust $PINNED_RUST missing: rustup toolchain install $PINNED_RUST --profile minimal -t wasm32v1-none"
echo "stellar-cli $cli_version, Rust $PINNED_RUST"

echo "== 2/8 Build and digest =="
if [[ "$DRY_RUN" == 1 ]]; then
  CARGO_NET_OFFLINE=true RUSTUP_TOOLCHAIN="$PINNED_RUST" stellar contract build --locked >/dev/null \
    || die "offline build failed (dependency cache missing?); fill it once with: cargo fetch --locked"
else
  RUSTUP_TOOLCHAIN="$PINNED_RUST" stellar contract build --locked >/dev/null
fi
actual_sha="$(sha256sum "$WASM" | awk '{print $1}')"
actual_size="$(wc -c <"$WASM" | tr -d ' ')"
echo "WASM $actual_size bytes, SHA-256 $actual_sha"
[[ "$actual_sha" == "$EXPECTED_WASM_SHA256" && "$actual_size" == "$EXPECTED_WASM_SIZE" ]] \
  || die "WASM differs from the audited artifact ($EXPECTED_WASM_SHA256, $EXPECTED_WASM_SIZE B); nothing deployed"

if [[ "$DRY_RUN" == 1 ]]; then
  echo "Dry run: build matches the audited artifact. No RPC or friendbot call was made."
  exit 0
fi

echo "== 3/8 Testnet check and confirmation =="
require_testnet
echo "Type DEPLOY TESTNET to create a new identity and deploy on Stellar Testnet ($rpc_host):"
read -r answer || answer=""
[[ "$answer" == "DEPLOY TESTNET" ]] || die "not confirmed; nothing created"

echo "== 4/8 Private run record =="
open_run_record
record commit "$(git rev-parse HEAD)"
record network "$TESTNET_PASSPHRASE"
record rpc "$rpc_host"
record wasm_sha256 "$actual_sha"
record wasm_size "$actual_size"
echo "Recording to $RUN_DIR"

isolate_cli_config
key="fillguard-testnet"

echo "== 5/8 Identity and funding =="
run_step keys-generate stellar keys generate "$key" || die "could not create the Testnet identity"
source_addr="$(stellar keys address "$key")"
[[ "$source_addr" =~ ^G[A-Z2-7]{55}$ ]] || die "CLI returned an invalid account address; nothing funded"
record source_account "$source_addr"
step friendbot
fund_answer="$(curl_strict -m 30 -G --data-urlencode "addr=$source_addr" "${FRIENDBOT_URL%/}/")" \
  || die "friendbot funding failed"
fund_tx="$(printf '%s' "$fund_answer" | "${RPC_PY[@]}" friendbot)" || die "friendbot funding failed"
record fund_tx "$fund_tx"
step fund-confirm
confirm_tx "$fund_tx" "$RUN_DIR/fund-confirm.json" || die "funding transaction not confirmed"
record fund_status SUCCESS
echo "Funded $source_addr (tx $fund_tx)"

echo "== 6/8 Upload and deploy =="
# Keep what a failed command already signed before giving up.
failed_after_signing() {  # failed_after_signing <step name>
  record_signed "$1" "$RUN_DIR/$1.stderr"
  die "$1 failed"
}
run_step upload stellar contract upload --wasm "$WASM" --source-account "$key" || failed_after_signing upload
wasm_hash="$(tail -1 "$RUN_DIR/upload.stdout")"
[[ "$wasm_hash" == "$EXPECTED_WASM_SHA256" ]] || die "upload returned code hash '$wasm_hash', not the WASM digest"
upload_tx="$(tx_hash_in "$RUN_DIR/upload.stderr")"
if [[ -n "$upload_tx" ]]; then
  record upload_tx "$upload_tx"
  step upload-confirm
  confirm_tx "$upload_tx" "$RUN_DIR/upload-confirm.json" || die "upload transaction not confirmed"
  record upload "new transaction, confirmed SUCCESS"
elif grep -q "Skipping install because wasm already installed" "$RUN_DIR/upload.stderr"; then
  record upload "reused: code already installed on Testnet, no transaction sent"
else
  die "upload printed neither a transaction hash nor a reuse notice; outcome unknown"
fi

run_step deploy stellar contract deploy --wasm-hash "$wasm_hash" --source-account "$key" || failed_after_signing deploy
contract_id="$(tail -1 "$RUN_DIR/deploy.stdout")"
deploy_tx="$(tx_hash_in "$RUN_DIR/deploy.stderr")"
if [[ "$contract_id" =~ ^C[A-Z2-7]{55}$ ]]; then record contract_id "$contract_id"; fi
if [[ -n "$deploy_tx" ]]; then record deploy_tx "$deploy_tx"; fi
[[ "$contract_id" =~ ^C[A-Z2-7]{55}$ ]] || die "deploy did not return a contract ID"
[[ -n "$deploy_tx" ]] || die "deploy printed no transaction hash; contract $contract_id is unconfirmed"
step deploy-confirm
confirm_tx "$deploy_tx" "$RUN_DIR/deploy-confirm.json" || die "deploy transaction not confirmed"
record deploy_status SUCCESS
echo "Contract $contract_id (tx $deploy_tx)"

echo "== 7/8 Fetch back and read-only check =="
run_step fetch stellar contract fetch --contract-id "$contract_id" --out-file "$RUN_DIR/fetched.wasm" \
  || die "could not fetch the deployed code"
fetched_sha="$(sha256sum "$RUN_DIR/fetched.wasm" | awk '{print $1}')"
record fetched_sha256 "$fetched_sha"
[[ "$fetched_sha" == "$EXPECTED_WASM_SHA256" ]] || die "on-chain code $fetched_sha differs from the build"

envelope="{\"borrower\":\"$source_addr\",\"collateral_bounds\":{},\"expected_auction_block\":1,\"fill_percent\":0,\"liability_bounds\":{},\"max_ledger\":99999999,\"pool\":\"$contract_id\"}"
run_step simulate stellar contract invoke --contract-id "$contract_id" --source-account "$key" --send=no \
  -- guarded_fill --operator "$source_addr" --envelope "$envelope" || true
cat "$RUN_DIR/simulate.stdout" "$RUN_DIR/simulate.stderr" | grep -q "Error(Contract, #1)" \
  || die "read-only check did not return Error(Contract, #1)"
record simulation "Error(Contract, #1), nothing sent"
echo "PASS: guard rejected fill_percent 0 with InvalidPercent (#1); nothing was sent"

echo "== 8/8 Public summary =="
step summary
mkdir -p "$HERE/docs/testnet"
public="$HERE/docs/testnet/redeploy-$RUN_ID.md"
tmp_public="$(mktemp "$HERE/docs/testnet/.redeploy-$RUN_ID.XXXXXX")"
{
  echo "# Fill Guard Testnet redeploy, $stamp"
  echo
  echo "Recorded by \`scripts/testnet_redeploy.sh\` at commit \`$(git rev-parse HEAD)\`. Testnet only."
  echo
  echo "- Network passphrase: \`$TESTNET_PASSPHRASE\`; RPC \`$rpc_host\`"
  echo "- Source account (new Testnet identity, public key): \`$source_addr\`"
  echo "- Funding transaction (friendbot), confirmed SUCCESS: \`$fund_tx\`"
  echo "- WASM: $actual_size bytes, SHA-256 \`$actual_sha\` (stellar-cli $cli_version, Rust $PINNED_RUST)"
  if [[ -n "$upload_tx" ]]; then
    echo "- Upload transaction, confirmed SUCCESS: \`$upload_tx\`"
  else
    echo "- Upload: code already installed on Testnet; no upload transaction was sent in this run"
  fi
  echo "- Guard contract (new instance): \`$contract_id\`"
  echo "- Deploy transaction, confirmed SUCCESS: \`$deploy_tx\`"
  echo "- On-chain code fetched back: SHA-256 \`$fetched_sha\`"
  echo "- Read-only check: \`guarded_fill\` with \`fill_percent 0\` returned \`Error(Contract, #1)\`; nothing sent"
  echo
  echo "This shows a fresh deployment of the audited code and one rejection path. It does not show"
  echo "the integrated flow with a pool, an auction and a competing keeper."
  echo
  echo "Raw CLI output stays in the operator's private run record ($RUN_ID); it is not copied"
  echo "here because it can carry local paths and machine details."
} >"$tmp_public"
# Never overwrite an earlier summary: link the finished file into place, fail if taken.
chmod 644 "$tmp_public"
ln "$tmp_public" "$public" || die "summary $public already exists; earlier evidence left untouched"
rm -f "$tmp_public"
record result SUCCESS
record public_summary "$public"
echo "Wrote $public (private record: $RUN_DIR)"
echo "Explorer: https://stellar.expert/explorer/testnet/contract/$contract_id"
