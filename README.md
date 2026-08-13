# human-review-contract

A small, dependency-free Python reference implementation for putting a human
review boundary between machine output and downstream export.

> **Publication/licensing note:** this repository intentionally has **no
> software license**. See [NO-LICENSE.md](NO-LICENSE.md). Public visibility is
> not permission to copy, modify, or redistribute the code.

This is an independent, clean-room showcase. It contains original generic code
and synthetic fixtures only. It is not affiliated with or endorsed by any
platform, employer, client, or collaborator.

## Contract

Every item begins with one canonical producer output. The journal stores its
canonical JSON and SHA-256 digest. A reviewer then records exactly one current
choice (while retaining all earlier events):

| Decision | Resolved? | Export behavior |
|---|---:|---|
| `accept` | yes | export the immutable original |
| `edit` | yes | export the human-edited output; retain original + digest |
| `reject` | yes | omit output; retain decision and reason in the journal |
| `defer` | no | block the entire export until superseded |

An item with no decision is also unresolved. The JSONL journal is append-only by
API convention, so restarting the process and calling `status` reconstructs the
current queue. Decisions bind to the original digest. Strict replay rejects
unknown fields, duplicate IDs, malformed timestamps, orphan decisions, and
content/digest mismatches.

This is a workflow audit record, **not** a cryptographically signed ledger. See
[docs/security.md](docs/security.md).

## Requirements

- Python 3.10+
- no runtime dependencies

## Run the example

```sh
./examples/run_example.sh
```

The example deliberately proves the unresolved export gate first (exit `3`),
then resumes the journal, records an edit, and exports two synthetic records to
`examples/out/`.

## CLI

From a source checkout:

```sh
export PYTHONPATH="$PWD/src"
python3 -m human_review_contract --help
```

Typical lifecycle:

```sh
python3 -m human_review_contract add \
  --journal review.jsonl --item alpha \
  --input fixtures/original-alpha.json \
  --producer my-local-tool --produced-at 2026-01-02T03:04:05Z \
  --correlation-id local-run-1

python3 -m human_review_contract decide \
  --journal review.jsonl --item alpha --decision accept \
  --reviewer reviewer-name --reason "Checked against source"

python3 -m human_review_contract status --journal review.jsonl
python3 -m human_review_contract export \
  --journal review.jsonl --output resolved.jsonl
```

Exit codes: `0` success, `2` invalid input/journal, `3` unresolved export gate.

## Verify

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 -m compileall -q src tests
./examples/run_example.sh
python3 scripts/privacy_scan.py
```

The scanner checks tracked-candidate text for common secret/private-data
patterns. It is a narrow release hygiene check, not a substitute for a dedicated
secret scanner or review.

## Design boundaries

- Local file I/O only; the package has no network integration.
- JSON values only; NaN/infinity and non-JSON Python values fail closed.
- The original event can never be replaced through the API.
- An edit is separate from the original and requires reviewer, reason, and time.
- Export is atomic and all-or-nothing with respect to unresolved state.
- Concurrent multi-writer coordination, signatures, authentication, and remote
  retention are intentionally out of scope.

See [docs/case-study.md](docs/case-study.md) for the worked flow and
[docs/security.md](docs/security.md) for threat boundaries.
