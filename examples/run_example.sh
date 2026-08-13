#!/usr/bin/env sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
OUT="$ROOT/examples/out"
rm -rf "$OUT"
mkdir -p "$OUT"
export PYTHONPATH="$ROOT/src"
CLI="python3 -m human_review_contract"
$CLI add --journal "$OUT/review.jsonl" --item alpha --input "$ROOT/fixtures/original-alpha.json" --producer synthetic-demo --produced-at 2026-01-02T03:04:05Z --correlation-id example-run
$CLI add --journal "$OUT/review.jsonl" --item beta --input "$ROOT/fixtures/original-beta.json" --producer synthetic-demo --produced-at 2026-01-02T03:04:06Z --correlation-id example-run
$CLI decide --journal "$OUT/review.jsonl" --item alpha --decision accept --reviewer example-reviewer --reason "Synthetic fixture checked" --decided-at 2026-01-02T04:00:00Z --decision-id example-alpha
$CLI decide --journal "$OUT/review.jsonl" --item beta --decision defer --reviewer example-reviewer --reason "Demonstrate resumability" --decided-at 2026-01-02T04:00:01Z --decision-id example-beta-defer
if $CLI export --journal "$OUT/review.jsonl" --output "$OUT/export.jsonl"; then
  echo "expected unresolved export to fail" >&2; exit 1
else
  code=$?; [ "$code" -eq 3 ] || exit "$code"
fi
$CLI decide --journal "$OUT/review.jsonl" --item beta --decision edit --reviewer example-reviewer --reason "Synthetic wording improved" --edited-output "$ROOT/fixtures/edited-beta.json" --decided-at 2026-01-02T04:05:00Z --decision-id example-beta-edit
$CLI status --journal "$OUT/review.jsonl"
$CLI export --journal "$OUT/review.jsonl" --output "$OUT/export.jsonl"
printf 'journal_events=%s export_records=%s\n' "$(wc -l < "$OUT/review.jsonl" | tr -d ' ')" "$(wc -l < "$OUT/export.jsonl" | tr -d ' ')"
