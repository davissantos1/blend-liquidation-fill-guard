/**
 * Client side of BlendLiquidationFillGuard for a Blend V2 keeper.
 *
 * Builds the `FillEnvelope` the contract expects and the `guarded_fill` invoke operation,
 * so a keeper (for example Blend's official auctioneer bot) can send a user-liquidation
 * fill through the guard instead of calling `pool.submit` directly.
 *
 * Bounds are Blend position shares (7 decimals), exactly like `fillguard_cli/fillguard.py`.
 * The tolerance rule mirrors `apply_bps_tolerance` there (one-sided, upside friendly):
 *   collateral: min = max(1, expected - margin), max = open ceiling
 *   liability:  min = 0,                         max = expected + margin
 * This file has no relative imports so it can be copied unchanged into a keeper's source tree.
 */
import { Contract, StrKey, nativeToScVal, xdr } from '@stellar/stellar-sdk';

export const BPS_DENOM = 10_000n;
export const OPEN_UPPER_BOUND = 10n ** 18n;
export const I128_MAX = 2n ** 127n - 1n;
export const I128_MIN = -(2n ** 127n);
export const U32_MAX = 0xffffffff;

export interface DeltaBound {
  min: bigint;
  max: bigint;
}

export interface FillEnvelope {
  pool: string;
  borrower: string;
  expectedAuctionBlock: number;
  maxLedger: number;
  fillPercent: number;
  collateralBounds: Map<number, DeltaBound>;
  liabilityBounds: Map<number, DeltaBound>;
}

/** Position maps as returned by Blend (`Positions` in @blend-capital/blend-sdk). */
export interface PositionMaps {
  collateral: Map<number, bigint>;
  liabilities: Map<number, bigint>;
  supply: Map<number, bigint>;
}

export interface PositionDeltas {
  collateral: Map<number, bigint>;
  liabilities: Map<number, bigint>;
  supply: Map<number, bigint>;
}

function diff(before: Map<number, bigint>, after: Map<number, bigint>): Map<number, bigint> {
  const out = new Map<number, bigint>();
  const keys = new Set<number>([...before.keys(), ...after.keys()]);
  for (const k of keys) {
    const d = (after.get(k) ?? 0n) - (before.get(k) ?? 0n);
    if (d !== 0n) out.set(k, d);
  }
  return out;
}

/** Per-reserve share change of the filler's positions (after - before); zero entries dropped. */
export function computeDeltas(before: PositionMaps, after: PositionMaps): PositionDeltas {
  return {
    collateral: diff(before.collateral, after.collateral),
    liabilities: diff(before.liabilities, after.liabilities),
    supply: diff(before.supply, after.supply),
  };
}

/** Same rule as fillguard.py `apply_bps_tolerance`, default (non-symmetric) mode. */
export function applyBpsTolerance(
  expected: bigint,
  toleranceBps: number,
  kind: 'collateral' | 'liability'
): DeltaBound {
  if (expected < 0n) throw new RangeError('expected share delta must be >= 0');
  if (expected > I128_MAX) throw new RangeError(`expected share delta exceeds signed i128 max: ${expected}`);
  if (!Number.isInteger(toleranceBps) || toleranceBps < 0 || toleranceBps > Number(BPS_DENOM)) {
    throw new RangeError(`toleranceBps must be in 0..=${BPS_DENOM}, got ${toleranceBps}`);
  }
  const margin = (expected * BigInt(toleranceBps)) / BPS_DENOM;
  if (kind === 'collateral') {
    const min = expected > 0n ? (expected - margin > 1n ? expected - margin : 1n) : 0n;
    const max = expected * 200n > OPEN_UPPER_BOUND ? I128_MAX : OPEN_UPPER_BOUND;
    return { min, max };
  }
  const high = expected + margin;
  return { min: 0n, max: high > I128_MAX ? I128_MAX : high };
}

export interface EnvelopeInput {
  pool: string;
  borrower: string;
  expectedAuctionBlock: number;
  maxLedger: number;
  fillPercent: number;
  deltas: PositionDeltas;
  toleranceBps: number;
}

/**
 * Envelope from the filler's simulated deltas. Fails closed when the simulated fill would
 * not be accepted by the contract: supply changes, a negative collateral or liability delta,
 * no positive collateral, or an invalid percent/ledger window.
 */
export function buildEnvelope(input: EnvelopeInput): FillEnvelope {
  const { deltas } = input;
  for (const [k, d] of deltas.supply) {
    assertReserve(k, 'supply');
    if (d !== 0n) throw new Error('simulated fill changes supply; the guard would reject it');
  }
  const collateralBounds = new Map<number, DeltaBound>();
  for (const [k, d] of deltas.collateral) {
    assertReserve(k, 'collateral');
    if (d < 0n) throw new Error(`simulated fill reduces collateral of reserve ${k}`);
    // A zero delta is the contract's default for a reserve that is not listed ([0, 0]).
    // Widening it would turn "must not change" into [0, open ceiling], so it is dropped.
    if (d === 0n) continue;
    collateralBounds.set(k, applyBpsTolerance(d, input.toleranceBps, 'collateral'));
  }
  const liabilityBounds = new Map<number, DeltaBound>();
  for (const [k, d] of deltas.liabilities) {
    assertReserve(k, 'liability');
    if (d < 0n) throw new Error(`simulated fill reduces liabilities of reserve ${k}`);
    if (d === 0n) continue; // same rule: absent == [0, 0]
    liabilityBounds.set(k, applyBpsTolerance(d, input.toleranceBps, 'liability'));
  }
  const envelope: FillEnvelope = {
    pool: input.pool,
    borrower: input.borrower,
    expectedAuctionBlock: input.expectedAuctionBlock,
    maxLedger: input.maxLedger,
    fillPercent: input.fillPercent,
    collateralBounds,
    liabilityBounds,
  };
  validateEnvelope(envelope);
  return envelope;
}

