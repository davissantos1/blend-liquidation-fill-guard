# Video script — Blend Liquidation Fill Guard (2:30)

Status: recording script. The owner recorded the scenes on 2026-12-24; this is the narration (v2, 2026-12-24,
confident and commercial, about 2:10) for the voice track. Limits and caveats stay in `README.md`, not in the voice-over. A video is optional under the rules. Record from the
final commit. Scene 6 shows the single Testnet run of 2026-12-25
([record](testnet/demo-20261226T0247Z.md)), with the on-screen label "Testnet, our own pool; competitor was a CLI fill".

## Safe recording setup

- Use a disposable environment (a fresh VM, container or user) with **no credentials**: no Stellar
  secret keys, no mainnet accounts, no `.env`, no tokens in the shell environment.
- Start a clean shell history (for bash: `HISTFILE=/dev/null`); never replay an everyday shell
  history, which can show secrets.
- Exact checkout of the final commit (`git rev-parse HEAD` on screen once), clean tree.
- Do not reinstall or rebuild just to record. The contract build, tests and `apply_patch.sh` can be
  shown from a **labelled CI log of that exact commit** (job name and commit SHA visible), or run once
  and cut; never fake an output. The CI does **not** run the mutation harness: show it from the dated
  local report `docs/mutation_run_log.md` (with its source hash, labelled "local run, <date>") or from
  a real run in a disposable checkout of the final SHA.
- If you do run the bot patch on camera: `bash keeper_bot/scripts/apply_patch.sh /tmp/fillguard-bot-$(date +%s)`
  (a path that does not exist yet; it refuses an existing directory, even an empty one). Show only its
  real output.
- The mutation harness edits the source while it runs: only run it in a separate disposable checkout,
  and show on screen that the source hash is restored at the end.

Terminal at the repository's `blend_fill_guard/` directory, font 18 pt or larger, dark theme;
browser tabs on the Stellar Expert transactions and on Stellar Lab.

