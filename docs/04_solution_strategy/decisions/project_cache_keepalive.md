# A project's prompt cache is kept alive by pings for two hours after an owner turn

Human docs: docs/05_building_blocks/project_channels/README.md

**Date:** 2026-12-03
**Status:** Built (project channels; kill switch `PROJECT_CACHE_KEEPALIVE`)
**Scope:** `src/domain/project_keepalive.py`, `src/services/project_keepalive_scheduler.py`,
`src/services/project_keepalive_task.py`, `src/agents/project_keepalive_agent.py`, `LLMPort.cache_keepalive_s` and
`LLMRequest.prefill_only` (Claude and OpenAI adapters), `RequestFrame.keepalive_s`.

## Context

A project turn reads its history from the provider's prompt cache and writes only its new tail (PROJECT_CHANNELS_RFC
§5.3, §5.4). After a pause longer than the cache's lifetime the next turn writes the whole prefix again: system, tools
and the history, 30 to 60 thousand tokens in a working session. A request that reads the cached prefix starts its
lifetime again:
- Claude: the `long` lifetime puts `ttl: "1h"` on every breakpoint; a cache hit refreshes the entry.
- OpenAI GPT-5.6+: a prefix lives 30 minutes and a read extends it. Probe on gpt-6.1-sol (2026-12-03): a prefix read at
  25, 50 and 75 minutes was still read whole at 75; one left unread was gone by 50. The guide says the same
  (https://developers.openai.com/api/docs/guides/prompt-caching, "Cache lifetime").

Owner decision (2026-12-03): keep the cache alive for two hours after the last owner turn, "2 hours of pause covers 99
percent of the cases", and the first saved rewrite pays for about ten such chains.

## Decision

- After an answered owner turn whose request frame was stored, one Cloud Task `project_keepalive` is enqueued at the
  provider's interval (`LLMPort.cache_keepalive_s`, carried by the frame): Claude 55 minutes (one hour less a margin
  for queue delay and the read itself), OpenAI 25 minutes, no ping for Gemini, Grok, older OpenAI models (24-hour
  retention) or five-minute entries. After a ping that read the cache, the next one at the same interval while it
  falls before the deadline: the owner turn's time plus two hours.
- The ping re-sends the stored frame (system, tools, schema, model, thinking effort, key) and the history up to and
  including the last owner message's own words, rendered as Smart renders it, with the turn anchor as a turn-local part
  and no turn note. That is exactly what the next turn's previous-user breakpoint reads; a test compares the ping with
  the next turn byte for byte, as the model request and on both wires. The ping writes nothing the next turn needs
  except, on Claude, the anchor's small block.
- The thinking setting is the turn's: on Claude a change of thinking or effort invalidates the cached messages. Output
  is cut instead: Claude `max_tokens` 1 on the adapter's ordinary streamed path (`max_tokens` 0, the API's pre-warm
  form, is refused with `stream` and would need a second SDK call site); OpenAI `max_output_tokens` 16, its minimum,
  with the turn's reasoning effort (whether reasoning is part of the prefix is not documented; equal is safe). No failover to another model or provider: their caches are not this one.
- Skipped, with one INFO line: the switch off, past the deadline, the user inactive, the project gone, closed or
  unbound, a cut since (new generation), a later owner turn stored or under way, a running long turn (the next turn's
  tools carry `cancel_long_turn`), a frame that is not this turn's or whose model is no longer the project's. A ping
  that failed or read no more than it wrote ends the chain, so a systematic mismatch costs one write, not one per ping.
- Its own agent type (`project_keepalive`): billed to the account, recorded in `prompt_content` under that type, never
  stored in the session, delivered or consolidated.

## Probe of the ping (2026-12-03, live, $0.08 in all)

A turn of the project layout (about 7 400 prefix tokens of invented filler, thinking adaptive at effort high) wrote the
cache; the ping then sent the same frame and history up to the owner's own words. Claude Opus 5.5, streamed with
`max_tokens` 1: accepted, read 7 154 (the prefix through the own words), wrote 221 (the anchor's block, once per
chain), 1 output token, $0.0032. The same ping as `max_tokens` 0 through a non-streamed call read the same prefix and
was chosen against only because it needs a second SDK call site. OpenAI gpt-6.1-sol, `max_output_tokens` 16 at the
turn's effort: read 4 422 of 4 425, wrote nothing new, $0.0006.

## Cost

A 40 000-token prefix. Claude Opus 5.5 ($4 per million input): a ping reads at 0.05, $0.008; a rewrite with the
one-hour TTL writes at 2x, $0.32. OpenAI gpt-6.1-sol ($2): a ping $0.004; a rewrite at 1.25x, $0.10. A full chain is
two Claude pings or four OpenAI pings, $0.016 either way, so one saved rewrite pays for six (OpenAI) to twenty
(Claude) chains.

## The idle fold limits it

The idle fold is enqueued after the same owner turn at `PROJECT_FOLD_IDLE_S` (55 minutes by default) and its cut starts
a new generation; the turn after a cut writes a new prefix whatever was kept warm, and every later ping is skipped
(`stale_generation`). With the default knobs the keep-alive therefore serves OpenAI pauses of 30 to 55 minutes and adds
nothing for Claude (its one-hour entry already covers the 55 minutes; its first ping lands with the fold). The two-hour
span pays off only if the idle delay is raised past it, which is the owner's call (the fold reads the same cache, so a
later fold stays warm too); the keep-alive is built so that no other change is needed then.

## Alternatives

- **OpenAI's 12-hour retention.** Every write at 2.5x instead of 1.25x (the figure PROJECT_CHANNELS_RFC §5.4 records;
  the owner's note said 2x, not re-checked here), on every turn's new tail and not only after a pause: a session of short turns pays more than the
  pings it would avoid, and a 12-hour entry outlives the session it serves. Claude has no longer TTL than one hour.
- **Doing nothing.** Every pause over the lifetime costs a full rewrite: $0.10 (OpenAI) to $0.32 (Claude) per pause.
- **Rebuilding the prompt for the ping through Smart.** It would differ from the stored frame only where the cache could
  not be read anyway, and then it would write the whole prefix at 2x; the frame is what the fold resends too.
