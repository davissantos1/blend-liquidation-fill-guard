import { Keypair, StrKey, scValToNative, xdr } from '@stellar/stellar-sdk';
import * as fs from 'fs';
import * as path from 'path';
import {
  FillEnvelope,
  FillGuardContract,
  I128_MIN,
  I128_MAX,
  OPEN_UPPER_BOUND,
  applyBpsTolerance,
  buildEnvelope,
  computeDeltas,
  envelopeToScVal,
  validateEnvelope,
} from '../src/fill_guard';

const GUARD = 'CA4V2WKTDEFE2DDBN67VTEO2DBLLCXMPPZPY4KR7QRGNOC4JIEHFXUFD';
const POOL = StrKey.encodeContract(Buffer.alloc(32, 7));
const BORROWER = Keypair.fromRawEd25519Seed(Buffer.alloc(32, 1)).publicKey();
const OPERATOR = Keypair.fromRawEd25519Seed(Buffer.alloc(32, 2)).publicKey();

const m = (o: Record<number, bigint>) => new Map(Object.entries(o).map(([k, v]) => [Number(k), v]));

describe('applyBpsTolerance matches fillguard.py apply_bps_tolerance', () => {
  const cases = JSON.parse(fs.readFileSync(path.join(__dirname, 'tolerance_parity.json'), 'utf8')) as {
    expected: string; bps: number; kind: 'collateral' | 'liability'; min: string; max: string;
  }[];
  it('covers the generated table', () => expect(cases.length).toBe(150));
  it.each(cases)('$kind expected=$expected bps=$bps', (c) => {
    const b = applyBpsTolerance(BigInt(c.expected), c.bps, c.kind);
    expect(b.min.toString()).toBe(c.min);
    expect(b.max.toString()).toBe(c.max);
  });
  it('rejects what the CLI rejects', () => {
    expect(() => applyBpsTolerance(-1n, 200, 'collateral')).toThrow(RangeError);
    expect(() => applyBpsTolerance(I128_MAX + 1n, 200, 'liability')).toThrow(RangeError);
    expect(() => applyBpsTolerance(10n, 10_001, 'collateral')).toThrow(RangeError);
    expect(() => applyBpsTolerance(10n, -1, 'collateral')).toThrow(RangeError);
    expect(() => applyBpsTolerance(10n, 1.5, 'collateral')).toThrow(RangeError);
  });
});

describe('computeDeltas', () => {
  it('returns after - before per reserve and drops zeros', () => {
    const before = { collateral: m({ 0: 100n, 2: 5n }), liabilities: m({ 1: 10n }), supply: m({ 3: 7n }) };
    const after = { collateral: m({ 0: 350n, 2: 5n }), liabilities: m({ 1: 25n, 4: 3n }), supply: m({ 3: 7n }) };
    const d = computeDeltas(before, after);
    expect([...d.collateral]).toEqual([[0, 250n]]);
    expect([...d.liabilities].sort()).toEqual([[1, 15n], [4, 3n]]);
    expect(d.supply.size).toBe(0);
  });
  it('sees reserves that disappear', () => {
    const d = computeDeltas(
      { collateral: m({ 0: 9n }), liabilities: m({}), supply: m({}) },
      { collateral: m({}), liabilities: m({}), supply: m({}) }
    );
    expect([...d.collateral]).toEqual([[0, -9n]]);
  });
});

describe('buildEnvelope', () => {
  const base = {
    pool: POOL, borrower: BORROWER, expectedAuctionBlock: 1234, maxLedger: 1300, fillPercent: 50, toleranceBps: 200,
  };
  const good = { collateral: m({ 3: 2_500_000_000n, 0: 1n }), liabilities: m({ 1: 1_500_000_000n }), supply: m({}) };

  it('widens simulated deltas exactly like the CLI', () => {
    const e = buildEnvelope({ ...base, deltas: good });
    expect(e.collateralBounds.get(3)).toEqual({ min: 2_450_000_000n, max: OPEN_UPPER_BOUND });
    expect(e.collateralBounds.get(0)).toEqual({ min: 1n, max: OPEN_UPPER_BOUND });
    expect(e.liabilityBounds.get(1)).toEqual({ min: 0n, max: 1_530_000_000n });
  });
  it('fails closed on fills the guard would reject', () => {
    expect(() => buildEnvelope({ ...base, deltas: { ...good, supply: m({ 2: 1n }) } })).toThrow(/supply/);
    expect(() => buildEnvelope({ ...base, deltas: { ...good, collateral: m({ 0: -1n }) } })).toThrow(/collateral/);
    expect(() => buildEnvelope({ ...base, deltas: { ...good, collateral: m({}) } })).toThrow(/min > 0/);
    expect(() => buildEnvelope({ ...base, deltas: { ...good, liabilities: m({ 1: -5n }) } })).toThrow(/liabilities/);
    expect(() => buildEnvelope({ ...base, fillPercent: 0, deltas: good })).toThrow(RangeError);
    expect(() => buildEnvelope({ ...base, fillPercent: 101, deltas: good })).toThrow(RangeError);
    expect(() => buildEnvelope({ ...base, maxLedger: -1, deltas: good })).toThrow(RangeError);
    expect(() => buildEnvelope({ ...base, expectedAuctionBlock: 2 ** 32, deltas: good })).toThrow(RangeError);
  });
});

