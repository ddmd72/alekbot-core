# RFC: Native turn history — a project turn stored and replayed in its provider's own form

**Status:** Draft (2026-12-08), stage: spec. Not built. Open questions for the owner: §13.
**Supersedes:** `PROJECT_CHANNELS_RFC.md` §5.2 "Tool activity as text" for owner turns on a provider with a turn-scoped
channel (§6). The text form stays the stored record every reader but the replay reads, and stays the replayed form
everywhere else.
**Related:** `PROJECT_CHANNELS_RFC.md` (§5.2 storage, §5.3 the prompt layout, §5.4 the cache, §5.5 the fold),
`docs/05_building_blocks/project_channels/ENGINEERING.md` (cited as ENG §n), `SYSTEM_TURN_FINGERPRINT_RFC.md` (the
provenance key), `decisions/project_prefix_frozen_per_generation.md` (one prefix per generation),
`decisions/transcript_integrity_one_provider.md`, `decisions/cross_provider_execution_retry.md`,
`decisions/claude_deliver_response_string_tool.md`, `decisions/project_cache_keepalive.md`,
`docs/how_to/ADAPTER_WIRE_TESTING.md`.
`decisions/` = `docs/04_solution_strategy/decisions/`. Line numbers are as of `main` 3c099dfcd. Provider rules are
quoted from the providers' documentation as read on 2026-12-08; each carries its URL. Examples use the invented
"Dry garden shed" project (a Goal: the roof felted before the rain, 10 m² of roofing felt, two roofer quotes).

## 1. Problem

