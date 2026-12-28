import * as fs from 'fs';
import * as path from 'path';
import { Account, Keypair, Networks, StrKey, TransactionBuilder, rpc, xdr } from '@stellar/stellar-sdk';
import { FillGuardContract, buildEnvelope } from '../src/fill_guard';

const ROOT = path.join(__dirname, '..');
const lock = JSON.parse(fs.readFileSync(path.join(ROOT, 'package-lock.json'), 'utf8')) as {
  packages: Record<string, { version: string }>;
};

describe('runtime dependencies', () => {
  it('every installed axios is the patched one (GHSA-6746-99mh-37fc fixed in 1.21.0) and matches the lock', () => {
    const entries = Object.entries(lock.packages).filter(([k]) => k.endsWith('node_modules/axios'));
    expect(entries.length).toBeGreaterThan(0);
    for (const [where, pkg] of entries) {
      const manifest = path.join(ROOT, where, 'package.json');
      // npm ci must have installed it: a missing directory is a failure, not a skip.
      expect(fs.existsSync(manifest)).toBe(true);
      const installed = JSON.parse(fs.readFileSync(manifest, 'utf8')).version as string;
      expect(installed).toBe(pkg.version);
      const [maj, min] = installed.split('.').map(Number);
      expect(maj).toBe(1);
      expect(min).toBeGreaterThanOrEqual(21);
    }
  });

  it('the installed stellar-sdk is the locked version', () => {
    const installed = JSON.parse(
      fs.readFileSync(path.join(ROOT, 'node_modules', '@stellar', 'stellar-sdk', 'package.json'), 'utf8')
    ).version;
    expect(installed).toBe(lock.packages['node_modules/@stellar/stellar-sdk'].version);
  });

  it('runs on the Node version the SDK requires (>=22.12)', () => {
    const [maj, min] = process.versions.node.split('.').map(Number);
    expect(maj > 22 || (maj === 22 && min >= 12)).toBe(true);
  });
});

describe('SDK boundary, offline', () => {
  it('the SDK RPC client refuses plain http without allowHttp (no request is made)', () => {
    expect(() => new rpc.Server('http://rpc.invalid.example')).toThrow();
    expect(() => new rpc.Server('https://rpc.invalid.example')).not.toThrow();
  });

  it('a guarded_fill op built by this module goes into an SDK transaction unchanged', () => {
    const guard = 'CA4V2WKTDEFE2DDBN67VTEO2DBLLCXMPPZPY4KR7QRGNOC4JIEHFXUFD';
    const operator = Keypair.fromRawEd25519Seed(Buffer.alloc(32, 2)).publicKey();
    const envelope = buildEnvelope({
      pool: StrKey.encodeContract(Buffer.alloc(32, 7)),
      borrower: Keypair.fromRawEd25519Seed(Buffer.alloc(32, 1)).publicKey(),
      expectedAuctionBlock: 100,
      maxLedger: 120,
      fillPercent: 50,
      deltas: {
        collateral: new Map([[0, 2_500_000_000n]]),
        liabilities: new Map([[1, 1_500_000_000n]]),
        supply: new Map(),
      },
      toleranceBps: 200,
    });
    const opXdr = new FillGuardContract(guard).guarded_fill(operator, envelope);
    const tx = new TransactionBuilder(new Account(operator, '1'), { fee: '100', networkPassphrase: Networks.TESTNET })
      .addOperation(xdr.Operation.fromXDR(opXdr, 'base64'))
      .setTimeout(30)
      .build();
    // Round trip through the SDK's own envelope encoding: nothing is signed or sent.
    const again = TransactionBuilder.fromXDR(tx.toXDR(), Networks.TESTNET);
    expect(again.operations).toHaveLength(1);
    expect(again.operations[0].type).toBe('invokeHostFunction');
    const json = (x: unknown) =>
      JSON.parse(JSON.stringify(x, (_k, v) => (typeof v === 'bigint' ? v.toString() : v)));
    const env = json(xdr.TransactionEnvelope.fromXDR(tx.toXDR(), 'base64'));
    const call = env.tx.tx.operations[0].body.invoke_host_function.host_function.invoke_contract;
    const ours = json(xdr.Operation.fromXDR(opXdr, 'base64')).body.invoke_host_function.host_function.invoke_contract;
    expect(call.contract_address).toBe(guard);
    expect(call.function_name).toBe('guarded_fill');
    expect(call.args).toHaveLength(2);
    expect(call).toEqual(ours);
  });
});