describe('guarded_fill operation XDR', () => {
  const envelope = buildEnvelope({
    pool: POOL, borrower: BORROWER, expectedAuctionBlock: 1234, maxLedger: 1300, fillPercent: 50, toleranceBps: 200,
    deltas: { collateral: m({ 5: 10n, 2: 2_500_000_000n }), liabilities: m({ 4: 7n, 1: 1_500_000_000n }), supply: m({}) },
  });
  // stellar-sdk 17 XDR values serialize to plain JSON-like trees; compare on that tree
  const tree = (x: unknown): any => JSON.parse(JSON.stringify(x, (_k, v) => (typeof v === 'bigint' ? v.toString() : v)));

  it('encodes the struct with sorted symbol keys and sorted u32 maps of i128 bounds', () => {
    const t = tree(envelopeToScVal(envelope));
    expect(t.map.map((e: any) => e.key.symbol)).toEqual([
      'borrower', 'collateral_bounds', 'expected_auction_block', 'fill_percent', 'liability_bounds', 'max_ledger', 'pool',
    ]);
    const col = t.map.find((e: any) => e.key.symbol === 'collateral_bounds').val.map;
    expect(col.map((e: any) => e.key.u32)).toEqual([2, 5]);
    expect(col[0].val.map.map((e: any) => e.key.symbol)).toEqual(['max', 'min']);
    expect(col[0].val.map[1].val).toEqual({ i128: '2450000000' });
    const liab = t.map.find((e: any) => e.key.symbol === 'liability_bounds').val.map;
    expect(liab.map((e: any) => e.key.u32)).toEqual([1, 4]);
    expect(t.map.find((e: any) => e.key.symbol === 'fill_percent').val).toEqual({ u32: 50 });
  });

  it('round-trips through XDR to the same native values', () => {
    const n = scValToNative(xdr.ScVal.fromXDR(envelopeToScVal(envelope).toXDR('base64'), 'base64'));
    expect(n.pool).toBe(POOL);
    expect(n.borrower).toBe(BORROWER);
    expect(n.expected_auction_block).toBe(1234);
    expect(n.max_ledger).toBe(1300);
    expect(n.fill_percent).toBe(50);
    expect(n.collateral_bounds['2']).toEqual({ min: 2_450_000_000n, max: OPEN_UPPER_BOUND });
    expect(n.collateral_bounds['5']).toEqual({ min: 10n, max: OPEN_UPPER_BOUND });
    expect(n.liability_bounds['1']).toEqual({ min: 0n, max: 1_530_000_000n });
    expect(n.liability_bounds['4']).toEqual({ min: 0n, max: 7n });
  });

  it('builds an invoke of guarded_fill(operator, envelope) on the guard contract', () => {
    const op = tree(xdr.Operation.fromXDR(new FillGuardContract(GUARD).guarded_fill(OPERATOR, envelope), 'base64'));
    const inv = op.body.invoke_host_function.host_function.invoke_contract;
    expect(inv.contract_address).toBe(GUARD);
    expect(inv.function_name).toBe('guarded_fill');
    expect(inv.args).toHaveLength(2);
    expect(inv.args[0]).toEqual({ address: OPERATOR });
    expect(inv.args[1]).toEqual(tree(envelopeToScVal(envelope)));
  });
});