| Time | Scene | On screen | Voice-over (English) | Rubric |
|---|---|---|---|---|
| 0:00–0:15 | 1. Hook | `README.md` top: the one-line pitch | "Liquidations keep Blend solvent, and any keeper can fill them. But a fill is signed against a quote. If someone fills first, your transaction can still land, on a position you never priced. Fill Guard fixes that." | — |
| 0:15–0:35 | 2. The gap in Blend | `pool/src/auctions/auction.rs` at tag `v2.0.0_pool_cli22.0.1`, `fill()` signature highlighted (from `docs/blend_source_crosscheck_2026-12-14.md`) | "Blend V2's fill takes a single number: a percentage. No expected auction, no minimum collateral, no maximum debt. Whatever the pool holds when your transaction lands is what you get." | Innovation |
| 0:35–1:00 | 3. Executed proof | Only if `cargo test --workspace --offline executed_guard_vs_unguarded -- --nocapture` really prints the before/after table on your run: a real local capture, labelled with date and commit. Otherwise the archived numbers in [Executed offline comparison](RESULTS.md#executed-offline-comparison), labelled "archived". Never call it a CI log unless that CI log prints the table; on-screen label "replay in a test VM" | "Here it is, replayed on Blend's official pool code in a test VM. An unguarded twenty percent fill lands with sixty-seven percent fewer collateral shares and sixty-eight percent less debt than the keeper simulated. The same fill through Fill Guard reverts cleanly, and nothing changes." | Working product |
| 1:00–1:20 | 4. How the guard works | `README.md` Mermaid diagram, then [On-Chain Invariant](ARCHITECTURE.md#on-chain-invariant) | "One call, fully atomic. Guarded fill confirms the auction, snapshots your positions, fills, and checks every reserve against the bounds you set. Inside your tolerance, it goes through. Outside, it reverts." | Innovation |
| 1:20–1:40 | 5. On Stellar | Stellar Lab contract page for `CCEP4QHT…`; Stellar Expert deploy TX `ab815a98…`; `TESTNET_DEPLOYMENT.md`; on-screen label "Testnet, deployed 2026-12-25" | "We deployed Fill Guard on Stellar Testnet and ran guarded fills on our own pool, built on Blend's official code. Mainnet's Fixed v2.1 pool runs that same pool code, so no pool contract change is needed." | Working product |
| 1:40–2:05 | 6. Inside Blend's own bot | [Keeper operator reference](../keeper_bot/OPERATOR_REFERENCE.md), routes; the labelled CI log of `apply_patch.sh` (bot suite passing); the Testnet TXs `36377ced…` (competing CLI fill) and `a31cdada…` (guarded bot fill) and the `guarded_fills` reconciliation row (`differs`); on-screen label "Testnet, our own pool; competitor was a CLI fill" | "No protocol upgrade. Install our patch to Blend's own auctioneer bot and enable the guard: eligible liquidation fills are protected, and incompatible ones fail closed by default." | Market fit |
| 2:05–2:20 | 7. Quality | Labelled CI log of the final commit: `cargo test` (19 passed) and the `contract` digest check. Mutation is **not** a CI job: show `docs/mutation_run_log.md` (dated, with its source hash, labelled "local run, <date>") or a real run in a disposable checkout of the final SHA with the restored hash on screen | "Nineteen invariant tests. All nineteen mutants killed in a local run. A pinned toolchain, and CI that rebuilds the contract and checks its exact digest on every code change." | Code quality |
| 2:20–2:30 | 8. Close | `README.md` top: the one-line pitch and the repository link on screen | "Fill Guard. Sign the fill you priced, or don't fill at all. Open source on Stellar, and ready to test today." | — |


Narration pace: about 2 words per second including pauses (150–160 wpm with short pauses). Listen
back and trim words rather than speeding up any evidence shot.

## Must not appear

- Private keys, seed phrases, `.env` files, wallet passwords, RPC URLs with tokens, shell history.
- Any claim of an audit, mainnet deployment, users, demand, monetary loss or a prize.
- "Byte-identical" or "live" for the 2026-12-15 instance, or for the current one without
  re-checking the contract and WASM before recording.
- The self-deployed Testnet pool called "the Blend pool": it runs Blend's official WASM, but it is ours.
- "Anything it can't protect is blocked": legacy routes and an explicit fallback exist.
- A two-bot result that was not actually recorded, or a reconciliation inferred from a missing warning.
- Mutation results labelled as a CI log (the CI does not run the mutation harness).
- The bot shown as operating safely on a live network: after an unknown send outcome it blocks and
  needs the operator, and every guarded fill needs operator review.

## Checklist de gravação (para o Davi)

1. Usar um ambiente descartável, sem nenhuma credencial, com histórico do shell limpo (`HISTFILE=/dev/null`) e checkout exato do commit final.
2. Não reinstalar nada só para gravar: mostrar o log do CI do commit final, com o nome do job e o SHA visíveis, para build, testes e `apply_patch.sh`. A mutação não roda no CI: mostrar o relatório local datado (`docs/mutation_run_log.md`, com o hash do código) com o rótulo "execução local", ou rodar num checkout descartável do SHA final.
3. Se rodar o `apply_patch.sh` na tela, usar um caminho que ainda não existe (o script recusa até uma pasta vazia). A mutação só num checkout descartável, mostrando o hash restaurado no fim.
4. Gravar as cenas 1 a 8 seguindo a tabela; manter o vídeo entre 2 e 3 minutos.
5. Na cena 6, mostrar as duas TXs e a linha de reconciliação, com o rótulo da tabela; não chamar de corrida entre dois bots.
6. Conferir que nenhuma chave, senha, histórico ou URL de RPC com token aparece na tela.
7. Subir o vídeo, colar o link no lugar de `<VIDEO_URL>` em `SUBMISSION.md` e no formulário da DoraHacks, regenerar `docs/push_set.sha256` e abrir um PR.
