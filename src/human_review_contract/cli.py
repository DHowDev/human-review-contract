"""Command-line interface for human-review-contract."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from .contract import AuditMetadata, Decision, ExportBlocked, InvalidEvent, ReviewJournal


def _json_file(path: str) -> Any:
    try:
        with Path(path).open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise InvalidEvent(f"cannot read JSON file {path!r}: {exc}") from exc


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="human-review-contract",
        description="Persist explicit human decisions in an append-only JSONL journal.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="append an immutable original output")
    add.add_argument("--journal", required=True)
    add.add_argument("--item", required=True)
    add.add_argument("--input", required=True, help="JSON file containing producer output")
    add.add_argument("--producer", required=True)
    add.add_argument("--produced-at", required=True)
    add.add_argument("--correlation-id", required=True)

    decide = sub.add_parser("decide", help="append accept/edit/reject/defer")
    decide.add_argument("--journal", required=True)
    decide.add_argument("--item", required=True)
    decide.add_argument("--decision", required=True, choices=[choice.value for choice in Decision])
    decide.add_argument("--reviewer", required=True)
    decide.add_argument("--reason", required=True)
    decide.add_argument("--edited-output", help="required for edit; forbidden otherwise")
    decide.add_argument("--decided-at")
    decide.add_argument("--decision-id")

    status = sub.add_parser("status", help="show current reconstructed state")
    status.add_argument("--journal", required=True)

    export = sub.add_parser("export", help="export only when every item is resolved")
    export.add_argument("--journal", required=True)
    export.add_argument("--output", required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    journal = ReviewJournal(args.journal)
    try:
        if args.command == "add":
            digest = journal.add_original(
                args.item,
                _json_file(args.input),
                AuditMetadata(args.producer, args.produced_at, args.correlation_id),
            )
            _print({"item_id": args.item, "original_sha256": digest, "status": "added"})
        elif args.command == "decide":
            edited = _json_file(args.edited_output) if args.edited_output else None
            event_id = journal.decide(
                args.item,
                args.decision,
                reviewer=args.reviewer,
                reason=args.reason,
                edited_output=edited,
                decided_at=args.decided_at,
                decision_id=args.decision_id,
            )
            _print({"decision": args.decision, "decision_id": event_id, "item_id": args.item})
        elif args.command == "status":
            states = journal.load()
            unresolved = journal.unresolved_ids()
            _print(
                {
                    "export_ready": not unresolved,
                    "items": [
                        {
                            "decision": state.decision.value if state.decision else None,
                            "item_id": item_id,
                            "original_sha256": state.original_sha256,
                            "resolved": state.resolved,
                        }
                        for item_id, state in sorted(states.items())
                    ],
                    "unresolved": unresolved,
                }
            )
        else:
            summary = journal.export(args.output)
            _print({"output": args.output, **summary})
        return 0
    except ExportBlocked as exc:
        _error({"error": "export_blocked", "unresolved": list(exc.unresolved)})
        return 3
    except InvalidEvent as exc:
        _error({"error": "invalid_event", "message": str(exc)})
        return 2


def _print(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, sort_keys=True))


def _error(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, sort_keys=True), file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
