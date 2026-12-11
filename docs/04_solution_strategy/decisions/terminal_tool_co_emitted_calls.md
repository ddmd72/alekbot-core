# A terminal tool may arrive alongside real work — dispatch it, then return

**Date:** 2026-08-17
**Status:** Accepted
**Scope:** `src/infrastructure/delegation_engine.py` (terminal-tool branch)

**Update 2026-12-11:** a refused sibling now holds Smart's reply back for one repair round, and the siblings of a
returned terminal round reach the turn's tool activity (§ The repair round); the wrap-up dispatches the calls sent
beside its answer instead of dropping them (§ The wrap-up keeps its calls).

**Update 2026-10-23:** the mechanism now also runs on Claude (a string `deliver_response` for schema + client-tool requests, `claude_deliver_response_string_tool.md`). A SYNC sibling co-emitted with the terminal call is logged as `terminal_sync_sibling`; behaviour is unchanged.

## Context

`DelegationEngine.execute()` terminates when the model calls `terminal_tool` (Smart passes
`deliver_response`). The check sat *before* tool execution and returned immediately, discarding
every other tool call in the same batch.

That was harmless while no adapter declared the tool — the state
`IMPLEMENTATION_ROADMAP.md` TD-3 recorded as "dead machinery, prefer deleting it". It stopped being
true on **2026-08-15**: constrained JSON output and function calling compete on xAI (measured 15/15
turns delegating without a text format vs 9/15 with one), so `GrokAdapter` moves the answer off the
text channel and onto a synthesized `deliver_response` function whose parameters are
`_RESPONSE_SCHEMA`. Smart's reply on Grok now arrives *only* through this branch.

Two days later the branch dropped real work. The 2026-08-17 morning briefing
(trace `01a00e52…`, 06:05–06:12 UTC) ran five Smart turns, composed a full Ukrainian newspaper, and
on turn 5 emitted **two** tool calls:

```
tool_calls=[('delegate_to_specialist', …-58), ('deliver_response', …-59)]
→ terminal tool 'deliver_response' received
→ done (328 chars)
```

The engine returned on the terminal call. `create_html_page` was never dispatched — zero
HtmlPageGenerator spans that day, no Cloud Task enqueued, no page. The user got the chat message
promising a digest and nothing else. (The same briefing had succeeded on 08-16: grok-4.6, 203s.)

The model was not malfunctioning. The daily-review / briefing protocol asks for exactly two things —
an HTML report *and* a short chat message — so co-emission is the natural encoding of that
instruction, and it will recur.

## Decision

When the terminal tool is present, dispatch every co-emitted non-terminal call **before** returning,
fold its `delivery_items` / `history_context` / `structured_data` into the result, then return the
terminal answer.

No result is fed back to the model: it has already written its reply. Siblings are dispatched
anyway because the model *committed* to them — an async generation hop must reach its queue, and a
`save_to_memory` / `delete_file` must actually happen. Dropping those is data loss, not an
optimisation.

Siblings are filtered by **name**, not identity, so a duplicate `deliver_response` is discarded
rather than dispatched as an empty-intent delegation.

## Alternatives considered

- **Ignore the terminal tool when siblings are present; execute everything and let the model deliver
  on the next turn.** Most faithful — the model would see the results. Rejected: it buys nothing
  here (the answer is already written), costs a full extra Smart turn (15–60s on grok-4.6, since
  turns measured 5.5/52.3/63.2s), and risks looping to `max_turns` against a model that co-emits by
  habit.
- **Dispatch only `ExecutionMode.ASYNC` siblings, drop SYNC ones as wasted.** Avoids paying for a
  sync result nobody reads. Rejected: it puts registry/mode knowledge in the engine for a rare
  shape, and it silently drops `save_to_memory`-class actions the model committed to. The accepted
  cost is that a co-emitted SYNC call is paid for and its text unread.
- **Delete the machinery per TD-3.** Would have removed Smart's only reply path on Grok.

## Consequences

- A co-emitted SYNC specialist runs and its text result is discarded. Accepted; rare shape.
- TD-3 is closed as **invalid**, with an explicit do-not-delete warning. "Unreachable" was a claim
  about the adapter set of the day, not about the engine — a new provider revived the branch without
  touching the engine.