describe('whole-envelope validation (builder and serialization boundary)', () => {
  const base = {
    pool: POOL, borrower: BORROWER, expectedAuctionBlock: 1234, maxLedger: 1300, fillPercent: 50, toleranceBps: 200,
  };
  const good = { collateral: m({ 0: 2_500_000_000n }), liabilities: m({ 1: 1_500_000_000n }), supply: m({}) };
  const valid = (): FillEnvelope => buildEnvelope({ ...base, deltas: good });

  it('rejects maxLedger below expectedAuctionBlock, like fillguard.py', () => {
    expect(() => buildEnvelope({ ...base, expectedAuctionBlock: 1234, maxLedger: 1233, deltas: good })).toThrow(
      /maxLedger must be >= expectedAuctionBlock/
    );
    expect(() => buildEnvelope({ ...base, expectedAuctionBlock: 1234, maxLedger: 1234, deltas: good })).not.toThrow();
  });

  it('rejects a reserve index that is not a canonical u32', () => {
    for (const k of [-1, 1.5, 2 ** 32, Number.NaN]) {
      const bad = new Map<number, bigint>([[0, 100n], [k, 5n]]);
      expect(() => buildEnvelope({ ...base, deltas: { ...good, collateral: bad } })).toThrow(/canonical u32/);
      expect(() => buildEnvelope({ ...base, deltas: { ...good, liabilities: new Map([[k, 5n]]) } })).toThrow(
        /canonical u32/
      );
    }
  });

  it('keeps an explicit zero collateral delta at the contract default [0, 0] instead of an open ceiling', () => {
    const e = buildEnvelope({ ...base, deltas: { ...good, collateral: m({ 0: 2_500_000_000n, 3: 0n }) } });
    expect(e.collateralBounds.has(3)).toBe(false); // absent == [0, 0] in check_delta_map
    expect([...e.collateralBounds.keys()]).toEqual([0]);
    const l = buildEnvelope({ ...base, deltas: { ...good, liabilities: m({ 1: 1_500_000_000n, 4: 0n }) } });
    expect(l.liabilityBounds.has(4)).toBe(false);
    expect(() => buildEnvelope({ ...base, deltas: { ...good, collateral: m({ 3: 0n }) } })).toThrow(/min > 0/);
  });

  it('rejects addresses of the wrong kind', () => {
    expect(() => buildEnvelope({ ...base, pool: BORROWER, deltas: good })).toThrow(/contract address/);
    expect(() => buildEnvelope({ ...base, pool: 'not-an-address', deltas: good })).toThrow(/contract address/);
    expect(() => buildEnvelope({ ...base, borrower: 'GBAD', deltas: good })).toThrow(/borrower/);
    expect(() => new FillGuardContract(GUARD).guarded_fill('GBAD', valid())).toThrow(/operator/);
  });

  it('refuses to serialize a hand-built envelope the contract would reject', () => {
    const cases: [string, (e: FillEnvelope) => void, RegExp][] = [
      ['min > max', (e) => e.collateralBounds.set(0, { min: 10n, max: 9n }), /min=10 > max=9/],
      ['no positive collateral', (e) => e.collateralBounds.set(0, { min: 0n, max: 5n }), /min > 0/],
      ['above i128', (e) => e.liabilityBounds.set(1, { min: 0n, max: I128_MAX + 1n }), /i128/],
      ['below i128', (e) => e.liabilityBounds.set(1, { min: I128_MIN - 1n, max: 0n }), /i128/],
      ['negative reserve', (e) => e.liabilityBounds.set(-1, { min: 0n, max: 0n }), /canonical u32/],
      ['percent 0', (e) => (e.fillPercent = 0), /fillPercent/],
      ['percent 101', (e) => (e.fillPercent = 101), /fillPercent/],
      ['ledger window', (e) => (e.maxLedger = e.expectedAuctionBlock - 1), /maxLedger/],
      ['ledger not u32', (e) => (e.maxLedger = 2 ** 32), /u32/],
      ['pool is an account', (e) => (e.pool = BORROWER), /contract address/],
    ];
    for (const [name, mutate, err] of cases) {
      const e = valid();
      mutate(e);
      expect(() => validateEnvelope(e)).toThrow(err);
      expect(() => envelopeToScVal(e)).toThrow(err);
      expect(() => new FillGuardContract(GUARD).guarded_fill(OPERATOR, e)).toThrow(err);
      expect(name).toBeTruthy();
    }
  });

  it('accepts a contract address as borrower or operator (Address in the ABI)', () => {
    const e = valid();
    e.borrower = StrKey.encodeContract(Buffer.alloc(32, 9));
    expect(() => new FillGuardContract(GUARD).guarded_fill(StrKey.encodeContract(Buffer.alloc(32, 8)), e)).not.toThrow();
  });
});
