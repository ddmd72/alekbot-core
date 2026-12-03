# Decision: the chat history window is a SYSTEM setting, the whole session by default

**Status:** Accepted (owner decision, 2026-12-03).
Human docs: docs/05_building_blocks/conversation_sessions/README.md

## Decision

Smart and Quick send the session's messages with each ordinary turn through one SYSTEM-only setting,
`chat_history_window` (memory and context group of `src/domain/setting_registry.py`). Unset, its built-in, means no cut
by count: the whole session. A value N sends the last N. The tiering of older model turns into their summaries
(`history_recent_full_turns`) and the project window are unchanged. The consolidation threshold and batch size stay as
they are: the session is cut at the threshold, so it bounds the history the chat sees. Why: with a fixed window of 30
and a batch cut only past 70 messages, messages 31 to 70 were neither in the prompt nor in memory; now the only gap is
the minutes between a batch being queued and its facts being written.

## Rejected alternatives

- **Keep the fixed window of 30.** It leaves the blind zone in every channel that has passed 30 messages.
- **Raise the consolidation threshold and batch size to 100 and 70.** As long as the chat reads a fixed count below the
  threshold, messages between that count and the threshold stay out of both; a higher threshold only delays every fact
  by more messages.

## Revisit when

The prompt size or latency of ordinary turns grows enough to matter: then set a count at the SYSTEM level, or lower the
consolidation threshold, rather than reintroduce a constant in code.
