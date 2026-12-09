# A rejected fold answer is asked for again only from the cache

Human docs: docs/05_building_blocks/project_channels/README.md

**Date:** 2026-12-08
**Status:** Built (project channels); supersedes "One heavy call per delivery (2026-12-04)" of PROJECT_CHANNELS_RFC
§5.5 "Delta as built"
**Scope:** `src/agents/project_fold_agent.py` (the judge, the gate, the retry request),
`src/domain/project_fold_request.py` (`render_fold_correction`, `FoldAnswerFault`, `FoldAnswerCheck`,
`cached_input_share`, `violation_codes`), `src/infrastructure/agent_config.py` (`PROJECT_FOLD.max_parse_retries`,
`retry_min_cached_share`), `src/services/project_fold_task.py` (the check it hands over, the ops alert),
`src/composition/project_fold_setup.py`, `src/composition/user_agent_factory.py`, `src/composition/worker_setup.py`.

## Context

The fold is one heavy model call: the whole session read back on the session's model, the whole fold object written
out. Until now an answer that could not be applied (no fold object, a tool call, or one the checks refuse) was never
asked for again: a second request would re-read the whole session, and a redelivery would do so blind to what was
wrong. So every such answer ended the delivery `failed`, and the session kept growing until a later trigger folded.

But the fold is built to read its session from the provider's cache (the stored request frame, the history rendered
as Smart renders it, a request-local tail). When the first call read its input from cache, the same request with the
rejected answer and a correction appended reads that same cached prefix again: it re-pays only the cache read (about a
tenth of the input price on Claude) plus the fold's tail, not the session. When the first call missed the cache, a
retry would pay the whole session again at full price.

## Decision

Owner decision (2026-12-08): when the first fold call read at least 80% of its input from cache, a rejected answer is
asked for again, up to two times; otherwise there is no retry.

- **One judge.** The fold task builds `check` (`apply_fold` over the inputs it read before the call, the close's
  outcome applied as the task applies it) and passes it through `run_fold` to the agent. The agent rejects an answer
  that is a working-tool call, empty, not parseable as a fold object, or with violations from `check`. The task still
  runs its own check after the agent returns.
- **The gate, measured on the first call.** No retry when that call was re-served by the fallback provider
  (`rotation`: its cache is not this one), reported no usage or no input (`no_usage`), or read less than
  `retry_min_cached_share` (0.80) of its input from cache (`cache_miss`). The share is
  `cache_read / (prompt + cache_read + cache_creation)`: the usage legs never overlap. Later retries are not re-gated
  on the share: they read the same cache. The condition is code on measured usage, never prompt text.
- **Time.** Every retry starts only while the agent's own budget (`timeout_ms`, counted from the start of the fold)
  still holds one `call_timeout_s` (`no_time`): the task's dispatch deadline covers one agent budget, and a call cut by
  it would be a 503 and a redelivery that pays the whole session again.
- **The retry request.** The first request's messages unchanged (the same list, the same nonce), then the rejected
  answer's fold text as a model message (left out for a tool call or an empty answer) and a correction as a user
  message, both `request_local`; each further retry appends one more pair. The correction is keyed with the frame's
  key like the fold message and explains first (nothing was written, the files are as they were), then lists the
  problems in the untrusted wrapper (a check's detail quotes the answer and the files), then asks for the whole fold
  object again; its text has one opening per fault, so no sentence is false for the fault it reports. On Claude's wire
  the breakpoints stay on the owner messages the first call read; nothing a retry adds is written to the cache.
- **The fold's own texts never promise a retry.** The `OUTPUT_FORMAT_PROJECT_FOLD` token and the modules' `FOLD.md`
  say that a failed check writes nothing, that code may ask for the whole answer again but never promises to, and that
  without it the session waits for the next fold; so the first answer must be the best one. They name no condition:
  code holds it. A `full_response` holding a JSON value instead of text is a shape fault of the answer (`not_text`),
  shown back as code read it, never an error of the call (an error would be a 503 and a redelivery).
- **Failure and alert.** A refusal or exhausted retries fail the call `fold_invalid_output`, the detail naming the
  reason, the first call's cached share, the provider and model, and the last answer's faults by code (never their
  text). The task ends the delivery `failed` (200), as before, and posts one ops alert (`AlertSinkPort`, best effort)
  naming the user, the slug and that detail; it posts the same alert when its own check after the call refuses the
  answer. No other outcome alerts.

## Why 80%

A session's input is mostly the cached history; what is not cached is the frame's tail and the fold message. Below
that share the uncached part is no longer the small tail of one request: a large part of the session would be paid at
full price again, which is the cost the old rule refused. The threshold is a constant of the agent's config, not of the
prompt, so it can move without touching the model's text.

## Alternatives

- **No retry (the rule until now).** Every answer with one wrong field fails the whole fold; the session grows and the
  next trigger pays the full call again anyway, blind.
- **Retry always.** On a cache miss, a rotation to the fallback provider or an unmeasured call, a retry pays the whole
  session again with no reason to expect a better answer.
- **A two-stage fold** (a cheap call that only corrects the rejected object). It would need a second prompt and a
  second request shape that reads nothing from the session's cache, and a correction often needs the session itself.

## Consequences

- `FoldCallResult.calls` and `usage` count every call made, so the fold's billing and logs show the retries.
- Each rejected answer is logged at WARNING with the slug, the attempt, the faults by code, the reason and the share.
- Two user messages may follow each other (the fold message, then the correction after a tool call or an empty
  answer); no adapter merges or refuses them, and the Claude wire test pins the layout.