function assertReserve(k: number, label: string): void {
  if (!Number.isInteger(k) || k < 0 || k > U32_MAX) {
    throw new RangeError(`${label} reserve index must be a canonical u32, got ${k}`);
  }
}

function assertU32(v: number, label: string): void {
  if (!Number.isInteger(v) || v < 0 || v > U32_MAX) throw new RangeError(`${label} must be a u32, got ${v}`);
}

function assertAccountOrContract(addr: string, label: string): void {
  if (typeof addr !== 'string' || !(StrKey.isValidEd25519PublicKey(addr) || StrKey.isValidContract(addr))) {
    throw new TypeError(`${label} must be a valid G... account or C... contract address`);
  }
}

function validateBounds(bounds: Map<number, DeltaBound>, label: string, requirePositiveMin: boolean): void {
  if (!(bounds instanceof Map)) throw new TypeError(`${label} must be a Map<u32, DeltaBound>`);
  let positive = false;
  for (const [k, b] of bounds) {
    assertReserve(k, label);
    if (b === null || typeof b !== 'object' || typeof b.min !== 'bigint' || typeof b.max !== 'bigint') {
      throw new TypeError(`${label}[${k}] must have bigint min and max`);
    }
    for (const v of [b.min, b.max]) {
      if (v < I128_MIN || v > I128_MAX) throw new RangeError(`${label}[${k}] is outside the signed i128 range`);
    }
    if (b.min > b.max) throw new RangeError(`${label}[${k}] invalid bounds: min=${b.min} > max=${b.max}`);
    if (b.min > 0n) positive = true;
  }
  if (requirePositiveMin && !positive) {
    throw new RangeError(`${label} must contain at least one reserve with min > 0`);
  }
}

/**
 * Fail-closed check of a whole envelope, mirroring `validate_envelope` in fillguard.py and the
 * contract's own checks. Run by `buildEnvelope` and again before any serialization, because
 * `FillEnvelope` is exported and a caller can build one by hand.
 */
export function validateEnvelope(e: FillEnvelope): void {
  if (typeof e.pool !== 'string' || !StrKey.isValidContract(e.pool)) {
    throw new TypeError('pool must be a valid C... contract address');
  }
  assertAccountOrContract(e.borrower, 'borrower');
  if (!Number.isInteger(e.fillPercent) || e.fillPercent < 1 || e.fillPercent > 100) {
    throw new RangeError(`fillPercent must be in 1..=100, got ${e.fillPercent}`);
  }
  assertU32(e.expectedAuctionBlock, 'expectedAuctionBlock');
  assertU32(e.maxLedger, 'maxLedger');
  if (e.maxLedger < e.expectedAuctionBlock) {
    throw new RangeError('maxLedger must be >= expectedAuctionBlock');
  }
  validateBounds(e.collateralBounds, 'collateralBounds', true);
  validateBounds(e.liabilityBounds, 'liabilityBounds', false);
}

function i128(v: bigint): xdr.ScVal {
  return nativeToScVal(v, { type: 'i128' });
}

function sym(name: string): xdr.ScVal {
  return xdr.ScVal.scvSymbol(name);
}

function boundsMap(bounds: Map<number, DeltaBound>): xdr.ScVal {
  const entries = [...bounds.entries()]
    .sort(([a], [b]) => a - b)
    .map(
      ([k, b]) =>
        new xdr.ScMapEntry({
          key: xdr.ScVal.scvU32(k),
          // contracttype struct: fields as symbol keys, sorted (max < min)
          val: xdr.ScVal.scvMap([
            new xdr.ScMapEntry({ key: sym('max'), val: i128(b.max) }),
            new xdr.ScMapEntry({ key: sym('min'), val: i128(b.min) }),
          ]),
        })
    );
  return xdr.ScVal.scvMap(entries);
}

/** `FillEnvelope` as the Soroban struct value (fields sorted by name, as the host requires). */
export function envelopeToScVal(e: FillEnvelope): xdr.ScVal {
  validateEnvelope(e);
  const fields: [string, xdr.ScVal][] = [
    ['borrower', nativeToScVal(e.borrower, { type: 'address' })],
    ['collateral_bounds', boundsMap(e.collateralBounds)],
    ['expected_auction_block', xdr.ScVal.scvU32(e.expectedAuctionBlock)],
    ['fill_percent', xdr.ScVal.scvU32(e.fillPercent)],
    ['liability_bounds', boundsMap(e.liabilityBounds)],
    ['max_ledger', xdr.ScVal.scvU32(e.maxLedger)],
    ['pool', nativeToScVal(e.pool, { type: 'address' })],
  ];
  fields.sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  return xdr.ScVal.scvMap(fields.map(([k, v]) => new xdr.ScMapEntry({ key: sym(k), val: v })));
}

export class FillGuardContract extends Contract {
  constructor(address: string) {
    super(address);
  }

  /** base64 XDR of the `guarded_fill(operator, envelope)` invoke operation. */
  public guarded_fill(operator: string, envelope: FillEnvelope): string {
    assertAccountOrContract(operator, 'operator');
    return this.call(
      'guarded_fill',
      nativeToScVal(operator, { type: 'address' }),
      envelopeToScVal(envelope)
    ).toXDR('base64');
  }
}
