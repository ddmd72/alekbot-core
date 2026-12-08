# RFC: Native turn history — a project turn stored and replayed in its provider's own form

**Status:** Draft rev 2 (2026-12-08), stage: spec. Not built. The owner answered the first revision's questions on
2026-12-08 (§13); one choice is left to a measurement (S0, §11.1).
**Supersedes:** `PROJECT_CHANNELS_RFC.md` §5.2 "Tool activity as text" for owner turns on a model that has a
turn-scoped channel (§3.4). The text form stays the stored record every reader but the replay reads, and stays the
replayed form everywhere else.
**Related:** `PROJECT_CHANNELS_RFC.md` (§5.2 storage, §5.3 the prompt layout, §5.4 the cache, §5.5 the fold),
`docs/05_building_blocks/project_channels/ENGINEERING.md` (cited as ENG §n), `SYSTEM_TURN_FINGERPRINT_RFC.md` (the
provenance key), `decisions/project_prefix_frozen_per_generation.md` (one prefix per generation),
`decisions/transcript_integrity_one_provider.md`, `decisions/cross_provider_execution_retry.md`,
`decisions/claude_deliver_response_string_tool.md`, `decisions/project_cache_keepalive.md`,
`docs/how_to/ADAPTER_WIRE_TESTING.md`, `src/adapters/CLAUDE.md` ("GPT-6.2+ puts top-level `instructions` after
`input`").
`decisions/` = `docs/04_solution_strategy/decisions/`. Line numbers are as of `main` 3edcba654. Provider rules are
quoted from the providers' documentation as read on 2026-12-08; each carries its URL. Examples use the invented
"Dry garden shed" project (a Goal: the roof felted before the rain, 10 m² of roofing felt, two roofer quotes, 240 EUR
with a slot on 9 Dec and 310 EUR on 14 Dec, rain forecast Saturday to Monday, Robin offering to help).

## 1. Problem

A project turn is stored as text and replayed as text, while the run that produced it sent native tool blocks.
`turns_to_history` (`src/domain/project.py:585-603`) gives each past owner turn one user message (the owner's words)
and one model message whose text is `prompt_text`, which `build_turn_prompt_text`
(`src/domain/project_tool_activity.py:60-63`) renders from the turn's tool activity as `Tool call: …` / `Tool result: …`
lines (`render_tool_activity`, same file :45-57; stored by `ProjectSessionService.append_owner_turn`,
`src/services/project_session_service.py:116-133`). During the run itself the engine sends the provider's native
blocks (`build_tool_turn`, `src/domain/llm.py:383-428`; the model message keeps the SDK object in `raw_content`).

So turn K+1 does not send what turn K sent. The provider's prefix cache matches turn K+1 only up to the owner's words
of turn K; everything after them (turn K's reasoning, calls, tool results and answer) is processed again, in a
different form, on every later turn's first call.

**Seen on the first GPT-6.2 Sol project turns (the project default since 2026-12-08).** Each turn's first call read
the cache exactly up to the end of the previous turn's owner words and stopped where that turn's first turn-local part
(there, the awaiting-answers list) had sat; the previous turn's whole tail was then paid uncached. The calls inside a
run read everything before them, because within a run the turn-local parts stay where they were sent. The loss is the
whole previous tail, on every turn.

**Measured (PoC, 2026-12-07, $0.53, synthetic data).** A two-turn project run through the repo's real adapters: a
system prompt of about 6k tokens, turn 1 reads two notes of about 1.5k tokens each through a tool, turn 2 asks a
follow-up. Turn 2's first call, the history replayed as text against the same history replayed natively:

| Provider, model | Text replay | Native replay |
|---|---|---|
| Claude `claude-sonnet-5-5`, thinking high | 10.5k read, 4.7k written (1 h), input cost $0.0197 | 15.4k read, 0.6k written, input cost $0.0039 |
| OpenAI `gpt-6-luna` / `gpt-6.1-sol` | 6.7k read | 9.6k / 9.4k read |
| Gemini `gemini-3.8-flash` | 0 to 7.0k read | 9.5k to 9.7k read (implicit caching, opportunistic) |

The gap grows with the size of a turn's tool results. Two findings shaped this design:
- **Native replay holds only if every byte the run sent comes back.** A variant that stored the user message cut back
  to the owner's words, while the live message had carried turn-local parts after them, read no more than the text
  form (Claude 10.5k, Gemini 7.3k), and on Claude every thinking block of the turn failed its prefix check
  (`input_transformations`: `thinking_mismatch_allowed`, reason `prefix_binding_mismatch`). Today every project turn is
  exactly that case: the turn-local parts (`MessagePart.turn_local`, `src/domain/llm.py:198-202`) are never stored.
- **Dropping reasoning breaks the prefix.** Replaying the native turn without its thinking (Claude, three thinking
  blocks) read 10.7k; OpenAI without its reasoning items read 6.7k, and with the items' ids kept it was refused with a
  400 ("function_call … provided without its required 'reasoning' item").

Storage: the native tail of a turn was 1.6× (Claude) to 2.3× (OpenAI) the size of the text form; a JSON round trip of
the stored form was equal to what was sent on all three providers, and replaying the round-tripped JSON read the cache.

## 2. Owner decisions (2026-12-07 and 2026-12-08, binding)

1. **Each turn's history is stored in each provider's native form, strictly as the provider's documentation
   recommends.**
2. **A switch of provider or model runs the fold first.** The fold cuts the session, so a provider never reads another
   provider's blocks. A switch is rare.
3. **Automatic provider rotation on an error, mid-turn, falls back to today's text rendering for that one request.**
4. **Option B.** Every piece of turn-local content goes through the provider's documented per-turn channel and is never
   stored inside the turn's messages. Turn-local content is the anchor, the behaviour hints, the awaiting-answers part,
   turn events, engine notes and the hints in a tool result's `guidance` field. History holds only the owner's words,
   the calls, the tool results without hints, and the answers. This keeps the owner's rule that cards are not stored.
   **Why the channel, beyond the cache:** turn context written by code belongs in the role the provider gives to the
   developer's instructions (a turn-scoped `role: "system"` message on Claude, developer-level `instructions` on
   OpenAI), not inside the owner's user message. The model then knows by role what is the owner's words and what is
   guidance from the system, instead of relying on a heading or a key inside the user's text.
5. **Native history applies where the model has a turn-scoped channel, and nowhere else** (2026-12-08): Claude, and
   OpenAI models that place `instructions` after `input` (GPT-6.2+). Gemini and every other OpenAI model stay on text.
   The rule is an adapter capability, never a model name outside the adapter.
6. **Claude's cleared system messages are stored only inside the native record, unkeyed** (2026-12-08, Q1 (a)); they
   never render again.
7. **Files inside tool results are kept in the native record** (2026-12-08, Q4 (a)).
8. **What each call's turn context carries is measured, not chosen** (2026-12-08, Q2): S0 compares the variants
   (§11.1) and the owner picks from its table.

## 3. What the providers' documentation says

Each rule below was read on the provider's own pages on 2026-12-08. Where a rule contradicts what the PoC assumed, §14
says so.

### 3.1 Claude (platform.claude.com)

| Rule | Source and words |
|---|---|
| Thinking blocks go back complete, in order, `redacted_thinking` and empty-text blocks included | `build-with-claude/thinking`: "Pass every `thinking` block back to the API complete and unmodified"; "Send back the whole `content` array of each response, in order, including thinking blocks whose text is empty." "Filtering on `block.type == "thinking"` alone silently drops `redacted_thinking` blocks and breaks the multi-turn protocol." |
| Sonnet 5.5 / Opus 5.5 keep every prior turn's thinking; only the oldest, the newest or all may be left out | `build-with-claude/preserved-thinking/prefix-checks`: "you can leave out the oldest, the newest, or all of them, but not one in between." `…/change-tools-or-instructions`: "Once a block is out, keep it out." |
| Each block's signature binds `system`, `tools` and every earlier message | `…/prefix-checks`: "Each thinking block's reasoning is about exactly what came before it: `system`, `tools`, and every earlier message." Not a change: `model`, `effort`, `max_tokens`, `tool_choice`, `thinking.display`, JSON key order, `cache_control` markers. With `prefix_mismatch_behavior` unset, Opus 5.5 and Sonnet 5.5 get a "Possible 400 error". |
| Code-added context is stored with its message | `…/change-tools-or-instructions`, "Update the date, files, or other context": "Store any context that your code adds to a message with that message. Otherwise the next request sends something different before the same thinking." |
| The turn-scoped channel | `build-with-claude/mid-conversation-system-messages`: a `role: "system"` message inside `messages` with `clear_at: "next_user_message"`, beta header `mid-conversation-system-clear-at-2026-08-21` ("Without it, `clear_at` is rejected as an unknown field"). "Its text renders only while no `role: "user"` message comes after it … A user message that carries only `tool_result` blocks counts." It must "immediately follow a `user` turn" and then "end `messages` or be immediately followed by an `assistant` turn"; a `user` message directly after it is a 400. Text only. |
| A cleared message is re-sent verbatim | Same page: "it stays in the array but renders nothing and costs no input tokens, on that request and every later one." "**Resend cleared messages verbatim.** … dropping it as redundant … is an edit to an earlier message. On … Claude Opus 5.5, Claude Sonnet 5.5 … every thinking block produced after it fails the prefix check." |
| The channel and the cache | Same page: no `cache_control` on it ("A cleared message is never part of a cache key … Put the breakpoint on the last block of the preceding user turn instead"); "only the one assistant turn between the cleared message and the new user message is reprocessed." |
| Model caveat | Same page: Sonnet 5.5 "can ignore a user's words in a system message as a prompt injection", and can ignore the developer's own reminders "if they come after every tool result"; "On Claude Sonnet 5.5, don't send one after every tool result." |
| Binding controls | `…/prefix-checks`, `build-with-claude/compaction-thinking-blocks`: `"thinking": {"type": "adaptive", "block_binding": {"prefix_mismatch_behavior": "drop_block"}}`, beta `thinking-binding-controls-2026-08-01`, values `error` / `drop_block` / unset; with `between_tools` or `disabled` it is a 400; it reports `input_transformations`. "Dropping the blocks also invalidates the prompt cache from the first dropped block onward." After the developer's own summary: "Remove those turns' `thinking` and `redacted_thinking` blocks … or send `"drop_block"`." |
| Model and account binding | `build-with-claude/preserved-thinking`: "A thinking block that the new model or account can't use never causes an error. The API drops it for that request and doesn't bill it." Sonnet 5.5, Haiku 5.5 and Fable 5.2 blocks are bound to the producing organization; Opus 5.5 is not on that list. |
| Tool results first | `agents-and-tools/tool-use/handle-tool-calls`: "In the user message containing tool results, the `tool_result` blocks must come FIRST in the content array." Every `tool_use` needs its `tool_result`. |
| Consecutive user messages | `api/messages/create`: "Consecutive `user` or `assistant` turns in your request will be combined into a single turn." |
| Cache hierarchy | `build-with-claude/prompt-caching`: `tools` → `system` → `messages`; thinking parameters "always invalidates message blocks"; lookback "20 blocks"; at most 4 breakpoints. |

### 3.2 OpenAI Responses API (developers.openai.com)

| Rule | Source and words |
|---|---|
| Replay every output item in order | `api/docs/guides/reasoning`: "include the original input and all output items from each response in the input of the next request. Keep those items in their original order." `encrypted_content` is returned by default in stateless mode; the legacy `include` value is still accepted. |
| Reasoning travels with its calls | `api/docs/guides/function-calling`: "any reasoning items returned in model responses with tool calls must also be passed back with tool call outputs." A `function_call` input item's `id` is optional; a `reasoning` item's `id` is required (API reference). The 400 the PoC met is documented only in community threads. |
| `reasoning.context` | `api/docs/guides/reasoning`: `auto`, `current_turn`, `all_turns`; the response echoes the effective mode. |
| From GPT-6.2 a prefix change drops reasoning | Same page: "Starting with 6.2, reasoning items with … a modified conversation history (the prefix) will also be removed"; the removal reason `prefix_mismatch` is reported in `input_transformations`. `api/docs/guides/keep-prefix-unchanged` lists "shortening a tool result, rewriting a developer message, replacing older turns with a summary". |
| **The per-turn channel on GPT-6.2+: top-level `instructions`** | `api/docs/guides/keep-prefix-unchanged`: "Put reusable instructions in the first `developer` message … For models starting with GPT-6.2, use top-level `instructions` for turn-scoped developer messages. The API appends these messages after `input` and bills their tokens at the uncached input rate." `api/docs/guides/prompt-caching`: "Models starting with GPT-6.2 … append these instructions after `input`, beyond eligible cache breakpoints … They do not carry over with `previous_response_id`"; "Use top-level `instructions` for developer guidance that applies only to the current request." Probed 2026-12-08 on `gpt-6.2-sol` and `gpt-6.2-astra`: two identical requests wrote and read nothing of them (`src/adapters/openai_adapter.py:165-171`). On earlier models a change of `instructions` is a prefix change, and the documented alternative, a developer message appended at the end, stays in the history. |
| Caching | `api/docs/guides/prompt-caching`: "Cache reuse requires the entire rendered prefix to match"; minimum 1,024 tokens on GPT-5.6+; explicit `prompt_cache_breakpoint: {"mode": "explicit"}` on a content block, up to four writes; "Top-level `instructions` cannot contain an explicit breakpoint." |

### 3.3 Gemini API, generateContent (ai.google.dev)

| Rule | Source and words |
|---|---|
| Return the model's content whole | `gemini-api/docs/thinking?generate-content=true`: "Return the entire response with all parts back to the model in subsequent turns." |
| Signatures validated in the current turn only | `gemini-api/docs/thought-signatures?generate-content=true`: "Only current turn is required; we don't validate on previous turns." |
| Implicit caching | `gemini-api/docs/caching?generate-content=true`: minimum 4,096 tokens for Gemini 3.x; "Implicit caching is opportunistic and offers no guaranteed retention window or cost savings." |
| No turn-scoped role | No generateContent page offers a system-like content inside `contents` (roles are `user` and `model`). `system_instruction` is per request but sits at the top of the prefix: "Changing `system_instruction` invalidates the conversation history below it." Volatile content goes at the end: "put timestamps, request IDs, and user queries at the end of `contents`" (caching page). |

### 3.4 The capability: a turn-scoped channel

A turn-scoped channel is a place for code's turn context that the provider renders for the current request only and
never as part of what later requests re-send in the rendered prefix. Native history needs one, because option B and
the cache can then both hold: the turn context leaves the messages, and the messages the next turn re-sends are
exactly the ones this turn sent.

| Provider and model | Channel | Native history |
|---|---|---|
| Claude, the models the `clear_at` beta covers (Opus 5.5, Sonnet 5.5; each confirmed live in S0 before it joins) | `role: "system"` with `clear_at: "next_user_message"`; the bytes are stored and re-sent, never rendered again (decision 6) | yes |
| OpenAI, the models of `_INSTRUCTIONS_AFTER_INPUT_PREFIXES` (`openai_adapter.py:171`: `gpt-6.2-sol`, the PERFORMANCE model and the project default) | top-level `instructions`, per call, never in `input` | yes |
| OpenAI, every other model | none: an appended developer message stays in the history | no: text |
| Gemini | none: volatile content goes at the end of the last user message, which later turns re-send | no: text |
| Grok | not verified | no: text |

The adapter answers `turn_scoped_channel(model_name) -> bool`; OpenAI answers `_instructions_after_input(model_name)`
(`openai_adapter.py:516-519`), Claude a model tuple of its own. Nothing outside the adapters names a model or a
provider (REQ-ARCH-12/13).

## 4. Current state (verified in code)

**Where turn-local content is produced** (every producer, `main` 3edcba654):

| # | Producer | Where | What it is |
|---|---|---|---|
| P1 | Turn anchor (+ the persona block) | `src/agents/core/smart_response_agent.py:774-778`; Claude `_add_persona_anchor`, `src/adapters/claude_adapter.py:962-998`; OpenAI lifts it into a `developer` item after the system item, `openai_adapter.py:256-291`, `:341-361` | constant per generation |
| P2 | Turn note (reminders, blueprint tail, project reminder, the pilot's note pointers) | `smart_response_agent.py:868-874` (`project_turn_note_header`, `keyed_header`) | per turn |
| P3 | Inbox part (header + the items handed to the project) | `smart_response_agent.py:879-885`; its record `inbox_note` heads the stored tool activity, `:1087-1095` (`src/domain/project_inbox_texts.py:103-108`) | items are third-party text in the untrusted wrapper |
| P4 | Awaiting-answers part | `smart_response_agent.py:887-904`, re-rendered `:943-948` | per turn |
| P5 | Running-jobs note | `smart_response_agent.py:906-909` | per turn |
| P6 | Daily email review block (a background run in a workroom) | `smart_response_agent.py:918-920` | third-party mail |
| P7 | Turn event (`TurnEvent`, set only by `notify`; the pilot's event pointers) | `smart_response_agent.py:922-924`, `_with_turn_event` `:1177-1196` | background runs |
| P8 | The pilot's placed card bodies (behaviour hints) | `smart_response_agent.py:950-959` (`PlaybookPilot.place`, `src/infrastructure/playbook_pilot.py:239`) | per turn |
| P9 | The `guidance` field of a delegated result (the pilot's in-run hints, `hints_block`, `src/domain/moment_pointer.py:158`) | hook `smart_response_agent.py:967-971`; engine `src/infrastructure/delegation_engine.py:794-845`; written beside `result` by `build_tool_turn`, `src/domain/llm.py:419-421` | per tool result |
| P10 | The pilot's in-run notes (keyed) | `delegation_engine.py:846-847` via `_append_user_note` (`:201-216`) | per tool round |
| P11 | Wrap-up note | `delegation_engine.py:596` | once, near the budget's end |
| P12 | Chat-since note (what arrived while a long turn ran: header + the messages) | `delegation_engine.py:870-890` | others' and the owner's words |
| P13 | A background run's framed alert part | `src/services/user_notification_service.py:960` | background runs |
| P14 | The keep-alive's anchor | `src/agents/project_keepalive_agent.py:172-174` | ping only |

P1-P8 end the owner's user message as turn-local parts; P9 sits inside the tool result, which both adapters send as the
string of the whole response dict (Claude `str(p.tool_response["response"])`, `claude_adapter.py:1092-1096`; OpenAI
`str(part.tool_response.get("response", ""))`, `openai_adapter.py:712`); P10-P12 become parts of the tool-results
user message (`_append_user_note` marks them turn-local only when the message already carries turn-local parts, which a
tool-results message never does). None is stored (`render_tool_activity` renders only `tool_call` / `tool_response`
parts and drops `guidance`, `project_tool_activity.py:54-56`).

**The request layouts today.**
- *OpenAI GPT-6.2 Sol* (#694): no `instructions` (`openai_adapter.py:394-395`); the system prompt is the first `input`
  item, a `developer` item whose static part carries an explicit breakpoint (`_system_item`, `:521-536`, inserted
  `:363-368`); the anchor-and-persona `developer` item follows it (`:341-361`); the owner's own words are one `user`
  item with a breakpoint, the other turn-local parts a separate `user` item after it (`_convert_input`, `:625`,
  `:654-665`); a breakpoint on the previous user text item. Model items are replayed from a `list` `raw_content`
  (`:671-672`). Files are inline base64 (`_file_input_part`, `:818-821`). Every other OpenAI model keeps
  `instructions` and the bytes pinned by `tests/unit/adapters/openai_pre_6_2_layout_payloads.json`.
- *Claude*: breakpoints on system static, BP_new on the last user message, BP_prev on the one before, BP_own on the own
  words of the latest marked message (`claude_adapter.py:1161-1197`); beta headers `:452-458`; `raw_content` replayed
  only as an SDK object with an attribute `content` (`:1033-1042`).

**Other code this design meets.**
- History hygiene: `neutralize_history` rewrites system-tag look-alikes in text parts
  (`src/infrastructure/turn_fingerprint.py:25-42`); `sanitize_tool_history` decides by parts, merges consecutive
  same-role messages, drops a user message after a tool-results message and pops a trailing tool-call message
  (`src/domain/tool_history.py:13-53`). Both run on the history before the request (`smart_response_agent.py:756-764`),
  in the fold (`src/agents/project_fold_agent.py:229-239`) and in the keep-alive (`project_keepalive_agent.py:168-171`).
- Claude's same-provider model fallback (`_MODEL_FALLBACK`, `claude_adapter.py:271-275`; applied `:568-603`) retries a
  transient error once on the next model down and is skipped only for `prefill_only`. `BaseAgent._call_llm` bills the
  request's model, not that fallback's (`served_model`, `src/agents/base_agent.py:1040`, `:1257`, `:1308`).
- A request is provider-locked when any message has a tool part or `raw_content` (`base_agent.py:1083-1086`); a locked
  transcript never fails over inside `_call_llm`, and Smart's `execute` rotates the whole run to the next provider
  (`smart_response_agent.py:415-480`; never under a long turn, `:441-449`).
- The prefix (system, tools, schema) is frozen per generation and keyed by `prefix_key`
  (`src/domain/project.py:521-537`: generation, block stamp, provider, model, thinking effort, `PREFIX_VERSION`, one
  digest of the token template, tools and schema); Smart resolves it after building the history
  (`smart_response_agent.py:926-941`).
- A turn is one JSON document, chunked past `CHUNK_BYTES = 800_000` and refused past `MAX_CONTENT_BYTES` (=
  `MAX_CUT_BYTES`, 9 MiB) (`src/adapters/firestore_project_store.py:74-75`). The export writes only `_TURN_CONTENT`
  (`src/services/user_data_export_service.py:79`).
- The model switch: `ProjectCommandService.switch_model` (`src/services/project_command_service.py:321-351`) switches at
  once, or with `fresh` records `pending_execution` and requests the `new` fold, whose cut applies it
  (`firestore_project_store.py:916-919`).

## 5. Design

### 5.1 One rule decides the form of a past turn

> A stored turn is replayed natively when, and only when, it carries a native record whose `prefix_key` equals the
> `prefix_key` of the request's frame, and the native switch is on. Every other turn is replayed as today's text.

Why one key: a native block is valid only against the exact `system`, `tools`, provider and model it was produced
with (§3.1, §3.2). `prefix_key` already names all of them for a generation (`project.py:529-537`), and one generation
sends one stored frame (`decisions/project_prefix_frozen_per_generation.md`). The rule therefore covers, with no
further mechanism:
- **a new generation** (the fold's cut): the generation is in the key, so the kept turns replay as text. That is
  Claude's "remove those turns' thinking blocks" after one's own summary (§3.1), and on OpenAI no reasoning item ever
  meets a changed prefix; no `drop_block` is needed;
- **a provider or model switch** (decision 2) and a model change by configuration (a `MODEL_TIERS` change at a deploy,
  `OPENAI_TIER_OVERRIDES`, `CLAUDE_PERFORMANCE_MODEL`): another key, so text;
- **a rotated request** (decision 3): the next provider's frame has another key, so the whole history is text for that
  request;
- **a token upload, a tool switched or a `PREFIX_VERSION` bump** mid-generation: the frame is rebuilt under another
  key, so the earlier turns are text and never meet a changed `system` or `tools`.

**Why it never breaks a prefix check.** For a request of key k, each earlier turn's form depends only on that turn
and k. A native turn of key k was produced by a request of key k, which rendered every turn before it by the same
function; replaying it again under k renders them identically. So every signature and every reasoning item meets the
prefix it was produced with, whatever happened in between (a model A, then B, then A again: B's turns are text in every
A request, and were text when A's later turns were produced). Thinking left out is always a whole turn's, never a block
in between, and a text-form turn has none to leave out. The form never depends on time, on another turn's form, or on
anything outside the stored turns and the request's key.

### 5.2 The per-turn channel (option B), per provider

Each call of a run carries the turn context in force for that call. Both channels hold for one call only: Claude's
message is cleared by the next tool-results message (§3.1), OpenAI's `instructions` never carry into the next request
(§3.2). What a call's context holds is the S0 measurement (§11.1, decision 8): variant A sends every turn-local part of
the run so far on every call (what the model sees today, where the parts stay in the user messages for the whole run);
variant B sends the run-level parts (P1-P5, P8) on the first call and on later calls only what that round added
(P9-P12). Whichever wins, the composition is one function shared by both adapters' callers, so the two providers never
differ in meaning.

**The key leaves the text.** In a developer-level role the role itself says the text is code's, so the turn-local text
of a native request is not keyed (`wrap_system`, `keyed_header` are not applied). This is also what keeps the
provenance key out of storage: Claude's cleared messages are stored (decision 6), and the key may never reach a stored
turn (`decisions/project_provenance_key_per_generation.md`). The fingerprint protocol token gains one sentence that
code's turn context may come in the developer role without a key (token upload with S3).

**OpenAI GPT-6.2+ (native).** Each call sends its turn context as top-level `instructions`, which the API places after
`input`, bills uncached and never carries into a later request (§3.2). `input` holds no turn-local text: the system
`developer` item stays first with its breakpoint (`_system_item`), the anchor and persona block move from their
`developer` item into `instructions` (decision 4 names the anchor as turn context; it also gains recency there), and
the history and the run follow as native items. Nothing turn-local is recorded.

**Claude (native).** Each call ends with one turn-scoped system message:
```json
{"role": "system", "clear_at": "next_user_message", "content": [{"type": "text", "text": "…"}]}
```
after the request's last user message (the owner's words, or the latest tool results), with the beta header
`mid-conversation-system-clear-at-2026-08-21`. Its bytes are recorded with the turn and re-sent verbatim by every later
request, where they render nothing and cost nothing (§3.1; decision 6); no breakpoint is ever placed on it.

**Gemini, Grok, OpenAI before 6.2 (text form).** No change: the turn-local parts stay trailing parts of the owner's
user message and of the tool-results messages, keyed, with today's bytes; no native record is stored (§3.4).

### 5.3 Where each turn-local producer goes

Reason for every row: code's turn context reaches the model in the role meant for the developer's instructions, the
owner's words stay alone in the user role (decision 4), and data written by others never goes into a developer-level
role (Claude: "Untrusted text … goes only in `tool_result` blocks, never in a system message"; Sonnet 5.5 may read
user words in a system message as an injection, §3.1).

| # | Producer | OpenAI 6.2+ native | Claude native | Text-form providers |
|---|---|---|---|---|
| P1 | Turn anchor + persona block | `instructions`, unkeyed | turn-scoped system message, unkeyed | as today |
| P2 | Turn note + note pointers | `instructions` | turn-scoped system message | as today |
| P3 | Inbox header | `instructions` | turn-scoped system message | as today |
| P3 | Inbox items | **stored** user item after the owner's words: the existing record (`inbox_note`), which holds each item's text in its untrusted wrapper; it replaces the live list, so the model reads the items once | same, a stored user part | as today (list turn-local, record at the head of `prompt_text`) |
| P4 | Awaiting-answers part | `instructions` | turn-scoped system message | as today |
| P5 | Running-jobs note | `instructions` | turn-scoped system message | as today |
| P6 | Email review block | background run: text form here (§5.10) | same | as today |
| P7 | Turn event + event pointers | background run: text form here (§5.10) | same | as today |
| P8 | Placed card bodies (behaviour hints) | `instructions` | turn-scoped system message | as today |
| P9 | `guidance` of a delegated result | taken out of the tool result; a line in `instructions` naming the call it belongs to (the tool name and its order in the run). The stored `function_call_output` is exactly what was sent | same, in the system message | as today (field inside the result) |
| P10 | Pilot in-run notes | `instructions` | turn-scoped system message | as today |
| P11 | Wrap-up note | `instructions` | turn-scoped system message | as today |
| P12 | Chat-since note | header: `instructions`; the messages: a **stored** user item after the outputs | header: system message; the messages: a **stored** user text block after the last `tool_result` (Claude's documented place for "user words typed during a tool loop") | as today |
| P13 | Background framed alert | background run: text form | same | as today |
| P14 | Keep-alive anchor | not sent (§5.8) | not sent | as today |

P3's items and P12's messages are not turn-local in this design: they are input the turn answers, so they are stored
with the turn exactly as sent, as Claude's documentation asks for context code adds to a message. Neither carries a
hint or a card.

### 5.4 Domain and port changes

- **`MessagePart.turn_local` stays the one marker.** Smart and the engine keep producing turn-local parts at the places
  they produce them today; the adapter decides where they go. In native mode the engine marks P9-P12 turn-local too:
  `_append_user_note` gains the native flag, and the `result_guidance` hook's guidance becomes a turn-local part after
  the tool-results message instead of a field of the result (`build_tool_turn` is called without it). P3's record and
  P12's messages are added unmarked. Nothing is keyed in native mode (§5.2). The call's context (§5.2) is composed from
  the marked parts by one domain function, `turn_context(messages, variant)`, which both adapters call.
- **`LLMPort.turn_scoped_channel(model_name) -> bool`** (default False; §3.4). Proxies forward it, as they forward
  `cache_keepalive_s`. Smart reads the capability, never a provider name.
- **`LLMPort.native_turn_record(run: List[Message], closing: List[ToolOutcome]) -> Optional[list]`**: the turn's native
  tail as provider wire JSON, computed by the same converter the adapter sends with, from the run's messages (the live
  owner message with its turn-local parts, then everything the engine appended) and, on Claude, the closing results
  (§5.5); cache markers stripped. None when the adapter cannot record it (the caller then stores text only). The wire
  test pins it: the record, joined as sent (§5.9), equals the run's last request after the owner's words plus the final
  output (the PoC's `sdk_dump_equals_sent`).
- **Adapters accept their own wire JSON as `raw_content`** (OpenAI a `list` of items, as today, `openai_adapter.py:671-672`;
  Claude a `dict`) and send it verbatim; a message whose `raw_content` is such JSON carries `parts=[]`.
- **`LLMResponse.served_model`**: the model that answered, set by each adapter (Claude: the fallback's name after
  `_MODEL_FALLBACK`). Smart records a native turn only when every call of the run was served by the frame's model
  (§5.6). `BaseAgent._call_llm` bills it too (today the Claude fallback is billed at the primary's price; a side fix).
- **`NativeTurn`** (`src/domain/native_turn.py`, pydantic): `provider`, `model`, `prefix_key`, `format` (1), `messages:
  list` (opaque wire JSON). `ProjectTurnDraft.native: Optional[NativeTurn] = None`, allowed on an answered owner turn
  only (validator in `_by_kind`, `project.py:428-442`).
- **`with_native(history, turns, key) -> List[Message]`** (domain, pure): swaps the text-form model message of each turn
  whose `native.prefix_key == key` for its native tail. Turns are known by position: `turns_to_history` returns, beside
  the messages, the index of each answered owner turn's model message.

### 5.5 The stored shape

One field per owner turn inside the existing turn JSON, next to the text form, which stays (`prompt_text`,
`tool_activity`, `answer`: the fold's turns block, the archive, the export and every other reader read text):

```json
"native": {
  "format": 1,
  "provider": "openai",
  "model": "gpt-6.2-sol",
  "prefix_key": "[[4, \"4\", \"openai\", \"gpt-6.2-sol\", \"high\", 9], \"…32 hex…\"]",
  "messages": [ …the tail, wire JSON… ]
}
```

`messages` is the tail after the owner's own-words message, which stays rendered from `text`, `text_parts` and
`message_at` as today (byte-stable since PROJECT_CHANNELS_RFC §5.3, delta 2026-12-03; keeping it out avoids a second copy
that `sanitize_tool_history` may have merged with a member message or the thread note). For the garden-shed project,
the owner writes "Two roofers answered: 240 EUR with a slot on 9 Dec, 310 EUR on 14 Dec. Which one?" and Smart reads
the quotes note and the weather note:

| OpenAI 6.2+ tail | Claude tail |
|---|---|
| `user` item: the inbox record, when items were shown | `user`: the inbox record, when items were shown |
| (call 1's context went as `instructions`) | `system` `clear_at`: call 1's context |
| `reasoning` (with `encrypted_content`), `function_call` workspace(view quotes) | `assistant`: `thinking`…, `text`, `tool_use` workspace(view quotes) |
| `function_call_output` (the 240 / 310 EUR quotes, as sent) | `user`: `tool_result` (as sent) |
| (call 2's context as `instructions`) | `system` `clear_at`: call 2's context |
| `reasoning`, `function_call` workspace(view weather) | `assistant`: `thinking`…, `tool_use` workspace(view weather) |
| `function_call_output` (rain Saturday to Monday, dry Tuesday to Thursday) | `user`: `tool_result` |
| (call 3's context as `instructions`) | `system` `clear_at`: call 3's context |
| `reasoning`, `message` (the answer's JSON) | `assistant`: `thinking`…, `tool_use deliver_response` |
| (none) | `user`: the closing `tool_result` of every `tool_use` in the final message |

**OpenAI `function_call_output` has one form.** On a native request every `function_call_output` carries its `output`
as a list (`[{"type": "input_text", "text": …}]`) in every request, so a breakpoint marker can sit on it (§5.9); the
marker is placed per request and never recorded. S0 checks that a marker added in a later request does not change the
rendered prefix (the PoC's `a_native_bp_last_tool` read more with it than without).

**The closing results (Claude only).** Smart's answer on Claude is the `deliver_response` tool call
(`decisions/claude_deliver_response_string_tool.md`), and the next user message must open with its `tool_result`
(§3.1). The record ends with one user message holding a `tool_result` for every `tool_use` of the final assistant
message: for `deliver_response` a constant `Tool note: delivered to the owner.` (`src/domain/native_turn.py`; a code
text that never claims the system's voice), for a working tool co-emitted with it
(`decisions/terminal_tool_co_emitted_calls.md`) the result the engine dispatched (`DelegationResult.closing_results`).
OpenAI answers in native JSON (`message` item), so it needs none.

**Size and files.** A native tail was 1.6× to 2.3× the text form in the PoC. The turn document's chunking holds it;
when the turn with its native record would pass `MAX_CONTENT_BYTES`, the native record is dropped and the turn is stored
as text only (logged `native=dropped:size`), never refused: losing the cache once beats losing the turn. A file a tool
returned (an image or a PDF page, inline base64 on both providers) is recorded as sent and re-sent, cached, by every
later request of the generation (decision 7).

### 5.6 What Smart and the handler do

1. **Load** the history as today (`_load_conversation_context`, `smart_response_agent.py:745-764`), the text form for
   every turn, plus the turn positions (§5.4). Neutralise and sanitise as today: both run on the text form only.
2. **Lay out turn-local parts** as today (P1-P8). With `turn_scoped_channel(model)` and the switch on, they are unkeyed,
   and P3 is split (header turn-local, record unmarked in a user message of its own after the owner's words).
3. **Resolve the prefix** (`:926-941`). Then `with_native(history, turns, prefix_key(prefix.frame))` swaps in the native
   tails. Native messages never pass through `neutralize_history` or `sanitize_tool_history`: they are the bytes sent
   once already, after both ran on them live.
4. **Run the engine.** Every call is provider-locked from the first (native `raw_content` in the history), so a transient
   error is retried on the same provider and then rotates the whole run (`decisions/transcript_integrity_one_provider.md`;
   today the first call of a turn could still fail over inside `_call_llm`). The rotated run's frame has another key:
   the whole history is text, and its request is today's (decision 3).
5. **Record.** At the end of an answered project owner turn, Smart asks `native_turn_record` when: the switch is on,
   the model has the channel, a prefix frame was used, every call's `served_model` equals the frame's model (no
   in-adapter fallback, no failover, no rotation), and the answer is the model's (not the fallback's). The record goes
   into the response metadata under `NATIVE_TURN_METADATA_KEY` with the frame's `prefix_key`.
6. **Store.** `ConversationHandler._save_project_owner_turn` (`src/handlers/conversation_handler.py:1363-1404`) passes it to
   `ProjectSessionService.append_owner_turn`, which stores it in the draft. Unanswered turns, member turns and background
   turns carry none.

### 5.7 Provider and model switch: the fold first (decision 2)

| Source | Detected where | What happens |
|---|---|---|
| The owner's switch (the projects specialist's `propose_model`, the click → `ProjectManagementService.apply` → `ProjectCommandService.switch_model`, `project_command_service.py:321`) | at the click, comparing the resolved provider and model of the new setting with the current one | **A provider or model change always takes the `fresh` path**: `pending_execution` plus the `new` fold, which runs on the current setting and whose cut applies the new one (`firestore_project_store.py:916-919`). The "Switch" / "Switch and start fresh" choice of ENG §8 becomes one button for such a change. A thinking-effort change alone switches at once: effort is not part of Claude's prefix check (§3.1), and the cache is rebuilt once either way. |
| A tier change | the same click (the setting is provider + tier + effort; a project tier is lifted to the provider's `project_tier_floor`) | as above, when the tier resolves to another model |
| Configuration (a `MODEL_TIERS` change at a deploy, `OPENAI_TIER_OVERRIDES`, `CLAUDE_PERFORMANCE_MODEL`, `CLAUDE_SMALL_MODEL`) | not a switch; the request's frame gets another key | §5.1: earlier turns replay as text, new turns are native under the new key. No fold is forced: the cache is per model and is rebuilt once anyway. Logged `native_key_mismatch turns=n`. |
| Rotation, in-adapter model fallback | per request | §5.6 steps 4-5: text for that request, the turn stored text-only |

The existing safety nets stay as they are: a `fresh` switch whose fold cannot be queued switches at once
(`PROJECT_MODEL_SWITCHED_NOT_FRESH`), and a `new` fold that ends `failed` or `stale_frame` drops the pending switch
(`PROJECT_MODEL_NOT_SWITCHED`). Both are safe under §5.1, which never replays a turn to another key; they only cost the
cache. The switch notice texts change to say that the session is folded before the switch.

### 5.8 The fold and the keep-alive

**The fold** (`ProjectFoldAgent._messages`, `project_fold_agent.py:216-239`) resends the stored frame, so its key is the
key of the generation's native turns: it applies `with_native` after its own hygiene, exactly as Smart does, and its
history is byte for byte the next owner turn's. Its final message stays a request-local user message
(`Message.request_local`): it is never re-sent, so it is no turn-local content to move; on Claude it follows the last
turn's closing results. The fold's turns block and the archive keep reading the text form. **Kept turns** replay as text
in the next generation (§5.1); the cut may drop their `native` field to save space.

**The keep-alive** (`ProjectKeepaliveAgent._messages`, `project_keepalive_agent.py:156-174`) re-sends the history up to
the point the next turn reads at. Under native replay that point moves: the next turn's previous breakpoint (§5.9) lands
on the last input that ended a request of the previous turn (its last tool output, or its own words when it called no
tool). So the ping sends the history through that input, natively, and nothing turn-local (P14 goes): the request ends
with a user-side item, which both APIs accept, and the ping reads exactly the prefix the next turn reads.

### 5.9 Breakpoints in native mode

One rule on both providers, three breakpoints, which is today's count on a 6.2 request (`src/adapters/CLAUDE.md`):
- the system prompt's static part, as today (OpenAI: the system `developer` item; Claude: the system block);
- BP_new on the last block of the request's last user-side input (the owner's own words or record on a turn's first
  call; the latest tool output later);
- BP_prev on the last block of the last user-side input before the last model output (on a turn's first call: where
  the previous turn's last request wrote; on a later call: where the previous call wrote).

Never on Claude's turn-scoped message, never in OpenAI's `instructions` (neither takes one, §3.1, §3.2). On Claude the
adapter sends consecutive user messages as one (the API combines them anyway, §3.1): the previous turn's closing
results, a member's message, the owner's words and the inbox record travel as one message, in that order. A text-form
request keeps today's rule (`claude_adapter.py:1161-1197`; `openai_adapter.py:654-665`).

**Reporting a broken prefix.** Claude native requests send the beta `thinking-binding-controls-2026-08-01` with
`block_binding.prefix_mismatch_behavior = "drop_block"` (only with adaptive thinking: Sonnet 5.5's `between_tools`
rejects it, §3.1). Both adapters log any `input_transformations` at WARNING (`native_prefix_transformations`; OpenAI
reports `prefix_mismatch` there on 6.2+, §3.2). A mismatch is then a cost and a logged event, never a failed owner
turn; tests send `"error"` on Claude and fail on any reported transformation (§10).

### 5.10 Out of scope here

Background turns (P6, P7, P13: reminders, draft events, deliveries into a workroom) stay text: they are rare, each
rebuilds its own cache once already (ENG §1 item 6), and their turn events carry owner-facing lines whose role must be
decided with them. S8 can store them natively by the same rule. Member turns are one user message and never native.
The main chat is untouched: no request outside project mode changes.

### 5.11 Billing and observability

- Billing is unchanged in form: usage legs come from the adapter; the cache-read leg grows and the write (Claude) or
  uncached (OpenAI) leg of the previous tail shrinks; the per-call turn context is an uncached input leg on both.
  `served_model` makes the Claude fallback billed at its own price.
- `prompt_content` keeps its table and its recording path (`BaseAgent._call_llm`). `request_text` renders a message that
  has no parts and a JSON `raw_content` as that JSON, prefixed `native:` (`_render_messages`,
  `src/adapters/bigquery_prompt_content_adapter.py:38-54`), so a replayed native turn reads as what was sent. The
  OpenAI `instructions` of a call are rendered as a leading `instructions:` line, so the row shows the turn context.
- New log lines: per owner turn `[ProjectTurn] native=<stored|text:reason>` (reasons: `no_channel`, `switch_off`,
  `served_model`, `rotated`, `size`, `record_failed`); per Smart, fold and keep-alive request `native_replay native=n
  text=m` and `native_key_mismatch` when a native turn of the generation met another key; `native_prefix_transformations`
  (§5.9). ENG §11 (what a project costs) is unchanged.

### 5.12 Migration and the switch

No data migration. Turns stored before the deploy have no `native` field and stay text until the next fold cuts them
away; the generation's first native turn is the first owner turn after the deploy, and the history is then mixed, which
§5.1 handles by construction. `PROJECT_NATIVE_HISTORY` (`os.getenv` at the call sites, a rollback knob; off by default
until S5): off, nothing is recorded and nothing is replayed natively. Turning it off or on mid-generation is safe for the
same reason (the form of each turn is a function of the turn, the key and the switch; off renders every turn as text,
which has no signature or reasoning item to break). Per provider, the capability is the second gate: a provider goes
native the day its adapter declares `turn_scoped_channel` for the model (§11). The export keeps `_TURN_CONTENT` as it
is: the native record is a machine record, like the request frame, and is never exported (a test pins it). Data
deletion removes it with the turn.

## 6. What this RFC changes in PROJECT_CHANNELS_RFC

- §5.2 "Tool activity as text": for owner turns on a model with a turn-scoped channel, the stored turn also carries its
  native tail, and the history replays it under §5.1. The text form is kept and stays the only form for every other
  reader.
- §5.3 delta 2026-12-03 "the layout of the last user message": in native mode the turn-local parts leave the user
  message for the turn-scoped channel (§5.2), and the own-words breakpoint folds into BP_new (§5.9).
- ENG §8 "Switch and start fresh": a provider or model change always folds first (§5.7).
- ENG §10 the keep-alive's request (§5.8).

## 7. Rejected alternatives

- **Store the turn-local parts in the user message** (Claude's general advice, "store any context that your code adds";
  OpenAI's advice for models before 6.2). The cheapest native form, but it breaks decision 4: the cards and hints would
  render in every later turn.
- **Keep the user message cut to the owner's words and replay the rest natively** (the PoC's `own_words_only`): no better
  than text, and Sonnet 5.5 may refuse it (§1).
- **`drop_block` after a cut for the kept turns:** it keeps their tool blocks, but drops their reasoning on every request
  and invalidates the cache from the first dropped block; the key rule renders them as text instead, which the
  documentation also allows (§3.1).
- **One history per provider, or replaying another model's blocks** (Claude allows it within Claude: a block the new
  model cannot use is dropped without an error): decision 2 cuts the session instead, and §5.1 covers the unplanned case.
- **Drop the in-adapter model fallback for native requests:** the fallback's blocks are simply not recorded (§5.6), so
  the fallback keeps its resilience and the generation keeps its native tails.
- **Native on Gemini and on OpenAI before 6.2 with the turn-local parts stored:** breaks decision 4 (decision 5).

## 8. Risks

| Risk | What follows | Mitigation |
|---|---|---|
| The `clear_at` beta changes or is withdrawn (`mid-conversation-system-clear-at-2026-08-21`) | a Claude native request gets a 400 ("unknown field") or a changed meaning | `PROJECT_NATIVE_HISTORY=0` turns every request into text at once, consistently (§5.12); the adapter alerts on a 400 that names `clear_at`; a header rename at GA is a code change with a wire test. Same for `thinking-binding-controls-2026-08-01`, whose absence only loses the reporting and `drop_block` (then a mismatch may be a 400 on Sonnet 5.5). OpenAI depends on no beta. |
| A model pays less attention to turn context re-sent after every tool result (Claude says so of Sonnet 5.5, §3.1) | hints and the anchor followed less | S0 measures both variants on both providers before any production code (§11.1) |
| The per-call channel is uncached on both providers | its tokens × calls per turn at the full input price | measured in S0; the size of the placed cards (P8) bounds it |
| A byte drift in a replayed tail | Claude: a silent drop with `drop_block`; OpenAI 6.2: reasoning dropped (§3.2) | `native_prefix_transformations` at WARNING; the two-turn byte test (§10) |
| Files re-sent in every later turn (decision 7) | cached input grows by each opened file | the commit-size rule (§5.5) |
| A behaviour change in where the model reads turn context (the end of the context instead of after the owner's words) | hints weigh more or less than today | S0 eval; the pilot's own measurements |
| Turn-1 failover now goes through rotation (the history is locked from the first call) | the same outcome by another path; a long turn never rotates (`smart_response_agent.py:441-449`) | `decisions/cross_provider_execution_retry.md` updated in S3 |
| A Sonnet 5.5 / Haiku 5.5 / Fable 5.2 block replayed from another organization is dropped (§3.1) | none in production (one organization) | — |

## 9. Data handling

The native record holds what the turn already sent to the provider, nothing more: the owner's tool results (files
included), the model's reasoning as the provider returned it (Claude signatures, OpenAI `encrypted_content`, both
opaque), and on Claude the unkeyed turn context of each call (decision 6). It is never shown to the owner, never
archived, never exported, never read by the fold's turns block, and it is deleted with its turn (a fold deletes the
folded turns' documents, ENG §4 step 5). It holds no provenance key (§5.2).

## 10. Tests (per `docs/how_to/ADAPTER_WIRE_TESTING.md`)

**Layer 1, wire tests at the SDK boundary** (`client.responses.create` kwargs, `client.messages.stream` kwargs; never the
port):
- OpenAI 6.2: the turn context is in `instructions`, unkeyed; `input` holds no turn-local text and no anchor item; the
  system item leads with its breakpoint; reasoning and call items are replayed in order with their ids; every
  `function_call_output` is in list form; BP_new / BP_prev positions (§5.9); a text-form request and every pre-6.2
  request are byte-identical to today's (`openai_pre_6_2_layout_payloads.json`,
  `test_openai_instructions_layout_wire.py` stay green unchanged).
- Claude: the turn-scoped message is the last element, `role: "system"`, `clear_at: "next_user_message"`, text only, no
  `cache_control`, no turn key; the beta headers only on native requests; a dict `raw_content` is sent verbatim; the
  closing `tool_result` opens the next user message and the next content joins it; BP_new / BP_prev positions;
  `block_binding` only with adaptive thinking; a text-form request is byte-identical to today's (golden).
- `native_turn_record`, joined as sent, equals the last request's messages after the owner's words plus the final
  output, cache markers stripped, and survives a JSON round trip unchanged (both adapters).
- Two scripted turns on a fake SDK (both adapters): turn K+1's first request equals turn K's last request up to its last
  user-side input, byte for byte, then K's final output (and on Claude K's cleared message and the closing results):
  the cache test the PoC made by hand.

**Layer 2, contract rules** (`tests/contracts/adapter_contracts.py`): a `clear_at` system message is followed by an
assistant message or ends the array; `tool_result` blocks come first in their message; every `tool_use` and every
`function_call` has its result; no turn key in `instructions`, in any `system` message or in a recorded tail; no
breakpoint on a turn-scoped message.

**Domain and service units:** the §5.1 rule (`with_native`: key equal, key different, switch off, mixed history, the
A→B→A sequence renders each turn the same for each key); `turn_context` for both variants; `ProjectTurnDraft.native`
validator; store round trip with chunking; the size fallback; export excludes `native`; `switch_model` takes the fold
path on a provider or model change and switches at once on an effort change; the engine in native mode returns tool
results without `guidance` and its notes turn-local; the fold's and the keep-alive's messages equal Smart's under one
key (extend `tests/unit/agents/test_project_fold_cache_wire.py` and the keep-alive's byte test).

Existing tests: text-form behaviour is unchanged, so no existing assertion changes; a test that fails is handled under
the reviewer rule (root `CLAUDE.md`).

## 11. Slices

**Order: OpenAI first, Claude on the same shared slices right after.** Why OpenAI first: it is the project default
(`openai · performance · high`, which resolves to `gpt-6.2-sol`) and so carries most project turns and most of the
loss described in §1; its channel needs no beta and stores nothing turn-local; it has no closing results; and #694
already laid out the 6.2 request this builds on. Claude then needs only its adapter slice (S6): the shared slices
(storage, Smart and the engine, the fold and the keep-alive) are provider-neutral, and the capability is the per-provider
gate, so Claude goes native the day its adapter declares the channel, with the switch already on.

| Slice | Content | Done when |
|---|---|---|
| **S0** Probe and eval | §11.1, on `gpt-6.2-sol` first, then `claude-sonnet-5-5` and `claude-opus-5-5`; the live probe script in `scripts/probes/native_turn_history/` | probe green; the owner picks A or B from the eval's table |
| **S1** Storage | `NativeTurn`, `ProjectTurnDraft.native`, store round trip, size fallback, export exclusion, `with_native` and the turn positions in `turns_to_history`; no writer, no reader | units green; behaviour unchanged |
| **S2** OpenAI adapter | `turn_scoped_channel` (= `_instructions_after_input`), `instructions` from `turn_context`, the anchor item's move, list-form outputs and the §5.9 breakpoints on native requests, `native_turn_record`, `served_model`, the transformations log; proxies forward the new methods | Layer 1 and 2 green; pre-6.2 payloads unchanged; no caller sets native mode |
| **S3** Smart and the engine | the producers' relocation (§5.3, §5.4), unkeyed native text, P3 and P12 split, `closing_results`, the record and its storage through the handler, `with_native` after the prefix; the fingerprint token sentence; `decisions/cross_provider_execution_retry.md` and `transcript_integrity_one_provider.md` updated; switch off | the two-turn integration test green with the switch on in tests |
| **S4** Fold and keep-alive | §5.8 | their byte tests green under native |
| **S5** On (OpenAI) | `PROJECT_NATIVE_HISTORY=1` after one live owner turn, one keep-alive ping and one fold read the previous tail (prompt_content: the second turn's first call reads through the first turn's last tool output) | the owner's go |
| **S6** Claude adapter | the turn-scoped system message, dict `raw_content`, the closing results join, the §5.9 breakpoints, binding controls, `native_turn_record`, `served_model`; the model tuple holds the models S0 confirmed | Layer 1 and 2 green; one live Claude project turn and fold read the previous tail |
| **S7** The switch | §5.7: one button folds first for a provider or model change; notices | units green; independent of S2-S6 |
| **S8** Background turns (optional) | P6, P7, P13 by the same rule | — |

Docs at implementation: `docs/05_building_blocks/project_channels/ENGINEERING.md` (§1 steps 4-5, §4, §8, §10,
invariants), `docs/05_building_blocks/smart_orchestrator/ENGINEERING.md` (Flow 6), `src/adapters/CLAUDE.md` (turn-local
parts, breakpoints, the channel per provider, the Claude betas), `docs/08_concepts/DATABASE_SCHEMA.md` § 3.8 (the
`native` field), the decision records named in S3, a new decision record for the key rule (§5.1), and a "Delta" note in
PROJECT_CHANNELS_RFC §5.2 pointing here.

### 11.1 S0: what is measured, and how the owner reads it

**The question.** The turn context lasts one call on both providers (§5.2). Either every call carries all of it
(variant A), or the first call carries all of it and later calls only what is new (variant B). A keeps what the model
sees today and costs more; B is cheaper and follows Claude's advice for Sonnet 5.5, but after the first tool round the
model no longer reads the anchor and the cards. Which one keeps the answers as good as today is an empirical question.

**The scenario** (the garden shed, one owner turn, three calls). The turn context at the start: the anchor and persona
block; the turn note ("Project: Dry garden shed (Goal). The procedure in force is the project skill in your
instructions."); the awaiting-answers list ("- 2 Dec: asked whether Robin can help on the roof on Wed 9 Dec; no answer
yet"); and one placed card, `quotes-to-compare` (`src/skills/playbook_moments/moments/quotes-to-compare.md`: compare
the offers on equal terms, give one pick with its reason, record the pick in the awaiting-answers list). The owner
writes: "Two roofers answered: 240 EUR with a slot on 9 Dec, 310 EUR on 14 Dec. Which one?" Call 1 reads the quotes
note; round 1 adds the pilot's guidance on that result. Call 2 reads the weather note (rain Saturday to Monday, dry
Tuesday to Thursday); round 2 adds its guidance. Call 3 answers.

**What each call carries:**

| Call | Control (today: context after the owner's words, text history) | Variant A (every call, all so far) | Variant B (first call all, then only new) |
|---|---|---|---|
| 1 | anchor, turn note, awaiting list, card | anchor, turn note, awaiting list, card | anchor, turn note, awaiting list, card |
| 2 | the same parts, still in the owner's message, plus round 1's guidance | anchor, turn note, awaiting list, card, round 1's guidance | round 1's guidance only |
| 3 | the same, plus round 2's guidance | all of call 2, plus round 2's guidance | round 2's guidance only |

**What is compared**, per variant and model (`gpt-6.2-sol` at `high`; `claude-sonnet-5-5`; `claude-opus-5-5`), over
the shed scenario and two variations of it (the card is `quotes-to-compare` in all three; the variations change the
quotes and the dry days), five runs each:
- *Behaviour*, one point per item, judged per answer against a fixed checklist: the offers compared on equal terms
  (what each includes, what is extra, the deposit); the dry window used (9 Dec falls in it, 14 Dec does not); one pick
  given with its reason; the pick recorded through the awaiting-answers tool; Robin's open question mentioned; the
  anchor's form kept (language, length).
- *Cost*, per turn: input tokens uncached, read from cache, written to cache; the cost in USD.

**How to read the result.** One table: rows are model × variant, columns the average checklist score (out of six)
and the average cost per turn, the control row first. The rule proposed for the owner: take A unless B scores within
half a point of A on every model; then take B, the cheaper. Budget proposed: $10, approved by the owner before the run
and stopped at the cap.

## 12. Cost shape

Per owner turn, with T the tokens of the previous turn's tail, C the tokens of a call's turn context and n the calls of
the run:
- *OpenAI 6.2 today*: T is processed uncached on the turn's first call and then written (30-minute cache, 1.25×), C
  sits in the user messages and is cached within the run. *Native*: T is read (about 0.1×), and C is paid uncached on
  each call (C × n in variant A, about C + the new parts in B).
- *Claude today*: T is written at the one-hour price (2×). *Native*: read (0.1×), and C × n (A) or less (B) uncached.
On the PoC's turn shape (T about 5k, C below 1k, n = 3) Claude's input cost of turn 2's first call fell from $0.0197 to
$0.0039. A large T (tool results of tens of thousands of tokens) and a small C is where native replay pays most; a large
C (many placed cards) and a long run is where it pays least, and where variant B matters. S0 measures C on the pilot's
real card sizes.

## 13. The owner's answers (2026-12-08)

- **Q1, Claude's cleared system messages.** (a): stored only inside `native`, unkeyed; they never render again
  (decision 6).
- **Q2, what each call's context carries.** No preference: measured in S0 (§11.1), the owner picks from its table
  (decision 8).
- **Q3, providers without a channel.** OpenAI 6.2+ is in scope now (`gpt-6.2-sol` live with #694); Gemini and every other
  OpenAI model stay on text; the rule is an adapter capability (decision 5).
- **Q4, files inside tool results.** (a): kept (decision 7).

No new open question.

## 14. Findings against the PoC's assumptions

- Claude's turn-scoped message is cleared by the next user message, a tool-results message included, so it lasts one
  call, and its bytes must be stored and re-sent (§3.1). The PoC tested neither the channel nor its clearing; it stored
  the turn-local parts inside the user message.
- OpenAI's turn-scoped channel is top-level `instructions` only from GPT-6.2 (documented, and probed 2026-12-08); before
  it, the documented developer message at the end stays in the history (§3.2). The PoC ran only pre-6.2 models.
- Gemini documents no turn-scoped content; stripping signatures is said to break prefix matching only for the
  Interactions API (§3.3).
- The 400 for a `function_call` sent without its reasoning item is not in OpenAI's documentation (community reports
  only); the documented rule is to pass reasoning back with the calls.
- Claude's organization binding covers Sonnet 5.5, Haiku 5.5 and Fable 5.2, not Opus 5.5 (§3.1).
- The PoC's Claude turns ended in a plain answer, not `deliver_response`; the closing results (§5.5) are untested until
  S0.
