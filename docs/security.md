# Security and privacy model

## Assets and trust boundary

The journal may contain producer outputs, edits, reviewer identifiers, reasons,
and timestamps. The trusted boundary is the local account and storage containing
the journal. The CLI does not transmit data or hold credentials.

## Integrity controls

- Canonical JSON (`sort_keys`, compact separators, no NaN/infinity) is hashed
  with SHA-256 when an original is appended.
- Replay recomputes that digest and rejects modified original content.
- Every decision repeats the original digest and replay verifies the binding.
- Duplicate originals and decision IDs, orphan decisions, unknown fields, and
  unsupported schema versions fail closed.
- New events are appended and `fsync`ed; exports use a temporary file, `fsync`,
  and atomic replacement.

These controls catch accidental corruption and unsophisticated edits. They do
not authenticate an event. Anyone able to rewrite the complete journal can
recompute digests. Use signatures, authenticated reviewer identity, immutable
remote retention, and independent timestamps when non-repudiation is required.

## Concurrency and availability

This showcase assumes one writer per journal. `O_APPEND` prevents ordinary
seek/write overlap for individual event lines, but the read-validate-append
sequence is not transactionally locked across processes. Multiple writers can
race. Use a database transaction or an OS lock in deployments that allow
concurrent writers.

The implementation does not cap journal size, JSON depth, or field length apart
from item IDs. Treat journals as trusted-size local inputs or add deployment
limits. A truncated final line fails replay and requires operator recovery from a
known-good copy.

## Confidentiality and privacy

- Store journals with least-privilege filesystem access. New journals request
  mode `0600` on POSIX; existing-file permissions are not changed.
- Do not put journals, exports, customer data, or credentials in source control.
  `.gitignore` excludes JSONL except synthetic fixtures.
- Reviewer names and reasons can be personal data. Establish retention and
  deletion policy before production use.
- Public issues and vulnerability reports must use synthetic reproductions.

The repository fixtures use invented labels and timestamps only. The project
includes `scripts/privacy_scan.py` for a conservative pattern check of public
text. False positives are allowlisted only when they are documentation examples
of prohibited content.

## Network boundary

The package imports no HTTP, socket, subprocess, or browser-automation modules.
Its only side effects are local journal/export file operations and CLI output.
The test suite's import-policy scan protects this narrow boundary.

## Safe integration

A production adapter should validate authorization before calling `decide`,
keep the journal outside a web-served directory, serialize writers, minimize
free-text reasons, encrypt sensitive storage where appropriate, and make
successful export a prerequisite for downstream release rather than bypassing
the gate.
