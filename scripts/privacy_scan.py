#!/usr/bin/env python3
"""Conservative, dependency-free scan for accidental public-release material."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED = {"scripts/privacy_scan.py"}
PATTERNS = {
    "private_key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "aws_access_key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "github_token": re.compile(r"gh[ps]_[A-Za-z0-9]{30,}"),
    "generic_secret_assignment": re.compile(r"(?i)(?:api[_-]?key|access[_-]?token|client[_-]?secret|password)\s*[:=]\s*['\"][^'\"]{8,}"),
    "email_address": re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b"),
    "private_path": re.compile(r"/(?:Users|home)/[A-Za-z0-9._-]+/"),
}


def candidates() -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT, check=True, capture_output=True, text=True,
    )
    return [line for line in result.stdout.splitlines() if line and line not in EXCLUDED]


def main() -> int:
    findings = []
    scanned = 0
    for relative in candidates():
        path = ROOT / relative
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            findings.append((relative, "binary_file"))
            continue
        scanned += 1
        for name, pattern in PATTERNS.items():
            if pattern.search(text):
                findings.append((relative, name))
    if findings:
        for path, name in findings:
            print(f"FAIL {name}: {path}", file=sys.stderr)
        return 1
    print(f"privacy_scan: PASS ({scanned} UTF-8 files, {len(PATTERNS)} patterns)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
