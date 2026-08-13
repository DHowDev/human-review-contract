# Security policy

## Reporting

Please report suspected vulnerabilities privately to the repository owner through
the security-reporting channel on the hosting profile. Do not open a public issue
with exploit details.

Never attach real customer data, source-system exports, credentials, access
tokens, cookies, or production review journals. Reproduce with the synthetic
fixtures in this repository.

## Supported versions

This is a small showcase. Only the latest commit on `main` is supported.

## Scope notes

The JSONL store detects malformed or contradictory event streams, but it is not
a cryptographically signed audit log and does not defend against an attacker who
can rewrite the file. Keep journals on access-controlled storage and add signed,
remote, append-only retention when the threat model requires it.
