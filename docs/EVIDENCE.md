# Evidence and artifact provenance

## Current local candidate

| Artifact | SHA-256 | Evidence |
|---|---|---|
| Contract source | `c34ebace9cd931d1389e8c9bf19b817dc0274c3c5b9d871a299ba77890bcdd1b` | Includes the current test suite; production contract code is unchanged. |
| CLI source | `7fc2f75987767e0a4cc0620d232808e006192a1ecfdc9a044553df0493eae4e8` | Strict integer ranges and canonical encodings, duplicate-key rejection, exact input fields, fail-closed i128 bounds, simulation-only `send` unless `--broadcast`. |
| CLI tests | `7df5f0dbeec73292e17d6b8826a7a4ef736d847ad9f35dd87122a8b6334f1cd6` | 20 regression tests. |
| Release/deployed WASM | `998dc91b3731e2ef9d390263a8e5638aefd39993e204f9d66d3d436618a894cd` | 6,664 bytes; fetched deployed artifact and local release build match byte for byte. |

The current command results are recorded in
[`VERIFICATION_2026-12-18.md`](VERIFICATION_2026-12-18.md). This evidence is local and
does not claim that the public repository already contains these files.

## Public repository baseline

The public repository is
[`davissantos1/blend-liquidation-fill-guard`](https://github.com/davissantos1/blend-liquidation-fill-guard),
public and MIT licensed. Its recorded baseline commit is
`b79f77c908f8a807f74154378c706233d31063d2`; its contract source hash is
`1747530bb3dea2a5643c40a052181a5b783d80f0963b0e61cde85c58b6a6c17a`.

The current candidate adds contract tests and off-chain CLI validation. It does not change
the deployed contract behavior. The current synchronization files are
[`PUSH_SET.md`](PUSH_SET.md) and [`push_set.sha256`](push_set.sha256).

## Testnet artifacts

- Guard contract (2026-12-15, historical): `CA4V2WKTDEFE2DDBN67VTEO2DBLLCXMPPZPY4KR7QRGNOC4JIEHFXUFD`
- Guard contract (2026-12-25, current): `CCEP4QHTXW6VVREPGVTNJDQXMUIHPCYLIUAXOTW4GWB5V6B3DMPRGJYJ` ([record](testnet/redeploy-20261226T022757Z.I8sgur.md))
- Pinned Blend V2 pool used by the demonstration: `CBPT6O4XHBXC5JEPOEWFZJDOSHVOUU6NPYB2VLRP6Y2WY6IEAUUNTTS7`
- Successful guarded fill: [`39ee23c6…`](https://stellar.expert/explorer/testnet/tx/39ee23c643b260b498ea5010e5d93344228d9aca0db28f592242ecbde5901fa1)
- Competing direct fill: [`0a27364b…`](https://stellar.expert/explorer/testnet/tx/0a27364b18d010ed86457450e0df6e39f4724a631dcdbd15bdae770552d5decd)

The demonstrated pool was self-deployed with the pinned official pool WASM. It is not the
production Blend pool. The post-frontrun rejection was an RPC simulation, not an
on-chain transaction. See [`TESTNET_DEPLOYMENT.md`](../TESTNET_DEPLOYMENT.md) for the
scenario and limitations.
