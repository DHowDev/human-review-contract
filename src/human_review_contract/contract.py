"""Dependency-free, append-only contract for human review decisions."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Iterable, Mapping

SCHEMA_VERSION = 1
_ITEM_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class InvalidEvent(ValueError):
    """Raised when an event or journal violates the contract."""


class ExportBlocked(RuntimeError):
    """Raised when an export is attempted with unresolved work."""

    def __init__(self, unresolved: Iterable[str]):
        self.unresolved = tuple(sorted(unresolved))
        super().__init__("export blocked; unresolved items: " + ", ".join(self.unresolved))


class Decision(str, Enum):
    ACCEPT = "accept"
    EDIT = "edit"
    REJECT = "reject"
    DEFER = "defer"

    @property
    def resolved(self) -> bool:
        return self is not Decision.DEFER


@dataclass(frozen=True)
class AuditMetadata:
    """Required audit context supplied by the producing system."""

    producer: str
    produced_at: str
    correlation_id: str

    def validated(self) -> "AuditMetadata":
        _nonempty("producer", self.producer)
        _timestamp("produced_at", self.produced_at)
        _nonempty("correlation_id", self.correlation_id)
        return self


@dataclass(frozen=True)
class ReviewState:
    """A reconstructed item. Returned JSON values are defensive copies."""

    item_id: str
    original_output: Any
    original_sha256: str
    metadata: AuditMetadata
    decision: Decision | None = None
    decision_id: str | None = None
    reviewer: str | None = None
    decided_at: str | None = None
    reason: str | None = None
    edited_output: Any = None

    @property
    def resolved(self) -> bool:
        return self.decision is not None and self.decision.resolved

    @property
    def effective_output(self) -> Any:
        if self.decision is Decision.EDIT:
            return copy.deepcopy(self.edited_output)
        if self.decision is Decision.ACCEPT:
            return copy.deepcopy(self.original_output)
        return None


class ReviewJournal:
    """Append and reconstruct review events from one JSONL journal."""

    def __init__(self, path: str | os.PathLike[str]):
        self.path = Path(path)

    def add_original(self, item_id: str, output: Any, metadata: AuditMetadata) -> str:
        """Record an immutable producer output and return its SHA-256 digest."""
        _item_id(item_id)
        metadata.validated()
        canonical = _canonical_json(output)
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        states = self.load()
        if item_id in states:
            raise InvalidEvent(f"original already exists for item {item_id!r}")
        event = {
            "schema_version": SCHEMA_VERSION,
            "event_type": "original",
            "item_id": item_id,
            "original_output": json.loads(canonical),
            "original_sha256": digest,
            "audit": {
                "producer": metadata.producer,
                "produced_at": metadata.produced_at,
                "correlation_id": metadata.correlation_id,
            },
        }
        self._append(event)
        return digest

    def decide(
        self,
        item_id: str,
        decision: Decision | str,
        *,
        reviewer: str,
        reason: str,
        edited_output: Any = None,
        decided_at: str | None = None,
        decision_id: str | None = None,
    ) -> str:
        """Append a decision. A later decision supersedes, but never erases, an earlier one."""
        _item_id(item_id)
        try:
            choice = Decision(decision)
        except ValueError as exc:
            raise InvalidEvent(f"unknown decision: {decision!r}") from exc
        _nonempty("reviewer", reviewer)
        _nonempty("reason", reason)
        at = decided_at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        _timestamp("decided_at", at)
        states = self.load()
        if item_id not in states:
            raise InvalidEvent(f"no original exists for item {item_id!r}")
        if choice is Decision.EDIT:
            if edited_output is None:
                raise InvalidEvent("edit requires edited_output")
            edited = json.loads(_canonical_json(edited_output))
        elif edited_output is not None:
            raise InvalidEvent(f"{choice.value} must not include edited_output")
        else:
            edited = None
        event_id = decision_id or str(uuid.uuid4())
        _nonempty("decision_id", event_id)
        if event_id in self._existing_decision_ids():
            raise InvalidEvent(f"duplicate decision_id {event_id!r}")
        event = {
            "schema_version": SCHEMA_VERSION,
            "event_type": "decision",
            "decision_id": event_id,
            "item_id": item_id,
            "original_sha256": states[item_id].original_sha256,
            "decision": choice.value,
            "reviewer": reviewer,
            "decided_at": at,
            "reason": reason,
        }
        if choice is Decision.EDIT:
            event["edited_output"] = edited
        self._append(event)
        return event_id

    def load(self) -> dict[str, ReviewState]:
        """Validate and replay the journal into current state."""
        if not self.path.exists():
            return {}
        states: dict[str, ReviewState] = {}
        decision_ids: set[str] = set()
        with self.path.open("r", encoding="utf-8") as handle:
            for line_number, raw in enumerate(handle, 1):
                if not raw.strip():
                    raise InvalidEvent(f"line {line_number}: blank lines are not allowed")
                try:
                    event = json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise InvalidEvent(f"line {line_number}: invalid JSON: {exc.msg}") from exc
                try:
                    self._apply(states, decision_ids, event)
                except (InvalidEvent, TypeError, KeyError) as exc:
                    raise InvalidEvent(f"line {line_number}: {exc}") from exc
        return {key: _copy_state(value) for key, value in states.items()}

    def _existing_decision_ids(self) -> set[str]:
        if not self.path.exists():
            return set()
        identifiers: set[str] = set()
        with self.path.open("r", encoding="utf-8") as handle:
            for raw in handle:
                event = json.loads(raw)
                if event.get("event_type") == "decision":
                    identifiers.add(event["decision_id"])
        return identifiers

    def unresolved_ids(self) -> list[str]:
        return sorted(item_id for item_id, state in self.load().items() if not state.resolved)

    def export(self, destination: str | os.PathLike[str]) -> dict[str, int]:
        """Atomically export effective accepted/edited outputs if all items are resolved."""
        states = self.load()
        unresolved = [item_id for item_id, state in states.items() if not state.resolved]
        if unresolved:
            raise ExportBlocked(unresolved)
        records = []
        rejected = 0
        edited = 0
        accepted = 0
        for item_id in sorted(states):
            state = states[item_id]
            if state.decision is Decision.REJECT:
                rejected += 1
                continue
            edited += int(state.decision is Decision.EDIT)
            accepted += int(state.decision is Decision.ACCEPT)
            assert state.decision is not None
            records.append(
                {
                    "item_id": item_id,
                    "output": state.effective_output,
                    "review": {
                        "decision": state.decision.value,
                        "decision_id": state.decision_id,
                        "reviewer": state.reviewer,
                        "decided_at": state.decided_at,
                        "reason": state.reason,
                        "original_sha256": state.original_sha256,
                    },
                }
            )
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + f".{uuid.uuid4().hex}.tmp")
        try:
            with temporary.open("x", encoding="utf-8", newline="\n") as handle:
                for record in records:
                    handle.write(_canonical_json(record) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
        return {"exported": len(records), "accepted": accepted, "edited": edited, "rejected": rejected}

    def _append(self, event: Mapping[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = _canonical_json(event) + "\n"
        flags = os.O_APPEND | os.O_CREAT | os.O_WRONLY
        descriptor = os.open(self.path, flags, 0o600)
        try:
            remaining = line.encode("utf-8")
            while remaining:
                written = os.write(descriptor, remaining)
                if written <= 0:
                    raise OSError("journal append made no progress")
                remaining = remaining[written:]
            os.fsync(descriptor)
        finally:
            os.close(descriptor)

    @staticmethod
    def _apply(
        states: dict[str, ReviewState], decision_ids: set[str], event: Any
    ) -> None:
        if not isinstance(event, dict):
            raise InvalidEvent("event must be a JSON object")
        if event.get("schema_version") != SCHEMA_VERSION:
            raise InvalidEvent("unsupported schema_version")
        kind = event.get("event_type")
        item_id_value = event.get("item_id")
        _item_id(item_id_value)
        assert isinstance(item_id_value, str)
        item_id = item_id_value
        if kind == "original":
            required = {
                "schema_version", "event_type", "item_id", "original_output",
                "original_sha256", "audit",
            }
            _exact_keys(event, required)
            if item_id in states:
                raise InvalidEvent(f"duplicate original for {item_id!r}")
            canonical = _canonical_json(event["original_output"])
            digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
            if event["original_sha256"] != digest:
                raise InvalidEvent("original_sha256 does not match original_output")
            audit = event["audit"]
            if not isinstance(audit, dict):
                raise InvalidEvent("audit must be an object")
            _exact_keys(audit, {"producer", "produced_at", "correlation_id"})
            metadata = AuditMetadata(**audit).validated()
            states[item_id] = ReviewState(
                item_id=item_id,
                original_output=json.loads(canonical),
                original_sha256=digest,
                metadata=metadata,
            )
            return
        if kind != "decision":
            raise InvalidEvent(f"unknown event_type: {kind!r}")
        if item_id not in states:
            raise InvalidEvent(f"decision precedes original for {item_id!r}")
        base = {
            "schema_version", "event_type", "decision_id", "item_id",
            "original_sha256", "decision", "reviewer", "decided_at", "reason",
        }
        try:
            choice = Decision(event["decision"])
        except ValueError as exc:
            raise InvalidEvent(f"unknown decision: {event.get('decision')!r}") from exc
        expected = base | ({"edited_output"} if choice is Decision.EDIT else set())
        _exact_keys(event, expected)
        event_id = event["decision_id"]
        _nonempty("decision_id", event_id)
        if event_id in decision_ids:
            raise InvalidEvent(f"duplicate decision_id {event_id!r}")
        decision_ids.add(event_id)
        current = states[item_id]
        if event["original_sha256"] != current.original_sha256:
            raise InvalidEvent("decision is not bound to this original output")
        _nonempty("reviewer", event["reviewer"])
        _nonempty("reason", event["reason"])
        _timestamp("decided_at", event["decided_at"])
        edited = None
        if choice is Decision.EDIT:
            edited = json.loads(_canonical_json(event["edited_output"]))
        states[item_id] = ReviewState(
            item_id=current.item_id,
            original_output=copy.deepcopy(current.original_output),
            original_sha256=current.original_sha256,
            metadata=current.metadata,
            decision=choice,
            decision_id=event_id,
            reviewer=event["reviewer"],
            decided_at=event["decided_at"],
            reason=event["reason"],
            edited_output=edited,
        )


def _copy_state(state: ReviewState) -> ReviewState:
    return ReviewState(
        item_id=state.item_id,
        original_output=copy.deepcopy(state.original_output),
        original_sha256=state.original_sha256,
        metadata=state.metadata,
        decision=state.decision,
        decision_id=state.decision_id,
        reviewer=state.reviewer,
        decided_at=state.decided_at,
        reason=state.reason,
        edited_output=copy.deepcopy(state.edited_output),
    )


def _canonical_json(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise InvalidEvent(f"value is not portable JSON: {exc}") from exc


def _exact_keys(value: Mapping[str, Any], expected: set[str]) -> None:
    actual = set(value)
    if actual != expected:
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        raise InvalidEvent(f"event keys differ; missing={missing}, extra={extra}")


def _item_id(value: Any) -> None:
    if not isinstance(value, str) or not _ITEM_ID.fullmatch(value):
        raise InvalidEvent("item_id must match [A-Za-z0-9][A-Za-z0-9._-]{0,127}")


def _nonempty(name: str, value: Any) -> None:
    if not isinstance(value, str) or not value.strip():
        raise InvalidEvent(f"{name} must be a non-empty string")


def _timestamp(name: str, value: Any) -> None:
    _nonempty(name, value)
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise InvalidEvent(f"{name} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise InvalidEvent(f"{name} must include a timezone")
