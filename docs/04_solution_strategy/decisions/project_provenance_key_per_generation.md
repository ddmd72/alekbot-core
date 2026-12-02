# A project channel's provenance key is drawn once per session generation

Human docs: docs/05_building_blocks/project_channels/README.md

**Date:** 2026-12-02
**Status:** Built (project channels, phases A and B)
**Scope:** `src/domain/project.py` (`ProjectSessionState.generation_key`, `Project.current_key`, `RequestFrame`),
`src/adapters/firestore_project_store.py` (`commit_cut`), `src/agents/core/smart_response_agent.py` (the project turn's
key), `src/agents/project_fold_agent.py` (the fold's key and scrub). A delta to `docs/10_rfcs/SYSTEM_TURN_FINGERPRINT_RFC.md`.

## Context

The system-turn fingerprint (`SYSTEM_TURN_FINGERPRINT_RFC.md`) lets a model tell code-written text in the current user
message from anyone else's: the system prompt ends with a key, and every note code puts into the turn is wrapped with
it (`wrap_system`). Everywhere else the key is drawn per turn (`draw_turn_key`), so a key that leaks is useless by the
next turn.

A project channel needs the opposite property from its prompt. The session is never cut while the owner works, and the
whole history is sent every turn; the provider's cache can read that history across turns only if everything before it
is byte-identical. The key sits at the end of the system prompt, before the history. A key per turn would change the
system prompt every turn and make the provider write the whole history to its cache again on every turn: the cost
the project design exists to avoid.

## Decision

The key is drawn once per **session generation**, not per turn and not per project:
- at create (`Project.provenance_key`, generation 0's key), and again in every cut, inside `commit_cut`'s own
  transaction (`session.generation_key`); `Project.current_key` is the generation's key;
- Smart uses `current_key` as the turn key of every turn in the generation, so the end of the system prompt stays
  fixed until the next fold;
- the request frame stored after an owner turn records the generation and the key its system prompt carried; the fold
  keys its final message with the frame's key, never with the record's, because a cut may have rotated the record's
  key since that turn ran, and the model trusts only the key its system prompt names;
- the fold's parsed output is scrubbed of both the frame's key and the record's current one;
- the key is never written into a stored turn, the archive or the project block's files (anchors and notes are in
  memory only), never put in a repr (`repr=False`, and `turn_key` is out of `LLMRequest`'s repr), stripped from the
  user data export, and the frame that holds it inside a JSON string is left out of the export.

A new generation's prompt already changes at the cut (the state snapshot is new), so rotating the key at the cut costs
no cache at all.

## Alternatives rejected

- **A key per turn (the fingerprint RFC's rule).** Rewrites the cached history on every turn.
- **A key per project (the RFC's first revision).** Cache-neutral too, but a key that leaked once (into a request log,
  a telemetry row, a stored prompt) would stay valid for the life of the project, which can be years.
- **No key in project channels.** Code-written text in the turn note (reminders, facts, the tool-result note) would be
  indistinguishable from text the owner or a member typed; the provenance rule would have a hole exactly where other
  people can write.

## Residual risk

A key that leaks into stored text stays valid until the next cut: one generation at most, which a fold bounds to
about an hour of quiet or the size ceiling. The scrubbing that guards the per-turn key (replies, tool-call arguments)
guards this one too, and tool results are never keyed.

## Triggers to revisit

- A provider caches the system prompt apart from the history, so a per-turn key would no longer rewrite the history.
- Generations grow long enough (folds failing or switched off) that "one generation" stops being a short window.
- A key turns up in any stored text: then rotate it outside the cut as well.