A project turn is stored as text and replayed as text, while the run that produced it sent native tool blocks.
`turns_to_history` (`src/domain/project.py:585-603`) gives each past owner turn one user message (the owner's words)
and one model message whose text is `prompt_text`, which `build_turn_prompt_text`
(`src/domain/project_tool_activity.py:60-63`) renders from the turn's tool activity as `Tool call: …` / `Tool result: …`
lines (`render_tool_activity`, same file :45-57; stored by `ProjectSessionService.append_owner_turn`,
`src/services/project_session_service.py:116-133`). During the run itself the engine sends the provider's native
blocks (`build_tool_turn`, `src/domain/llm.py:378-423`; the model message keeps the SDK object in `raw_content`).

So turn K+1 does not send what turn K sent. The provider's prefix cache matches turn K+1 only up to the owner's words
of turn K; everything after them (turn K's reasoning, calls, tool results and answer) is written to the cache again, in
a different form, on every later turn's first call. On Claude, with the one-hour lifetime a project asks for, that
write costs twice the input price (PROJECT_CHANNELS_RFC §5.4), and it recurs on every turn.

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
  (`input_transformations`: `thinking_mismatch_allowed`, reason `prefix_binding_mismatch`; Sonnet 5.5 may refuse such a
  request with a 400, §5.1). Today every project turn is exactly that case: the turn-local parts
  (`MessagePart.turn_local`, `src/domain/llm.py:196-200`) are never stored.
- **Dropping reasoning breaks the prefix.** Replaying the native turn without its thinking (Claude, three thinking
  blocks) read 10.7k; OpenAI without its reasoning items read 6.7k, and with the items' ids kept it was refused with a
  400 ("function_call … provided without its required 'reasoning' item").

Storage: the native tail of a turn was 1.6× (Claude) to 2.3× (OpenAI) the size of the text form; a JSON round trip of
the stored form was equal to what was sent on all three providers, and replaying the round-tripped JSON read the cache.

## 2. Owner decisions (2026-12-07, binding)

1. **Each turn's history is stored in each provider's native form, strictly as the provider's documentation
   recommends.**
2. **A switch of provider or model runs the fold first.** The fold cuts the session, so a provider never reads another
   provider's blocks. A switch is rare.
3. **Automatic provider rotation on an error, mid-turn, falls back to today's text rendering for that one request.**
4. **Option B.** Every piece of turn-local content goes through the provider's documented per-turn channel and is never
   stored inside the turn's messages. Turn-local content is the anchor, the behaviour hints, the awaiting-answers part,
   turn events, engine notes and the hints in a tool result's `guidance` field. History holds only the owner's words,
   the calls, the tool results without hints, and the answers. This keeps the owner's rule that cards are not stored.
   **Why the channel, beyond the cache (owner, 2026-12-08):** turn context written by code belongs in the role the
   provider gives to the developer's instructions — a turn-scoped `role: "system"` message on Claude, a developer-level
   instruction on OpenAI — not inside the owner's user message. The model then knows by role what is the owner's words
   and what is guidance from the system, instead of relying on a heading or a key inside the user's text.

## 3. What the providers' documentation says

Each rule below was read on the provider's own pages on 2026-12-08. Where a rule contradicts what the PoC assumed, the
row says so (summary in §14).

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
| `reasoning.context` | `api/docs/guides/reasoning`: `auto`, `current_turn`, `all_turns`; "GPT-5.6 models and GPT-6.1 Sol support this value"; the response echoes the effective mode. |
| From GPT-6.2 a prefix change drops reasoning | Same page: "Starting with 6.2, reasoning items with … a modified conversation history (the prefix) will also be removed." `api/docs/guides/keep-prefix-unchanged` lists "shortening a tool result, rewriting a developer message, replacing older turns with a summary". |
| The per-turn channel depends on the model | `api/docs/guides/keep-prefix-unchanged`: "Put reusable instructions in the first `developer` message … append a _new_ `developer` message at the end … For models starting with GPT-6.2, use top-level `instructions` for turn-scoped developer messages. The API appends these messages after `input` and bills their tokens at the uncached input rate." `api/docs/guides/prompt-caching`: "They do not carry over with `previous_response_id`." On earlier models a change of `instructions` is a prefix change. |
| Caching | `api/docs/guides/prompt-caching`: "Cache reuse requires the entire rendered prefix to match"; minimum 1,024 tokens on GPT-5.6+; explicit `prompt_cache_breakpoint: {"mode": "explicit"}`, up to four writes; implicit mode breaks at "the last tool response in a consecutive group of tool responses". |

### 3.3 Gemini API, generateContent (ai.google.dev)

| Rule | Source and words |
|---|---|
| Return the model's content whole | `gemini-api/docs/thinking?generate-content=true`: "Return the entire response with all parts back to the model in subsequent turns." "Don't concatenate parts with signatures together." |
| Signatures validated in the current turn only | `gemini-api/docs/thought-signatures?generate-content=true`: "Only current turn is required; we don't validate on previous turns." The first `functionCall` of each step of the current turn without its `thought_signature` is a 400. |
| Implicit caching | `gemini-api/docs/caching?generate-content=true`: minimum 4,096 tokens for Gemini 3.x Flash and Pro; "Implicit caching is opportunistic and offers no guaranteed retention window or cost savings." Stripping signatures is said to invalidate prefix matching only on the Interactions API page; for generateContent it follows from "matches your tokenized request from the first token onward". |
| No turn-scoped role | No generateContent page offers a system-like content inside `contents` (roles are `user` and `model`). `system_instruction` is per request but sits at the top of the prefix: "Changing `system_instruction` invalidates the conversation history below it." The documented place for volatile content is the end: "put timestamps, request IDs, and user queries at the end of `contents`" (caching page). |

### 3.4 What follows for option B

| Provider | Turn-scoped channel that keeps turn-local content out of later turns | Option B holds? |
|---|---|---|
| Claude (adaptive thinking models) | `role: "system"` with `clear_at: "next_user_message"`; the bytes are stored and re-sent, they never render again and cost nothing | Yes in meaning; the cleared bytes must be stored (§13 Q1) |
| OpenAI GPT-6.2+ | top-level `instructions` per call; never part of `input` | Yes, fully |
| OpenAI before 6.2 (every OpenAI model in `MODEL_TIERS` today, `src/adapters/CLAUDE.md` "GPT-6.2+ puts top-level `instructions` after `input`") | none: an appended developer message stays in the history | No (§13 Q3) |
| Gemini | none: volatile content goes at the end of the last user message, which later turns re-send | No (§13 Q3) |
| Grok | not verified; no project runs on it by default | Out of scope: text form |

**Therefore native history is stored and replayed only where option B holds**: Claude now, OpenAI when a GPT-6.2+
model enters `MODEL_TIERS`. Every other provider keeps today's text form and today's request bytes. This is decision 1
read together with decision 4: storing native turns on a provider whose documentation offers no turn-scoped channel
would either break B or store a form the documentation calls a prefix change.

## 4. Current state (verified in code)

**Where turn-local content is produced** (every producer, `main` 3c099dfcd):

| # | Producer | Where | What it is |
|---|---|---|---|
| P1 | Turn anchor (+ the persona block on Claude) | `src/agents/core/smart_response_agent.py:772-776`; `ClaudeAdapter._add_persona_anchor`, `src/adapters/claude_adapter.py:962-998`; OpenAI lifts it into the leading developer item, `src/adapters/openai_adapter.py:239-283` | constant per generation |
| P2 | Turn note (reminders, blueprint tail, project reminder, the pilot's note pointers) | `smart_response_agent.py:866-872` (`project_turn_note_header`, `keyed_header`) | per turn |
| P3 | Inbox part (header + the items handed to the project) | `smart_response_agent.py:877-883`; its record `inbox_note` heads the stored tool activity, `:1085-1093` (`src/domain/project_inbox_texts.py:103-108`) | items are third-party text in the untrusted wrapper |
| P4 | Awaiting-answers part | `smart_response_agent.py:885-902`, re-rendered `:941-946` | per turn |
| P5 | Running-jobs note | `smart_response_agent.py:904-907` | per turn |
| P6 | Daily email review block (a background run in a workroom) | `smart_response_agent.py:916-918` | third-party mail |
| P7 | Turn event (`TurnEvent`, set only by `notify`; the pilot's event pointers) | `smart_response_agent.py:920-922`, `_with_turn_event` `:1175-1194` | background runs |
| P8 | The pilot's placed card bodies (behaviour hints) | `smart_response_agent.py:948-957` (`PlaybookPilot.place`, `src/infrastructure/playbook_pilot.py:239`) | per turn |
| P9 | The `guidance` field of a delegated result (the pilot's in-run hints, `hints_block`, `src/domain/moment_pointer.py:158`) | hook `smart_response_agent.py:965-969`; engine `src/infrastructure/delegation_engine.py:794-846`; written beside `result` by `build_tool_turn`, `src/domain/llm.py:414-416` | per tool result |
| P10 | The pilot's in-run notes (keyed) | `delegation_engine.py:846-847` via `_append_user_note` (`:201-216`) | per tool round |
| P11 | Wrap-up note | `delegation_engine.py:596` | once, near the budget's end |
| P12 | Chat-since note (what arrived while a long turn ran: header + the messages) | `delegation_engine.py:870-890` | others' and the owner's words |
| P13 | A background run's framed alert part | `src/services/user_notification_service.py:960` | background runs |
| P14 | The keep-alive's anchor | `src/agents/project_keepalive_agent.py:172-174` | ping only |

All of them are text parts. P1-P8 end the owner's user message as turn-local parts; P9 sits inside the tool result's
JSON; P10-P12 become parts of the tool-results user message (`_append_user_note` marks them turn-local only when the
message already carries turn-local parts, which a tool-results message never does). None is stored
(`render_tool_activity` renders only `tool_call` / `tool_response` parts and drops `guidance`,
`project_tool_activity.py:54-56`).

**Other code this design meets.**
- History hygiene: `neutralize_history` rewrites system-tag look-alikes in text parts
  (`src/infrastructure/turn_fingerprint.py:25-42`); `sanitize_tool_history` decides by parts, merges consecutive
  same-role messages, drops a user message after a tool-results message and pops a trailing tool-call message
  (`src/domain/tool_history.py:13-53`). Both run on the history before the request (`smart_response_agent.py:754-762`),
  in the fold (`src/agents/project_fold_agent.py:229-239`) and in the keep-alive (`project_keepalive_agent.py:168-171`).
- Adapters replay `raw_content` only as SDK objects: Claude requires an attribute `content`
  (`claude_adapter.py:1033-1042`), OpenAI takes a list of items (`openai_adapter.py:614-618`), Gemini appends the object
  (`src/adapters/gemini_adapter.py:365-366`). Claude sends a tool result as `str(p.tool_response["response"])`
  (`claude_adapter.py:1092-1096`), so the `guidance` field reaches the model inside that string.
- Claude's breakpoints: system static, BP_new on the last user message, BP_prev on the one before, BP_own on the own
  words of the latest marked message (`claude_adapter.py:1161-1197`). Beta headers: `claude_adapter.py:452-458`.
- Claude's same-provider model fallback (`_MODEL_FALLBACK`, `claude_adapter.py:271-275`; applied `:568-603`) retries a
  transient error once on the next model down and is skipped only for `prefill_only`. `BaseAgent._call_llm` bills the
  request's model, not the fallback's (`served_model`, `src/agents/base_agent.py:1040`, `:1257`, `:1308`).
- A request is provider-locked when any message has a tool part or `raw_content` (`base_agent.py:1083-1086`); a locked
  transcript never fails over inside `_call_llm`, and Smart's `execute` rotates the whole run to the next provider
  (`smart_response_agent.py:415-480`).
- The prefix (system, tools, schema) is frozen per generation and keyed by `prefix_key`
  (`src/domain/project.py:521-537`: generation, block stamp, provider, model, thinking effort, `PREFIX_VERSION`, one
  digest of the token template, tools and schema); Smart resolves it after building the history
  (`smart_response_agent.py:924-939`).
- A turn is one JSON document, chunked past `CHUNK_BYTES = 800_000` and refused past `MAX_CONTENT_BYTES` (=
  `MAX_CUT_BYTES`, 9 MiB) (`src/adapters/firestore_project_store.py:74-75`). The export writes only
  `_TURN_CONTENT` (`src/services/user_data_export_service.py:79`).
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
- **a new generation** (the fold's cut): the generation is in the key, so the kept turns replay as text. That is the
  documentation's "remove those turns' thinking blocks" after one's own summary (§3.1); no `drop_block` is needed;
- **a provider or model switch** (decision 2) and a model change by configuration (a new `MODEL_TIERS` entry, the
  `CLAUDE_PERFORMANCE_MODEL` lever): another key, so text;
- **a rotated request** (decision 3): the next provider's frame has another key, so the whole history is text for that
  request;
- **a token upload, a tool switched or a `PREFIX_VERSION` bump** mid-generation: the frame is rebuilt under another
  key, so the earlier turns are text and never meet a changed `system` or `tools`.

**Why it never breaks a prefix check.** For a request of key k, each earlier turn's form depends only on that turn
and k. A native turn of key k was produced by a request of key k, which rendered every turn before it by the same
function; replaying it again under k renders them identically. So every signature meets the prefix it was produced
with, whatever happened in between (a model A, then B, then A again: B's turns are text in every A request, and were
text when A's later turns were produced). Thinking left out is always a whole turn's, never a block in between a turn,
and a text-form turn has no thinking to leave out. The form never depends on time, on another turn's form, or on
anything outside the stored turns and the request's key.

### 5.2 The per-turn channel (option B), per provider

**Claude (native).** Every call of a run ends with one turn-scoped system message:
```json
{"role": "system", "clear_at": "next_user_message", "content": [{"type": "text", "text": "…"}]}
```
placed after the request's last user message (the owner's words, or the latest tool results), with the beta header
`mid-conversation-system-clear-at-2026-08-21`. It renders for that call only: the next call's tool-results message
clears it (§3.1). Its bytes are recorded with the turn and re-sent verbatim by every later request, where they render
nothing and cost nothing (§3.1, "Resend cleared messages verbatim"); no breakpoint is ever placed on it.

Because each call clears the previous call's message, the text in force must be sent again on each call: **each
call's message carries every turn-local part of the run so far, in the order they arose** (P1-P5, P8 first, then per
tool round P9-P12). That is what the model sees today, where those parts stay in the user messages for the whole run.
Cost: the message is past the last breakpoint, so it is billed as uncached input on every call (§12); the Sonnet 5.5
caveat on reminders after every tool result is §13 Q2.

**The key leaves the text.** In the system role the role itself says the text is code's, so the turn-local text in
this channel is not keyed (`wrap_system`, `keyed_header` are not applied; Smart and the engine read
`turn_scoped_channel`, §5.4). This is also what keeps the provenance key out of storage: the cleared messages are stored
(above), and the key may never reach a stored turn (`decisions/project_provenance_key_per_generation.md`). The
fingerprint protocol token gains one sentence that a turn-scoped system message is the system's own voice (token
upload with S3).

**OpenAI GPT-6.2+ (native, S7).** Each call sends the same text as top-level `instructions`, which the API places after
`input`, bills uncached and never carries into later requests (§3.2). Nothing turn-local enters `input`; nothing is
recorded. The anchor and the persona block stay in the leading `developer` item, which is stable per generation and the
documented place for reusable instructions; the system prompt moves into that item with an explicit breakpoint on its
static part, as `src/adapters/CLAUDE.md` already requires before any 6.2+ model enters `MODEL_TIERS`.

**Gemini, Grok, OpenAI before 6.2 (text form).** No change: the turn-local parts stay trailing parts of the owner's user
message and of the tool-results messages, keyed, with today's bytes; no native record is stored. Gemini's documentation
has no turn-scoped content and puts volatile text at the end of the last user message (§3.3); an earlier OpenAI model's
appended developer message stays in the history (§3.2).

### 5.3 Where each turn-local producer goes

Reason for every row: code's turn context reaches the model in the role meant for the developer's instructions, the
owner's words stay alone in the user role (decision 4), and data written by others never goes into a system role
(Claude: "Untrusted text … goes only in `tool_result` blocks, never in a system message"; Sonnet 5.5 may read user
words in a system message as an injection, §3.1).

| # | Producer | Claude native | OpenAI 6.2+ native | Text-form providers |
|---|---|---|---|---|
| P1 | Turn anchor + persona block | turn-scoped system message, unkeyed | leading `developer` item (stable, cached; as today) | as today |
| P2 | Turn note + note pointers | turn-scoped system message | `instructions` | as today |
| P3 | Inbox header | turn-scoped system message | `instructions` | as today |
| P3 | Inbox items | **stored** user part after the owner's words: the existing record (`inbox_note`), which holds each item's text in its untrusted wrapper; it replaces the live list (the model reads the items once) | same, a stored user item | as today (list turn-local, record at the head of `prompt_text`) |
| P4 | Awaiting-answers part | turn-scoped system message | `instructions` | as today |
| P5 | Running-jobs note | turn-scoped system message | `instructions` | as today |
| P6 | Email review block | background run: text form in this RFC (§5.10) | same | as today |
| P7 | Turn event + event pointers | background run: text form (§5.10); when background turns go native, the header in the system message and the owner-facing lines likewise | same | as today |
| P8 | Placed card bodies (behaviour hints) | turn-scoped system message | `instructions` | as today |
| P9 | `guidance` of a delegated result | taken out of the tool result; a line in the turn-scoped system message naming the call it belongs to (tool name and its order in the run). The stored `tool_result` is exactly what was sent | same, in `instructions` | as today (field inside the result) |
| P10 | Pilot in-run notes | turn-scoped system message | `instructions` | as today |
| P11 | Wrap-up note | turn-scoped system message | `instructions` | as today |
| P12 | Chat-since note | header: system message; the messages themselves: a **stored** user text block after the last `tool_result` (Claude's documented place for "user words typed during a tool loop") | header: `instructions`; messages: a stored user item after the outputs | as today |
| P13 | Background framed alert | background run: text form | same | as today |
| P14 | Keep-alive anchor | not sent (§5.8) | — | as today |

P3's items and P12's messages are not turn-local in this design: they are input the turn answers, so they are stored
with the turn exactly as sent, as Claude's documentation asks for context code adds to a message. Neither carries a
hint or a card.

### 5.4 Domain and port changes

- **`MessagePart.turn_local` stays the one marker.** Smart and the engine keep producing turn-local parts at the places
  they produce them today; the adapter decides where they go. In native mode the engine marks P9-P12 turn-local too:
  `_append_user_note` gains the native flag, and the `result_guidance` hook's guidance becomes a turn-local part after
  the tool-results message instead of a field of the result (`build_tool_turn` is called without it). P3's record and
  P12's messages are added unmarked. Nothing is keyed in native mode (§5.2).
- **`LLMPort.turn_scoped_channel(model_name) -> bool`** (default False; Claude True for the adaptive-thinking models,
  OpenAI True from GPT-6.2; proxies forward it, as they forward `cache_keepalive_s`). REQ-ARCH-13: Smart reads the
  capability, never a provider name.
- **`LLMPort.native_turn_record(run: List[Message], closing: List[ToolOutcome]) -> Optional[List[dict]]`**: the turn's
  native tail as provider wire JSON, computed by the same converter the adapter sends with, from the run's messages (the
  live owner message with its turn-local parts, then everything the engine appended) and the closing results (§5.5);
  `cache_control` stripped. None when the adapter cannot record it (the caller then stores text only). The wire test
  pins it: the record, joined as sent (§5.9), equals the messages of the run's last request after the owner's words,
  plus the final assistant message (the PoC's `sdk_dump_equals_sent`).
- **Adapters accept their own wire JSON as `raw_content`** (a `dict` for Claude and Gemini, a `list` for OpenAI) and send
  it verbatim; a message whose `raw_content` is such JSON carries `parts=[]`.
- **`LLMResponse.served_model`**: the model that answered, set by each adapter (Claude: the fallback's name after
  `_MODEL_FALLBACK`). Smart stores a native record only when every call of the run was served by the frame's model
  (§5.6). `BaseAgent._call_llm` bills it too (today the Claude fallback is billed at the primary's price; a side fix).
- **`NativeTurn`** (`src/domain/native_turn.py`, pydantic): `provider`, `model`, `prefix_key`, `format` (1), `messages:
  List[Dict[str, Any]]` (opaque wire JSON). `ProjectTurnDraft.native: Optional[NativeTurn] = None`, allowed on an
  answered owner turn only (validator in `_by_kind`, `project.py:428-442`).
- **`with_native(history, turns, key) -> List[Message]`** (domain, pure): swaps the text-form model message of each turn
  whose `native.prefix_key == key` for its native tail. Turns are known by position: `turns_to_history` returns, beside
  the messages, the index of each answered owner turn's model message.

### 5.5 The stored shape

One field per owner turn inside the existing turn JSON, next to the text form, which stays (`prompt_text`,
`tool_activity`, `answer`: the fold's turns block, the archive, the export and every other reader read text):

```json
"native": {
  "format": 1,
  "provider": "claude",
  "model": "claude-sonnet-5-5",
  "prefix_key": "[[4, \"4\", \"claude\", \"claude-sonnet-5-5\", \"medium\", 9], \"…32 hex…\"]",
  "messages": [ …the tail, wire JSON… ]
}
```

`messages` is the tail after the owner's own-words message, which stays rendered from `text`, `text_parts` and
`message_at` as today (byte-stable since PROJECT_CHANNELS_RFC §5.3, delta 2026-12-03; keeping it out avoids a second copy
that `sanitize_tool_history` may have merged with a member message or the thread note). For the garden-shed project,
the owner asks "Which roofer should we book, given the rain at the weekend?" and Smart reads the quotes registry once:

| Claude tail | OpenAI 6.2+ tail |
|---|---|
| `user` — the inbox record, when items were shown | `user` item — the inbox record, when items were shown |
| `system` `clear_at` — call 1's turn context | (none: `instructions`) |
| `assistant` — `thinking`…, `text`, `tool_use workspace(view quotes)` | `reasoning` (with `encrypted_content`), `function_call` |
| `user` — `tool_result` (the 240 / 310 EUR quotes, as sent) | `function_call_output` (as sent) |
| `system` `clear_at` — call 2's turn context (the same parts, plus P9-P12 of round 1) | (none) |
| `assistant` — `thinking`…, `tool_use deliver_response` | `reasoning`, `message` (the answer's JSON) |
| `user` — the closing `tool_result` of every `tool_use` in the final message | (none) |

**The closing results (Claude).** Smart's answer on Claude is the `deliver_response` tool call
(`decisions/claude_deliver_response_string_tool.md`), and the next user message must open with its `tool_result`
(§3.1). The record ends with one user message holding a `tool_result` for every `tool_use` of the final assistant
message: for `deliver_response` a constant `Tool note: delivered to the owner.` (`src/domain/native_turn.py`; a code
text that never claims the system's voice), for a working tool co-emitted with it
(`decisions/terminal_tool_co_emitted_calls.md`) the result the engine dispatched (the engine returns them,
`DelegationResult.closing_results`). This message is part of the turn; the next request's first user content follows
it, and the adapter joins them into one user message, as the API would (§3.1). The fold's final message and the
keep-alive meet it the same way.

**Size.** A native tail was 1.6× to 2.3× the text form in the PoC. The turn document's existing chunking holds it; when
the turn with its native record would pass `MAX_CONTENT_BYTES`, the native record is dropped and the turn is stored as
text only (logged `native=dropped:size`), never refused: losing the cache once beats losing the turn. A file a tool
returned (an image, a PDF page as base64 inside a `tool_result`) is recorded as sent and is then re-sent, cached, by
every later request of the generation (§13 Q4).

### 5.6 What Smart and the handler do

1. **Load** the history as today (`_load_conversation_context`, `smart_response_agent.py:743-762`), the text form for
   every turn, plus the turn positions (§5.4). Neutralise and sanitise as today: both run on the text form only.
2. **Lay out turn-local parts** as today (P1-P8). With `turn_scoped_channel(model)` and the switch on, they are unkeyed,
   and P3 is split (header turn-local, record unmarked in a user message of its own after the owner's words).
3. **Resolve the prefix** (`:924-939`). Then `with_native(history, turns, prefix_key(prefix.frame))` swaps in the native
   tails. Native messages never pass through `neutralize_history` or `sanitize_tool_history`: they are the bytes sent
   once already, after both ran on them live.
4. **Run the engine.** Every call is provider-locked from the first (native `raw_content` in the history), so a transient
   error is retried on the same provider and then rotates the whole run (`decisions/transcript_integrity_one_provider.md`;
   today the first call of a turn could still fail over inside `_call_llm`). The rotated run's frame has another key:
   the whole history is text, and its request is today's (decision 3).
5. **Record.** At the end of an answered project owner turn, Smart asks `native_turn_record` when: the switch is on,
   the channel exists for the model, a prefix frame was used, every call's `served_model` equals the frame's model
   (no in-adapter fallback, no failover, no rotation), and the answer is the model's (not the fallback's). The record
   goes into the response metadata under `NATIVE_TURN_METADATA_KEY` with the frame's `prefix_key`.
6. **Store.** `ConversationHandler._save_project_owner_turn` (`src/handlers/conversation_handler.py:1363-1404`) passes it to
   `ProjectSessionService.append_owner_turn`, which stores it in the draft. Unanswered turns, member turns and background
   turns carry none.

### 5.7 Provider and model switch: the fold first (decision 2)

Where a change can come from, and what happens:

| Source | Detected where | What happens |
|---|---|---|
| The owner's switch (the projects specialist's `propose_model`, the click → `ProjectManagementService.apply` → `ProjectCommandService.switch_model`, `project_command_service.py:321`) | at the click, comparing the resolved provider and model of the new setting with the current one | **A provider or model change always takes the `fresh` path**: `pending_execution` plus the `new` fold, which runs on the current setting and whose cut applies the new one (`firestore_project_store.py:916-919`). The "Switch" / "Switch and start fresh" choice of ENG §8 becomes one button for such a change. A thinking-effort change alone switches at once: effort is not part of Claude's prefix check (§3.1), and the cache is rebuilt once either way. |
| A tier change | the same click (the setting is provider + tier + effort) | as above, when the tier resolves to another model |
| Configuration (a `MODEL_TIERS` change at a deploy, the `CLAUDE_PERFORMANCE_MODEL` / `CLAUDE_SMALL_MODEL` levers) | not a switch; the request's frame gets another key | §5.1: earlier turns replay as text, new turns are native under the new key. No fold is forced: the cache is per model and is rebuilt once anyway. Logged `native_key_mismatch turns=n`. |
| Rotation, in-adapter model fallback | per request | §5.6 steps 4-5: text for that request, the turn stored text-only |

The existing safety nets stay as they are: a `fresh` switch whose fold cannot be queued switches at once
(`PROJECT_MODEL_SWITCHED_NOT_FRESH`), and a `new` fold that ends `failed` or `stale_frame` drops the pending switch
(`PROJECT_MODEL_NOT_SWITCHED`). Both are safe under §5.1, which never replays a turn to another key; they only cost the
cache. The switch notice texts change to say that the session is folded before the switch.

### 5.8 The fold and the keep-alive

**The fold** (`ProjectFoldAgent._messages`, `project_fold_agent.py:216-239`) resends the stored frame, so its key is the
key of the generation's native turns: it applies `with_native` after its own hygiene, exactly as Smart does, and its
history is byte-for-byte the next owner turn's. Its final message stays a request-local user message
(`Message.request_local`): it is never re-sent, so it is no turn-local content to move; on Claude it follows the last
turn's closing results. The fold's turns block and the archive keep reading the text form. **Kept turns** replay as text
in the next generation (§5.1); the cut leaves their `native` field in place (unread) or may drop it to save space.

**The keep-alive** (`ProjectKeepaliveAgent._messages`, `project_keepalive_agent.py:156-174`) re-sends the history up to
the point the next turn reads at. Under native replay that point moves: the next turn's previous-user breakpoint (§5.9)
lands on the last user message that ended a request of the previous turn (its last tool-results message, or its own
words when it called no tool). So the ping sends the history through that message, natively, and nothing turn-local
(P14 goes): the request ends with a user message, which the API accepts, and the ping reads exactly the prefix the next
turn reads.

### 5.9 Claude breakpoints in native mode

In native mode the adapter sends consecutive user messages as one user message (the API combines them anyway, §3.1):
the closing results of the previous turn, a member's message, the owner's words and the inbox record travel as one
message, in that order, and "a user message" below means a joined one. With the turn-local parts out of the user
messages, BP_own and BP_new coincide on a turn's first call. The rule becomes:
BP_new on the last block of the last user message; **BP_prev on the last block of the last user message before the last
assistant message** (on a turn's first call: where the previous turn's last request wrote; on a later call: where the
previous call wrote); the system static block as today; never on a turn-scoped message (§3.1). Three breakpoints, one
TTL. A text-form request keeps today's rule (`claude_adapter.py:1161-1197`).

Binding controls: native requests send the beta `thinking-binding-controls-2026-08-01` with
`block_binding.prefix_mismatch_behavior = "drop_block"` (only with adaptive thinking: Sonnet 5.5's `between_tools`
rejects it, §3.1), and log any `input_transformations` at WARNING (`claude_thinking_transformations`). A mismatch is
then a cost (the cache from that block on) and a logged event, never a failed owner turn; tests send `"error"`, so any
prefix break fails them (§10).

### 5.10 Out of scope here

Background turns (P6, P7, P13: reminders, draft events, deliveries into a workroom) stay text: they are rare, each
rebuilds its own cache once already (ENG §1 item 6), and their turn events carry owner-facing lines whose role must be
decided with them. A later slice (S8) can store them natively by the same rule. Member turns are one user message and
never native. The main chat is untouched: no request outside project mode changes.

### 5.11 Billing and observability

- Billing is unchanged in form: usage legs come from the adapter, the cache-read leg grows and the one-hour write leg
  shrinks; the per-call turn-scoped message is an uncached input leg. `served_model` makes the Claude fallback billed
  at its own price.
- `prompt_content` keeps its table and its recording path (`BaseAgent._call_llm`). `request_text` renders a message that
  has no parts and a JSON `raw_content` as that JSON, prefixed `native:` (`_render_messages`,
  `src/adapters/bigquery_prompt_content_adapter.py:38-54`), so a replayed native turn reads as what was sent.
- New log lines: per owner turn `[ProjectTurn] native=<stored|text:reason>` (reasons: `no_channel`, `switch_off`,
  `served_model`, `rotated`, `size`, `record_failed`); per Smart, fold and keep-alive request `native_replay native=n
  text=m` and `native_key_mismatch` when a native turn of the generation met another key; Claude
  `claude_thinking_transformations` (§5.9). ENG §11 (what a project costs) is unchanged.

### 5.12 Migration and the switch

No data migration. Turns stored before the deploy have no `native` field and stay text until the next fold cuts them
away; the generation's first native turn is the first owner turn after the deploy, and the history is then mixed, which
§5.1 handles by construction. `PROJECT_NATIVE_HISTORY` (`os.getenv` at the call sites, a rollback knob; off by default
until S5): off, nothing is recorded and nothing is replayed natively. Turning it off or on mid-generation is safe for the
same reason (the form of each turn is a function of the turn, the key and the switch; turning it off renders every turn
as text, which has no signature to break). The export keeps `_TURN_CONTENT` as it is: the native record is a machine
record, like the request frame, and is never exported (a test pins it). Data deletion removes it with the turn.

## 6. What this RFC changes in PROJECT_CHANNELS_RFC

- §5.2 "Tool activity as text": for owner turns on a provider with a turn-scoped channel, the stored turn also carries
  its native tail, and the history replays it under §5.1. The text form is kept and stays the only form for every other
  reader.
- §5.3 delta 2026-12-03 "the layout of the last user message": in native mode the turn-local parts leave the user
  message for the turn-scoped channel (§5.2), and BP_own folds into BP_new (§5.9).
- ENG §8 "Switch and start fresh": a provider or model change always folds first (§5.7).
- ENG §10 the keep-alive's request (§5.8).

## 7. Rejected alternatives

- **Store the turn-local parts in the user message** (Claude's general advice, "store any context that your code adds").
  It is the cheapest native form, but it breaks decision 4: the cards and hints would render in every later turn.
- **Keep the user message cut to the owner's words and replay the rest natively** (the PoC's `own_words_only`): no better
  than text, and Sonnet 5.5 may refuse it (§1).
- **`drop_block` after a cut for the kept turns:** it keeps their tool blocks, but drops their reasoning on every request
  and invalidates the cache from the first dropped block; the key rule renders them as text instead, which the
  documentation also allows (§3.1).
- **One history per provider, or replaying another model's blocks** (Claude's documentation allows it within Claude: a
  block the new model cannot use is dropped without an error): decision 2 cuts the session instead, and §5.1 covers the
  unplanned case.
- **Drop the in-adapter model fallback for native requests:** the fallback's blocks are simply not recorded (§5.6), so
  the fallback keeps its resilience and the generation keeps its native tails.
- **Native on Gemini and pre-6.2 OpenAI with the turn-local parts stored:** breaks decision 4 (§3.4; §13 Q3).

## 8. Risks

| Risk | What follows | Mitigation |
|---|---|---|
| The `clear_at` beta changes or is withdrawn (`mid-conversation-system-clear-at-2026-08-21`) | a native request gets a 400 ("unknown field") or a changed meaning | `PROJECT_NATIVE_HISTORY=0` turns every request into text at once, consistently (§5.12); the adapter alerts on a 400 that names `clear_at`; a header rename at GA is a code change with a wire test. Same for `thinking-binding-controls-2026-08-01`, whose absence only loses the reporting and `drop_block` (then a mismatch may be a 400 on Sonnet 5.5). |
| Sonnet 5.5 pays less attention to turn context re-sent after every tool result (§3.1) | hints and the anchor followed less | S0 measures it on the shed scenario before any production code; §13 Q2 |
| The per-call channel is uncached | its tokens × calls per turn at the full input price | measured in S0; on the PoC's turn shape the tail's saving is several times larger; the size of P8 cards bounds it |
| A mismatch hides behind `drop_block` | a silent cache and reasoning loss | `claude_thinking_transformations` at WARNING; tests send `"error"` |
| Files re-sent in every later turn | cached input grows by each opened file | §13 Q4; the commit-size rule |
| OpenAI `file_id` references in a recorded tail outlive the file | a later replay is refused | S7 records inline file content only, or stores that turn as text |
| A behaviour change in where the model reads turn context (end of context instead of after the owner's words) | hints weigh more or less than today | S0 eval; the pilot's own measurements |
| Turn-1 failover now goes through rotation (the history is locked from the first call) | the same outcome by another path; a long turn never rotates (`smart_response_agent.py:441-449`) | `decisions/cross_provider_execution_retry.md` updated in S3 |
| A Sonnet 5.5 / Haiku 5.5 / Fable 5.2 block replayed from another organization is dropped (§3.1) | none in production (one organization) | — |

## 9. Data handling

The native record holds what the turn already sent to the provider, nothing more: the owner's tool results, the
model's reasoning as the provider returned it (Claude signatures, OpenAI `encrypted_content`, both opaque), and on
Claude the unkeyed turn context of each call (§13 Q1). It is never shown to the owner, never archived, never exported,
never read by the fold's turns block, and it is deleted with its turn (a fold deletes the folded turns' documents, ENG
§4 step 5). It holds no provenance key (§5.2).

## 10. Tests (per `docs/how_to/ADAPTER_WIRE_TESTING.md`)

**Layer 1, wire tests at the SDK boundary** (`client.messages.stream` kwargs, `client.responses.create` kwargs; never the
port):
- Claude: the turn-scoped message is the last element, `role: "system"`, `clear_at: "next_user_message"`, text only, no
  `cache_control`, no turn key; the beta headers are present only on native requests; a dict `raw_content` is sent
  verbatim; the closing `tool_result` opens the next user message and the next content follows in the same message;
  BP_new / BP_prev positions (§5.9); `block_binding` only with adaptive thinking; a text-form request is byte-identical to
  today's (golden).
- `native_turn_record`, joined as the adapter joins user messages (§5.9), equals the last request's messages after the
  owner's words plus the final assistant message, with `cache_control` stripped, and survives a JSON round trip
  unchanged.
- Two scripted turns on a fake SDK: turn K+1's first request equals turn K's last request up to its last user message,
  byte for byte, then K's cleared message and final assistant message, then the closing results (the cache test the PoC
  made by hand).
- OpenAI (S7): `instructions` carries the turn context; `input` holds no turn-local text; reasoning and call items are
  replayed in order with their ids.

**Layer 2, contract rules** (`tests/contracts/adapter_contracts.py`): a `clear_at` system message is followed by an
assistant message or ends the array; `tool_result` blocks come first in their message; every `tool_use` has a
`tool_result`; no turn key in any `system` message or recorded tail; no `cache_control` on a system message.

**Domain and service units:** the §5.1 rule (`with_native`: key equal, key different, switch off, mixed history, the
A→B→A sequence renders each turn the same for each key); `ProjectTurnDraft.native` validator; store round trip with
chunking; the size fallback; export excludes `native`; `switch_model` takes the fold path on a provider or model change
and switches at once on an effort change; the engine in native mode returns tool results without `guidance` and its
notes turn-local; the fold's and the keep-alive's messages equal Smart's under one key (extend
`tests/unit/agents/test_project_fold_cache_wire.py` and the keep-alive's byte test).

**Live probe (paid, opt-in, `scripts/probes/native_turn_history/`, S0):** Claude Sonnet 5.5 and Opus 5.5, two and three
turns with tools, `deliver_response`, the per-call channel and `prefix_mismatch_behavior: "error"`; asserts cache reads
and empty `input_transformations`. Budget cap $2.

Existing tests: text-form behaviour is unchanged, so no existing assertion changes; a test that fails is handled under
the reviewer rule (root `CLAUDE.md`).

## 11. Slices

Each slice is shippable on its own; nothing replays natively before S5.

| Slice | Content | Done when |
|---|---|---|
| **S0** Probe | the live probe of §10 and a small behaviour eval (the shed scenario: does the model follow the anchor and the placed cards when they come in the per-call system message, on Sonnet 5.5 and Opus 5.5) | probe green; the owner answers Q2 from the eval |
| **S1** Storage | `NativeTurn`, `ProjectTurnDraft.native`, store round trip, size fallback, export exclusion, `with_native` and the turn positions in `turns_to_history`; no writer, no reader | units green; behaviour unchanged |
| **S2** Claude adapter | `turn_scoped_channel`, the per-call system message, dict `raw_content`, the closing results join, the §5.9 breakpoints, binding controls and their log, `native_turn_record`, `served_model`; proxies forward the new methods | Layer 1 and 2 green; no caller sets native mode |
| **S3** Smart and the engine | the producers' relocation (§5.3, §5.4), unkeyed native text, P3 and P12 split, `closing_results`, the record and its storage through the handler, `with_native` after the prefix; the fingerprint token sentence; `decisions/cross_provider_execution_retry.md` and `transcript_integrity_one_provider.md` updated; switch off | integration test of two turns green with the switch on in tests |
| **S4** Fold and keep-alive | §5.8 | their byte tests green under native |
| **S5** On | `PROJECT_NATIVE_HISTORY=1` after one live owner turn and one fold read the cache (prompt_content: the second turn's cache read covers the first turn's tail) | the owner's go |
| **S6** The switch | §5.7: one button folds first for a provider or model change; notices | units green |
| **S7** OpenAI 6.2+ | `instructions` channel, the system prompt in the leading developer item, the record; only together with a 6.2+ model entering `MODEL_TIERS` | wire tests; a live probe |
| **S8** Background turns (optional) | P6, P7, P13 by the same rule | — |

Docs at implementation: `docs/05_building_blocks/project_channels/ENGINEERING.md` (§1 step 4-5, §4, §8, §10, invariants),
`docs/05_building_blocks/smart_orchestrator/ENGINEERING.md` (Flow 6), `src/adapters/CLAUDE.md` (turn-local parts,
breakpoints, the betas), `docs/08_concepts/DATABASE_SCHEMA.md` § 3.8 (the `native` field), the three decision records
named in S3, a new decision record for the key rule (§5.1), and a "Delta" note in PROJECT_CHANNELS_RFC §5.2 pointing
here.

## 12. Cost shape

Per owner turn on Claude, with T the tokens of the previous turn's tail, C the tokens of the per-call turn context and
n the calls of the run: today the first call writes T at the one-hour price (2× input); native reads it (0.1×) and pays
C × n at the input price instead of writing and then reading C once. On the PoC's turn shape (T ≈ 5k, C below 1k, n = 3)
the input cost of turn 2's first call fell from $0.0197 to $0.0039. A large T (tool results of tens of thousands of
tokens) and a small C is where native replay pays most; a large C (many placed cards) and a long run is where it pays
least. S0 measures C on the pilot's real card sizes.

## 13. Open questions for the owner

**Q1. Claude's cleared messages must be stored.** The documentation requires re-sending a cleared turn-scoped message
verbatim (§3.1); dropping it breaks every later thinking block. So the turn context of each call (the anchor, the turn
note, the cards) is stored inside the native record, though it never renders again and costs nothing.
- (a) Accept: it is stored only inside `native` (never in `prompt_text`, `tool_activity`, the archive, the export or the
  fold's turns block), unkeyed, and the model never reads it again. **Recommended**: decision 4's purpose (the model
  never re-reads a card) holds; only the bytes are kept.
- (b) Refuse: no native history on Claude; the gain is lost.

**Q2. What each call's turn context carries on Claude.** The channel clears at every tool round (§3.1).
- (a) Every turn-local part of the run so far, on every call: what the model sees today; uncached C × n; Claude advises
  against reminders after every tool result on Sonnet 5.5. **Recommended if S0's eval shows no loss of attention.**
- (b) The run-level parts (P1-P5, P8) on the first call only, then only what a round adds (P9-P12): cheaper and follows
  the Sonnet 5.5 advice; the model keeps its first call's reasoning (kept thinking) but no longer reads the anchor and
  cards after the first round. **Recommended if S0 shows (a) loses attention on Sonnet 5.5.**

**Q3. Providers without a turn-scoped channel** (Gemini; OpenAI before GPT-6.2, which is every OpenAI model in the
tiers today).
- (a) Text form, as today, until the provider documents a channel (OpenAI: with the first 6.2+ model). **Recommended**:
  decisions 1 and 4 cannot both hold there, and Gemini's caching is opportunistic anyway (§3.3).
- (b) Native with the turn-local parts stored in the history, as those providers' documentation recommends (OpenAI: an
  appended developer message; Gemini: the end of the last user message): the cache gain, at the price of decision 4.

**Q4. Files inside tool results.** A native tail carries what was sent, an opened image or PDF page included, so it is
re-sent (cached, at about a tenth of the input price) by every later request of the generation; today the text form
drops it after its turn.
- (a) Keep them: the documented form, and the turn's later answers can still see the file. **Recommended.**
- (b) Store a turn whose tool results carry a file as text only: those turns lose native replay.

## 14. Findings against the PoC's assumptions

- Claude's turn-scoped message is cleared by the next user message, a tool-results message included, so it lasts one
  call, and its bytes must be stored and re-sent (§3.1). The PoC tested neither the channel nor its clearing; it stored
  the turn-local parts inside the user message.
- OpenAI's turn-scoped channel is top-level `instructions` only from GPT-6.2; before it, the documented developer
  message at the end stays in the history (§3.2).
- Gemini documents no turn-scoped content; stripping signatures is said to break prefix matching only for the
  Interactions API (§3.3).
- The 400 for a `function_call` sent without its reasoning item is not in OpenAI's documentation (community reports
  only); the documented rule is to pass reasoning back with the calls.
- Claude's organization binding covers Sonnet 5.5, Haiku 5.5 and Fable 5.2, not Opus 5.5 (§3.1).
- The PoC's turns ended in a plain answer, not `deliver_response`; the closing results (§5.5) are untested until S0.
