# Public release integrity

The first published submission package is
[commit 8047642](https://github.com/davissantos1/blend-liquidation-fill-guard/tree/8047642a4ac8c2eb10aac90784a26dc7e465a1bc).
Its [original manifest](https://github.com/davissantos1/blend-liquidation-fill-guard/blob/8047642a4ac8c2eb10aac90784a26dc7e465a1bc/docs/push_set.sha256)
covered 61 files, plus the manifest itself. Its source was independently reviewed before publication.
The original private-to-public copy procedure and historical removal list remain in the
[original PUSH_SET record](https://github.com/davissantos1/blend-liquidation-fill-guard/blob/8047642a4ac8c2eb10aac90784a26dc7e465a1bc/docs/PUSH_SET.md).

The present documentation-only revision reorganizes the two READMEs and adds four categorized Markdown
documents, repairs cross-references in the submission and demo scripts, and restores the read-only
WASM fetch recipe; no change to code, lockfiles, scripts, pinned WASM fixtures, deployment evidence,
or historical test outputs. The current manifest covers 65 files, plus itself. It includes the new
documents and updated documentation hashes. The rebuild manifest remains unchanged.

## Verify the public tree

From the repository root:

```bash
sha256sum --strict -c docs/push_set.sha256
sha256sum --strict -c docs/rebuild_set.sha256
```

The first manifest checks release payload integrity, not an independent security audit or a signature.
The second checks seven unchanged rebuild inputs (Cargo manifests, lock, pinned Blend pool/backstop
WASM, CLI package initializer and license). A successful hash check is not a test result: follow
[REPRODUCE.md](REPRODUCE.md) to rebuild and test. The public repository does not run its own Actions
workflows; the code evidence comes from the reviewed private source and the unchanged published
artifacts. Historical hashes are retained in the original release commit above.

For judge-facing evidence see [RESULTS.md](RESULTS.md) and [EVIDENCE.md](EVIDENCE.md).
