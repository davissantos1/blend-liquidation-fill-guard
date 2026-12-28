#!/usr/bin/env bash
# Reproduce the `setup_fixture` scenario of contracts/fill-guard/src/lib.rs on Stellar Testnet:
# our own pool running the pinned official Blend V2 pool WASM, two test assets, a test oracle
# and backstop, positions, and a user-liquidation auction. NOT a production Blend pool.
#
# Testnet only, free friendbot XLM, new identities per run in an isolated CLI config, no secret
# key ever printed. Same discipline as testnet_redeploy.sh (scripts/testnet_lib.sh): private
# run record opened before the first write, every transaction confirmed with getTransaction,
# typed confirmation "SEED TESTNET".
#
# The auction starts decaying as soon as it exists (400 blocks, about half an hour). Have the
# two bots built and ready before running this.
#
# Usage:
#   bash scripts/testnet_seed_demo.sh             # full run
#   bash scripts/testnet_seed_demo.sh --dry-run   # toolchain + offline build + digests only
# Optional environment: FILLGUARD_TESTNET_RPC, FILLGUARD_FRIENDBOT_URL, FILLGUARD_RECORD_ROOT
# (see testnet_redeploy.sh). FILLGUARD_SELFTEST=1 is for tests/test_testnet_seed_demo.py only.
set -euo pipefail

TESTNET_PASSPHRASE="Test SDF Network ; September 2015"
PINNED_RUST="1.100.1"
PINNED_CLI="30.0.1"
EXPECTED_WASM_SHA256="998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd"
EXPECTED_POOL_SHA256="a41fc53d6753b6c04eb15b021c55052366a4c8e0e21bc72700f461264ec1350e"
RPC_URL="${FILLGUARD_TESTNET_RPC:-https://soroban-testnet.stellar.org}"
FRIENDBOT_URL="${FILLGUARD_FRIENDBOT_URL:-https://friendbot.stellar.org}"
RECORD_ROOT="${FILLGUARD_RECORD_ROOT:-$HOME/.fillguard-testnet}"
BUILD=target/wasm32v1-none/release
DOUBLES=contracts/testnet-doubles
DOUBLES_BUILD="$DOUBLES/target/wasm32v1-none/release"
POOL_WASM=contracts/fill-guard/wasm/pool_v2.0.0.wasm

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
  EXPECTED_POOL_SHA256="${FILLGUARD_SELFTEST_POOL_SHA256:?}"
  CURL_PROTO="=http"  # local test server only
fi

echo "== 1/7 Toolchain, build and digests =="
command -v stellar >/dev/null || die "stellar-cli not found"
cli_version="$(stellar --version | head -1 | awk '{print $2}')"
[[ "$cli_version" == "$PINNED_CLI" ]] || die "stellar-cli $cli_version found; $PINNED_CLI is required"
rustup toolchain list | grep -q "^${PINNED_RUST}-" || die "Rust $PINNED_RUST missing"
if [[ "$DRY_RUN" == 1 ]]; then export CARGO_NET_OFFLINE=true; fi
RUSTUP_TOOLCHAIN="$PINNED_RUST" stellar contract build --locked >/dev/null || die "guard build failed"
RUSTUP_TOOLCHAIN="$PINNED_RUST" stellar contract build --locked --manifest-path "$DOUBLES/Cargo.toml" >/dev/null \
  || die "test contracts build failed"
sha_of() { sha256sum "$1" | awk '{print $1}'; }
[[ "$(sha_of "$BUILD/blend_fill_guard.wasm")" == "$EXPECTED_WASM_SHA256" ]] \
  || die "guard WASM differs from the audited artifact; nothing done"
[[ "$(sha_of "$POOL_WASM")" == "$EXPECTED_POOL_SHA256" ]] \
  || die "pool WASM is not the pinned official file; nothing done"
for name in oracle backstop filler; do
  [[ -s "$DOUBLES_BUILD/test_$name.wasm" ]] || die "test contract $name not built"
done
if [[ "$DRY_RUN" == 1 ]]; then
  echo "Dry run: builds and digests are fine. No RPC or friendbot call was made."
  exit 0
fi

echo "== 2/7 Testnet check and confirmation =="
require_testnet
echo "Type SEED TESTNET to create new identities and a demo pool on Stellar Testnet ($rpc_host):"
read -r answer || answer=""
[[ "$answer" == "SEED TESTNET" ]] || die "not confirmed; nothing created"

echo "== 3/7 Record and accounts =="
open_run_record
record commit "$(git rev-parse HEAD)"
record network "$TESTNET_PASSPHRASE"
record rpc "$rpc_host"
record pool_wasm_sha256 "$EXPECTED_POOL_SHA256"
record oracle_wasm_sha256 "$(sha_of "$DOUBLES_BUILD/test_oracle.wasm")"
record backstop_wasm_sha256 "$(sha_of "$DOUBLES_BUILD/test_backstop.wasm")"
record filler_wasm_sha256 "$(sha_of "$DOUBLES_BUILD/test_filler.wasm")"
isolate_cli_config
echo "Recording to $RUN_DIR"

