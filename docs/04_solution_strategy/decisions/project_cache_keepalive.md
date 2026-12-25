# A project's prompt cache is kept alive by pings for two hours after an owner turn

Human docs: docs/05_building_blocks/project_channels/README.md

**Date:** 2026-12-03
**Status:** Built (project channels; kill switch `PROJECT_CACHE_KEEPALIVE`). Extended 2026-12-25 to background turns the
talk may go on from: `project_cache_follows_the_talk.md`
**Scope:** `src/domain/project_keepalive.py`, `src/domain/project_cache_schedule.py`,
`src/services/project_keepalive_scheduler.py`, `src/services/project_fold_scheduler.py` (the idle delay),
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
  retention) or five-minute entries. After a ping that read the cache, the next one at the same interval while the
  turn's cache schedule holds one more (§ One rule for the pings and the fold); the owner turn's time plus two hours
  is a backstop deadline.
- The ping re-sends the stored frame (system, tools, schema, model, thinking effort, key) and the history up to and
  including the last owner message's own words, rendered as Smart renders it, with the turn anchor as a turn-local part
  when that turn sent one (`RequestFrame.turn_anchor`: a turn the playbook pilot runs sends none, and OpenAI and Grok
  lift the anchor into the leading developer item, so an anchor the turn did not send makes the ping read nothing)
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
one Claude ping ($0.008) or four OpenAI pings ($0.016), so one saved rewrite pays for six (OpenAI) to forty
(Claude) chains.

## One rule for the pings and the fold

The idle fold is enqueued after the same owner turn and resends the turn's stored frame, so it reads the cache the
pings keep warm; its cut starts a new generation, and every later ping is skipped (`stale_generation`). At the first
55-minute default the fold ended every chain before it paid off, so it moved to a fixed 2 h 05 min (7500 s), past the
chain's two hours. That made two numbers that drifted: Claude's second ping at 1 h 50 kept the cache to 2 h 50 while
the fold had already run at 2 h 05, a ping paid for nothing; OpenAI's fold at 2 h 05 had five minutes before the cache
cooled at 2 h 10. Owner decision (2026-12-03, «зачем ему 2.50 кэш держать… платим за лишний пинг»): one rule computes
both, and the fold runs about ten minutes before the last ping's cache cools.

The rule (`src/domain/project_cache_schedule.py::project_cache_schedule`; times from the owner turn, window W = 2 h,
margin M = 10 min, the provider's cache lifetime TTL and ping interval I = TTL − 5 min):
- the turn's own read leaves the cache warm to e = TTL;
- while e < W − M (1 h 50), a ping goes at the last read + I, and being a read moves e to that ping + TTL;
- the idle fold runs at e − M.

| Provider | TTL / I | Pings | Warm to | Idle fold | Keep-alive off: fold |
|---|---|---|---|---|---|
| Claude (`long`) | 60 / 55 min | 0:55 | 1:55 | 1:45 | 0:50 |
| OpenAI GPT-5.6+ | 30 / 25 min | 0:25, 0:50, 1:15, 1:40 | 2:10 | 2:00 | 0:20 |
| Without a keep-alive interval (Gemini, Grok, older OpenAI, five-minute entries) or no stored frame | — | none | — | 7500 s | 7500 s |

The chain's next ping (`KeepalivePing.has_next`) and the fold's delay (`ProjectFoldScheduler.idle_delay_s`) both call
it, so they cannot drift apart again. The lifetime is read back from the adapter's interval (`cache_ttl_s`: I + 5
min); the adapters build their interval as the lifetime less that lead (`PING_LEAD_S`), so the relation holds by
construction. The fold's delay is chosen when the owner turn schedules it, from the frame the handler just stored
for that turn (the frame the keep-alive starts from) and the kill switch read then; a frame without a generation
starts no chain and counts as keep-alive off. `PROJECT_FOLD_IDLE_S`, when set, overrides the delay for every provider:
a manual lever (a value below the schedule's cuts the chain at the fold; one above it reads a cold cache). The
two-hour `CHAIN_SPAN` deadline stays as a backstop on the chain.

## Alternatives

- **OpenAI's 12-hour retention.** Every write at 2.5x instead of 1.25x (the figure PROJECT_CHANNELS_RFC §5.4 records;
  the owner's note said 2x, not re-checked here), on every turn's new tail and not only after a pause: a session of short turns pays more than the
  pings it would avoid, and a 12-hour entry outlives the session it serves. Claude has no longer TTL than one hour.
- **Doing nothing.** Every pause over the lifetime costs a full rewrite: $0.10 (OpenAI) to $0.32 (Claude) per pause.
- **Rebuilding the prompt for the ping through Smart.** It would differ from the stored frame only where the cache could
  not be read anyway, and then it would write the whole prefix at 2x; the frame is what the fold resends too.
