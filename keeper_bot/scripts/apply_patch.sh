#!/usr/bin/env bash
# Build Blend's official auctioneer bot with the fill-guard integration and run its tests.
#   scripts/apply_patch.sh [workdir]     (default: .tmp/auctioneer-bot next to this package)
# Clones blend-capital/auctioneer-bot at a pinned commit, checks the commit, copies our
# src/fill_guard.ts into it, applies patches/auctioneer-bot-717bd62.patch, installs from the
# bot's own lockfile and runs the bot's full test suite plus the new tests.
# Nothing is signed, sent or deployed.
set -euo pipefail

BOT_REPO="https://github.com/blend-capital/auctioneer-bot.git"
BOT_SHA="717bd62929493bb5d77800096f7da9d8fde4995e" # v3.1.5
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="${1:-$HERE/.tmp/auctioneer-bot}"

if [ -e "$WORK" ]; then
  echo "refusing to reuse existing $WORK; remove it or pass another path" >&2
  exit 2
fi
mkdir -p "$(dirname "$WORK")"
git clone --quiet "$BOT_REPO" "$WORK"
git -C "$WORK" checkout --quiet "$BOT_SHA"
actual="$(git -C "$WORK" rev-parse HEAD)"
if [ "$actual" != "$BOT_SHA" ]; then
  echo "pinned commit mismatch: $actual" >&2
  exit 1
fi

cp "$HERE/src/fill_guard.ts" "$WORK/src/utils/fill_guard.ts"
git -C "$WORK" apply --whitespace=error-all "$HERE/patches/auctioneer-bot-717bd62.patch"

cp "$HERE/.npmrc" "$WORK/.npmrc"
cd "$WORK"
# The same npm policy as the keeper package (.npmrc: engine-strict, min-release-age=7). npm only
# honours min-release-age from 11.10; older npm silently ignores it, so refuse unless the caller
# explicitly accepts that (ALLOW_OLD_NPM=1, the policy is then NOT applied). CI pins npm 11.21.3.
npm_ver="$(npm --version)"
if ! node -e 'const [a,b]=process.argv[1].split(".").map(Number); process.exit(a>11||(a===11&&b>=10)?0:1)' "$npm_ver"; then
  if [ "${ALLOW_OLD_NPM:-0}" = "1" ]; then
    echo "WARNING: npm $npm_ver ignores min-release-age; continuing without that policy (ALLOW_OLD_NPM=1)" >&2
  else
    echo "npm >= 11.10 required for min-release-age (got $npm_ver); set ALLOW_OLD_NPM=1 to run without it" >&2
    exit 1
  fi
fi
# Node >= 22.12 is required by the bot (engines) and by @stellar/stellar-sdk 17.4.0.
node -e 'const [a,b]=process.versions.node.split(".").map(Number); if(!(a>22||(a===22&&b>=12))){console.error("Node >= 22.12 required, got "+process.versions.node);process.exit(1)}'
# Install scripts stay off. The one exception is the bot's pinned native module better-sqlite3,
# which its database tests need: `npm rebuild better-sqlite3` runs that package's build script
# only. Run this in a throwaway environment with no credentials (CI has none); it is a known,
# recorded supply-chain risk of the upstream bot, not of the guard.
npm ci --no-audit --no-fund --ignore-scripts --engine-strict
# Production audit of the lockfile actually installed in the bot (the patch overrides axios to
# 1.21.0 for GHSA-6746-99mh-37fc). Fails on high or critical.
npm audit --omit=dev --audit-level=high
npm rebuild better-sqlite3
npx tsc --noEmit -p .
npx jest --ci
echo "auctioneer-bot $BOT_SHA + fill guard: build and tests OK"