declare -A ADDR
for name in admin lender borrower op_a op_b worker_a worker_b; do
  run_step "keys-$name" stellar keys generate "$name" || die "could not create identity $name"
  ADDR[$name]="$(stellar keys address "$name")"
  [[ "${ADDR[$name]}" =~ ^G[A-Z2-7]{55}$ ]] || die "CLI returned an invalid address for $name"
  record "${name}_account" "${ADDR[$name]}"
  step "friendbot-$name"
  fund_answer="$(curl_strict -m 30 -G --data-urlencode "addr=${ADDR[$name]}" "${FRIENDBOT_URL%/}/")" \
    || die "friendbot funding failed for $name"
  fund_tx="$(printf '%s' "$fund_answer" | "${RPC_PY[@]}" friendbot)" || die "friendbot funding failed"
  record "${name}_fund_tx" "$fund_tx"
  confirm_tx "$fund_tx" "$RUN_DIR/fund-$name.json" || die "funding of $name not confirmed"
done

# Run a write and confirm every transaction it signed. A write that reports none is a failure.
# Hashes and any returned contract ID are recorded first; then every hash is checked, even
# after one fails, so the record separates confirmed, FAILED and unknown.
tx() {  # tx <step name> <command...>
  local name="$1" hash hashes id rc=0 n=0 bad=0 result; shift
  run_step "$name" "$@" || rc=$?
  record_signed "$name" "$RUN_DIR/$name.stderr"
  hashes="$(tx_hashes_in "$RUN_DIR/$name.stderr")"
  id="$(tail -1 "$RUN_DIR/$name.stdout")"
  if [[ "$id" =~ ^C[A-Z2-7]{55}$ ]]; then record "${name}_contract_id" "$id"; fi
  for hash in $hashes; do
    n=$((n + 1)); result=0
    confirm_tx "$hash" "$RUN_DIR/$name-$n.json" || result=$?
    case "$result" in
      0) record "${name}_${n}_status" confirmed ;;
      2) record "${name}_${n}_status" FAILED; bad=1 ;;
      *) bad=1 ;;
    esac
  done
  [[ "$rc" == 0 ]] || die "$name failed (exit $rc) after signing $n transaction(s): see $STATE and $RUN_DIR/$name.stderr"
  [[ "$n" -gt 0 ]] || die "$name printed no transaction hash; outcome unknown"
  [[ "$bad" == 0 ]] || die "$name has transactions that are not confirmed: see $STATE"
}
contract_from() {  # contract_from <step name>: last stdout line must be a contract ID
  local id
  id="$(tail -1 "$RUN_DIR/$1.stdout")"
  [[ "$id" =~ ^C[A-Z2-7]{55}$ ]] || die "$1 did not return a contract ID"
  printf '%s' "$id"
}
invoke() {  # invoke <step name> <source> <contract> <function and args...>
  local name="$1" source="$2" id="$3"; shift 3
  tx "$name" stellar contract invoke --id "$id" --source-account "$source" -- "$@"
}

echo "== 4/7 Test assets =="
declare -A TOKEN
for code in FGCOL FGDEBT; do
  tx "asset-$code" stellar contract asset deploy --asset "$code:${ADDR[admin]}" --source-account admin
  TOKEN[$code]="$(contract_from "asset-$code")"
  record "${code}_contract" "${TOKEN[$code]}"
  for name in lender borrower op_a op_b; do
    tx "trust-$code-$name" stellar tx new change-trust --source-account "$name" --line "$code:${ADDR[admin]}"
    invoke "mint-$code-$name" admin "${TOKEN[$code]}" mint --to "${ADDR[$name]}" --amount 1000000000000
  done
done
col="${TOKEN[FGCOL]}"
debt="${TOKEN[FGDEBT]}"

echo "== 5/7 Oracle, backstop and pool =="
tx deploy-oracle stellar contract deploy --wasm "$DOUBLES_BUILD/test_oracle.wasm" --source-account admin
oracle="$(contract_from deploy-oracle)"; record oracle_contract "$oracle"
tx deploy-backstop stellar contract deploy --wasm "$DOUBLES_BUILD/test_backstop.wasm" --source-account admin \
  -- --blnd "$col" --usdc "$debt"
backstop="$(contract_from deploy-backstop)"; record backstop_contract "$backstop"
# The bot refuses to start unless a filler contract reports its own key as owner.
declare -A FILLER
for name in op_a op_b; do
  tx "deploy-filler-$name" stellar contract deploy --wasm "$DOUBLES_BUILD/test_filler.wasm" \
    --source-account admin -- --owner "${ADDR[$name]}"
  FILLER[$name]="$(contract_from "deploy-filler-$name")"
  record "filler_${name}_contract" "${FILLER[$name]}"