- `_accumulate_tool_metadata` was extracted so the normal path and the terminal path fold
  tool-result metadata through one implementation and cannot drift.
- Tests: `tests/unit/infrastructure/test_delegation_engine_terminal_siblings.py` (7 cases; 5 fail
  without the fix). Docs corrected in root `CLAUDE.md`, `src/agents/CLAUDE.md`,
  `src/adapters/CLAUDE.md`, `IMPLEMENTATION_ROADMAP.md`.

## The repair round (2026-12-11)

**Context.** In a Learning project the tutor sends its records (`learner_record`) beside the reply, in one response,
so the learner waits for one model round, not one per record. On Claude and Grok the reply is a real tool call
(`deliver_response`: Claude's string tool on schema + client tools, Grok's synthesized function), so the records
arrive as siblings of the terminal call; OpenAI and Gemini answer in native text and never reach this branch (their
adapters declare no `deliver_response`). Under the decision above a refused record was dispatched, its refusal never
read, and the reply that spoke of it went out: the record was lost and nobody knew.

**Decision.** When the caller passes `repair_refused_siblings=True` (Smart alone) and any sibling result is `failed`,
the engine does not return. It appends the round to history as a normal tool turn (`build_tool_turn`): every sibling's
real result, and for the terminal call a `Tool note:` that the reply was not sent because a call of the same round was
refused, to fix what the results say and send the reply again. The loop continues. One repair round per run: a second
refused sibling returns the reply as before. The engine never re-runs a sibling that succeeded; the note tells the
model the done calls are done. The wrap-up call has no budget for a repair round (§ The wrap-up keeps its calls).

**Why opt-in.** The drive specialist ends on its own terminal tool (`report`) on every provider, and its commission is
built from the tool record, not from the model's report; holding its report back would change a flow that has no such
need. Quick, the fallback, stays as it was.

**The turn's record.** A returned terminal round's siblings and their results travel in `DelegationResult.terminal_round`
(a model message carrying only the siblings and the tool results answering it), never in `messages`. Smart renders
the project turn's `tool_activity` from `messages` plus that round, so a refused write is visible in the stored turn.
`messages` stay what the model read: the native items (OpenAI only) and every replayed history are unchanged, and no
earlier part of the session changes. A repair round is already in `messages`, the held reply's call and note included.

## The wrap-up keeps its calls (2026-12-11)

**Context.** The wrap-up call (the turn clock's reserve, or the last allowed round) took the answer it gave and
dispatched nothing (plan delta D3 of the long-running turns): calls emitted beside its terminal call, or beside a text
answer, were logged and dropped. A tutor's records sent with the final reply were lost with them.

**Decision.** The wrap-up dispatches the calls sent beside its answer exactly as the terminal branch dispatches its
siblings (`_execute_tool_calls`, temp files noted, a local tool's history body dropped, async dispatches and metadata
folded), with no repair round: there is no budget left for one, so a refused call is only recorded. The calls and their
results travel in `terminal_round`, so the project turn's tool activity shows them. A text answer with calls beside it
gets the same dispatch: on OpenAI and Gemini the reply is text, so that is where a record sent with the final reply
sits. A wrap-up with neither an answer nor a terminal call still dispatches nothing and fails, as before.

**Accepted cost.** The dispatch is not bounded by the clock (as the terminal branch is not): a slow SYNC specialist
sent beside a wrap-up answer delays the reply past the budget, and its result is not read. A record write is fast;
a slow sibling on the wrap-up is the rare shape.

## Not addressed here

The same morning, Smart timed out on an interactive question (trace `01a00eb17f…`, 07:48–07:53).
That was **not** this defect and not a budget defect. The cause turned out to be a standing
directive misfiring, not a perception or latency failure — see
`decisions/directive_applicability_gate.md`. The circuit breaker and the Quick fallback degraded as
designed.

An earlier revision of this section attributed the timeout to grok-4.6 "going looking for breakwater
geometry instead of asking Maps for `compute_routes`". That description was accurate but its
implication was wrong: it reads as though the model lacked a scale reference. It had one and had
already read it correctly.
