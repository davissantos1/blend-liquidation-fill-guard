# Shared by testnet_redeploy.sh and testnet_seed_demo.sh. Source it from the package root with
# HERE, RPC_URL, FRIENDBOT_URL, RECORD_ROOT and TESTNET_PASSPHRASE set. Testnet only.

RPC_PY=(python3 "$HERE/scripts/testnet_rpc.py")
CURL_PROTO="=https"   # curl may only speak https (never file:// or other schemes)
# -q (first argument) ignores any ~/.curlrc; no redirects are followed.
curl_strict() { curl -q -fsS --proto "$CURL_PROTO" --proto-redir "$CURL_PROTO" --max-redirs 0 "$@"; }

die() { echo "ERROR: $*" >&2; exit 1; }

# Network calls go through curl; their JSON answers are parsed by scripts/testnet_rpc.py.
rpc_call() {  # rpc_call <method> [params-json]
  local body="{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"$1\"${2:+,\"params\":$2}}"
  curl_strict -m 20 -X POST "$RPC_URL" \
    -H 'content-type: application/json' --data-binary "$body"
}
confirm_tx() {  # confirm_tx <hash> <record file>: 0 SUCCESS, 2 FAILED, 1 outcome unknown
  local hash="$1" out="$2" status answer
  for _ in $(seq 1 30); do
    answer="$(rpc_call getTransaction "{\"hash\":\"$hash\"}")" || return 1
    printf '%s\n' "$answer" >"$out"
    status="$(printf '%s' "$answer" | "${RPC_PY[@]}" tx "$hash")" || return 1
    case "$status" in
      SUCCESS) return 0 ;;
      FAILED) echo "transaction $hash FAILED" >&2; return 2 ;;
    esac
    sleep 2
  done
  echo "transaction $hash not found after 30 attempts" >&2
  return 1
}

require_testnet() {  # sets rpc_host; refuses anything that is not a Testnet RPC
  local network_answer
  "${RPC_PY[@]}" check-url "$FRIENDBOT_URL" || die "friendbot URL refused"
  rpc_host="$("${RPC_PY[@]}" host "$RPC_URL")" || die "RPC URL refused"
  network_answer="$(rpc_call getNetwork)" || die "RPC $rpc_host unreachable; nothing done"
  printf '%s' "$network_answer" | "${RPC_PY[@]}" network "$TESTNET_PASSPHRASE" >/dev/null \
    || die "RPC is not a Testnet RPC; nothing done"
}

record() { printf '%s=%s\n' "$1" "${2//$'\n'/ }" >>"$STATE"; }
step() { CURRENT_STEP="$1"; printf '%s %s\n' "$(date -u +%H:%M:%SZ)" "$1" >>"$RUN_DIR/steps.log"; }
on_exit() {
  rc=$?
  if [[ $rc -ne 0 ]]; then
    record result "FAILED at $CURRENT_STEP"
    echo "Run FAILED at step '$CURRENT_STEP'. Everything recorded so far is in $RUN_DIR" >&2
    echo "Read $STATE before running again: a transaction may already have been accepted." >&2
  fi
}

open_run_record() {  # sets stamp, RUN_DIR, RUN_ID, STATE and the FAILED-marking exit trap
  local root_mode
  stamp="$(date -u +%Y%m%dT%H%M%SZ)"
  umask 077
  # Validate the record root before touching it: never chmod or follow an existing path.
  if [[ -L "$RECORD_ROOT" ]]; then
    die "record root $RECORD_ROOT is a symlink; refusing (nothing changed)"
  elif [[ -e "$RECORD_ROOT" ]]; then
    [[ -d "$RECORD_ROOT" && -O "$RECORD_ROOT" ]] || die "record root $RECORD_ROOT is not a directory owned by you (nothing changed)"
    root_mode="$(stat -c %a "$RECORD_ROOT" 2>/dev/null || stat -f %Lp "$RECORD_ROOT")"
    [[ "$root_mode" == 700 ]] || die "record root $RECORD_ROOT has mode $root_mode, not 700; fix it or choose another FILLGUARD_RECORD_ROOT (nothing changed)"
  else
    mkdir -m 700 "$RECORD_ROOT" || die "could not create record root $RECORD_ROOT"
  fi
  # One exclusive directory per run: never shared with, or reused from, another run.
  RUN_DIR="$(mktemp -d "$RECORD_ROOT/$stamp.XXXXXX")"
  RUN_ID="$(basename "$RUN_DIR")"
  STATE="$RUN_DIR/state.env"
  CURRENT_STEP="start"
  trap on_exit EXIT
}

# Isolated CLI config: identities live only in this run's directory. Every inherited STELLAR_*
# variable (config home, RPC headers, network, account, fees...) is dropped first, so the CLI
# sees exactly what is set here.
isolate_cli_config() {
  local var
  while IFS= read -r var; do unset "$var"; done < <(compgen -e | grep '^STELLAR_' || true)
  export STELLAR_CONFIG_HOME="$RUN_DIR/stellar-config" XDG_CONFIG_HOME="$RUN_DIR/xdg"
  export STELLAR_RPC_URL="$RPC_URL" STELLAR_NETWORK_PASSPHRASE="$TESTNET_PASSPHRASE"
}

# Run a CLI step, keeping stdout and stderr apart in the record.
run_step() {
  local name="$1"; shift
  step "$name"
  "$@" >"$RUN_DIR/$name.stdout" 2>"$RUN_DIR/$name.stderr"
}
# stellar-cli prints this line for every transaction it signs (signer/mod.rs, v30.0.1).
tx_hashes_in() { { grep -Eo 'Signing transaction: [0-9a-f]{64}' "$1" || true; } | awk '{print $3}'; }
tx_hash_in() { tx_hashes_in "$1" | tail -1; }
# Called before any status check or exit, so a partial failure never leaves a signed
# transaction only in the private stderr. A status of "unknown" stays until resolved.
record_signed() {  # record_signed <step name> <stderr file>
  local hash n=0
  for hash in $(tx_hashes_in "$2"); do
    n=$((n + 1))
    record "${1}_${n}_tx" "$hash"
    record "${1}_${n}_status" unknown
  done
}