done
invoke set_price-col admin "$oracle" set_price --asset "$col" --price 10000000
invoke set_price-debt admin "$oracle" set_price --asset "$debt" --price 10000000
tx deploy-pool stellar contract deploy --wasm "$POOL_WASM" --source-account admin -- \
  --admin "${ADDR[admin]}" --name BlendPoolV2 --oracle "$oracle" --bstop_rate 0 \
  --max_positions 4 --min_collateral 10000000 --backstop_id "$backstop" --blnd_id "${ADDR[admin]}"
pool="$(contract_from deploy-pool)"; record pool_contract "$pool"
reserve_config() {  # reserve_config <index>: default_reserve_config from the fixture
  printf '{"c_factor":7500000,"decimals":7,"enabled":true,"index":%s,"l_factor":7500000,"max_util":9500000,"r_base":100000,"r_one":500000,"r_three":15000000,"r_two":5000000,"reactivity":20,"supply_cap":"10000000000000000","util":7500000}' "$1"
}
index=0
for asset in "$col" "$debt"; do
  invoke "queue_set_reserve-$index" admin "$pool" queue_set_reserve --asset "$asset" \
    --metadata "$(reserve_config "$index")"
  invoke "set_reserve-$index" admin "$pool" set_reserve --asset "$asset"
  index=$((index + 1))
done
invoke set_status admin "$pool" set_status --pool_status 0

echo "== 6/7 Positions and auction =="
request() { printf '{"address":"%s","amount":"%s","request_type":%s}' "$1" "$2" "$3"; }
submit() {  # submit <account> <requests-json>
  invoke "submit-$1" "$1" "$pool" submit --from "${ADDR[$1]}" --spender "${ADDR[$1]}" \
    --to "${ADDR[$1]}" --requests "$2"
}
submit lender "[$(request "$debt" 500000000000 0)]"
submit op_a "[$(request "$col" 100000000000 2)]"
submit op_b "[$(request "$col" 100000000000 2)]"
submit borrower "[$(request "$col" 10000000000 2),$(request "$debt" 5000000000 4)]"
invoke set_price-drop admin "$oracle" set_price --asset "$col" --price 6000000
invoke new_auction admin "$pool" new_auction --auction_type 0 --user "${ADDR[borrower]}" \
  --bid "[\"$debt\"]" --lot "[\"$col\"]" --percent 100

run_step get_auction stellar contract invoke --id "$pool" --source-account admin --send=no -- \
  get_auction --auction_type 0 --user "${ADDR[borrower]}" || die "could not read the auction"
auction_block="$(tail -1 "$RUN_DIR/get_auction.stdout" | "${RPC_PY[@]}" auction "$debt" "$col")" \
  || die "the auction on chain is not the expected one"
record auction_block "$auction_block"
echo "Auction open for ${ADDR[borrower]} at block $auction_block"

echo "== 7/7 Public summary =="
step summary
mkdir -p "$HERE/docs/testnet"
public="$HERE/docs/testnet/seed-$RUN_ID.md"
[[ ! -e "$public" ]] || die "summary $public already exists; earlier evidence left untouched"
{
  echo "# Fill Guard demo pool on Stellar Testnet, $stamp"
  echo
  echo "Recorded by \`scripts/testnet_seed_demo.sh\` at commit \`$(git rev-parse HEAD)\`. Testnet only."
  echo
  echo "This pool runs the official Blend V2 pool WASM (\`$EXPECTED_POOL_SHA256\`), but it is our"
  echo "own instance with a test oracle and a test backstop. It is not a production Blend pool."
  echo "The test oracle's \`set_price\` is open to anyone. So that the official auctioneer bot can"
  echo "start, the test backstop also stands in as a test LP token with made-up balances, and each"
  echo "bot gets a filler contract that only answers \`get_owner\`."
  echo
  echo "- Network passphrase: \`$TESTNET_PASSPHRASE\`; RPC \`$rpc_host\`"
  echo "- Pool: \`$pool\`"
  echo "- Oracle: \`$oracle\`; backstop (and test LP token): \`$backstop\`"
  echo "- Filler contracts: op_a \`${FILLER[op_a]}\`, op_b \`${FILLER[op_b]}\`"
  echo "- Collateral asset (FGCOL): \`$col\`; debt asset (FGDEBT): \`$debt\`"
  echo "- User-liquidation auction: borrower \`${ADDR[borrower]}\`, block \`$auction_block\`, 100%"
  echo
  echo "## Accounts (public keys)"
  echo
  for name in admin lender borrower op_a op_b worker_a worker_b; do echo "- $name: \`${ADDR[$name]}\`"; done
  echo
  echo "## Transactions, each confirmed SUCCESS"
  echo
  grep -E '_tx=' "$STATE" | while IFS='=' read -r key value; do echo "- $key: \`$value\`"; done
} >"$public"
chmod 644 "$public"
record result SUCCESS
record public_summary "$public"
echo "Wrote $public (private record and Testnet keys: $RUN_DIR)"
