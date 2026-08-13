# Case study: a resumable review queue

## Scenario

A fictional local text classifier emits two synthetic JSON objects. Its output
is useful as a draft, but no result may leave the review boundary without an
explicit human disposition.

This repository models that boundary without embedding classifier logic. The
producer supplies an item ID, JSON output, producer timestamp, producer name,
and correlation ID. The journal computes the original digest itself.

## Walkthrough

`examples/run_example.sh` performs this sequence:

1. append originals `alpha` and `beta`;
2. accept `alpha` after inspection;
3. defer `beta` to demonstrate unresolved work;
4. attempt export and require exit code `3` with no output file;
5. start a new CLI invocation (replay/resume is implicit);
6. supersede the defer event with an edit decision;
7. reconstruct status and export the effective outputs.

The final journal has five events: two originals and three decisions. The export
has two records: the accepted original for `alpha`, and the edited value for
`beta`. The original `beta` content remains in the journal and its digest remains
attached to the edit decision.

## Why append decisions instead of updating rows?

History is part of the contract. A defer followed by an edit tells reviewers
that work paused and later resumed. Replacing one mutable status would lose that
sequence. JSONL also makes the persistence model inspectable and easy to replay.

## Why gate the complete export?

A partial export can look complete to a downstream consumer. The package instead
fails before writing when any item is undecided or deferred. Rejected items are
resolved but intentionally omitted. The returned summary keeps their count
visible.

## What this proves

- explicit `accept`, `edit`, `reject`, and `defer` semantics;
- immutable canonical original values with digest verification;
- audit context and decision reasons;
- process-independent resumability through deterministic replay;
- a resolved/unresolved export gate;
- dependency-free JSONL persistence and atomic export replacement.

## What this does not prove

This is not a production identity, authorization, locking, signature, retention,
or non-repudiation system. It is a minimal contract that those controls can wrap.
All examples are fictional and synthetic.
