# RFC: Native turn history on OpenAI GPT-6.2+ — a project turn replayed as it was sent

**Status:** Proposed, rev 3 (2026-12-08), stage: spec, minimal scope chosen by the owner. Not built. One PR.
**Supersedes:** `PROJECT_CHANNELS_RFC.md` §5.2 "Tool activity as text" for project owner turns served by a model of
`_INSTRUCTIONS_AFTER_INPUT_PREFIXES`; the text form stays stored and stays the form every reader but the replay reads.
**Related:** `PROJECT_CHANNELS_RFC.md` §5.2-§5.4, `docs/05_building_blocks/project_channels/ENGINEERING.md`,
`src/adapters/CLAUDE.md` ("GPT-6.2+ puts top-level `instructions` after `input`", #694),
`decisions/transcript_integrity_one_provider.md`, `docs/how_to/ADAPTER_WIRE_TESTING.md`.
Line numbers are as of `main` 3edcba654. Examples use the invented "Dry garden shed" project.

## 1. Problem

A project turn is stored and replayed as text: `turns_to_history` (`src/domain/project.py:585-603`) sends each past
owner turn as the owner's words plus one model message, `prompt_text`, rendered from the tool activity as
`Tool call:` / `Tool result:` lines (`src/domain/project_tool_activity.py:45-63`). The run itself sent native items.
So turn K+1 does not send what turn K sent, and the provider's prefix cache stops at turn K's owner words.

On the first GPT-6.2 Sol project turns (the project default, `openai · performance · high`) each turn's first call
read the cache exactly to the end of the previous turn's owner words and stopped where that turn's first turn-local
part (the awaiting-answers list) had sat; the previous turn's whole tail was paid uncached. Calls inside a run read
everything before them, because there the turn-local parts stay where they were sent.

PoC (2026-12-07, synthetic data, the repo's real adapter): turn 2's first call read 6.7k tokens with the history
replayed as text and 9.6k with turn 1's items replayed as sent. Replaying the items without their reasoning read
6.7k, and with the items' ids kept it was refused with a 400. A JSON round trip of the stored items was equal to what
was sent, and replaying it read the cache. Claude and Gemini showed the same gap; they are out of this scope (§7).

## 2. Owner decisions (2026-12-07, 2026-12-08)

1. Store each project turn's history in the provider's native form, as its documentation recommends; replay it
   natively to the same model; everything else stays text.
2. Code's turn context goes to the provider's per-turn channel, never into the turn's stored items, so cards and hints
   are never stored (delta, 2026-12-23: a project type may ask that its hints stay in the talk; they are then kept apart
   from the turn and its items, `decisions/hints_stay_in_the_talk.md`). On OpenAI GPT-6.2+ that channel is top-level `instructions`; it is also the developer's role, so
   the model tells the owner's words from the system's guidance by role, not by a heading inside the user's text.
3. Automatic provider rotation on an error falls back to the text form for that request.
4. Minimal scope: OpenAI models of `_INSTRUCTIONS_AFTER_INPUT_PREFIXES` only (`src/adapters/openai_adapter.py:171`,
   today `gpt-6.2-sol`); one PR.

## 3. What OpenAI's documentation says (read 2026-12-08)

| Rule | Source and words |
|---|---|
| Replay every output item, in order | `developers.openai.com/api/docs/guides/reasoning`: "include the original input and all output items from each response in the input of the next request. Keep those items in their original order." `encrypted_content` is returned by default in stateless mode. |
| Reasoning travels with its calls | `…/guides/function-calling`: "any reasoning items returned in model responses with tool calls must also be passed back with tool call outputs." |
| From GPT-6.2 a prefix change drops reasoning | `…/guides/reasoning`: "Starting with 6.2, reasoning items with … a modified conversation history (the prefix) will also be removed" (reported as `prefix_mismatch` in `input_transformations`). |
| The per-turn channel | `…/guides/keep-prefix-unchanged`: "For models starting with GPT-6.2, use top-level `instructions` for turn-scoped developer messages. The API appends these messages after `input` and bills their tokens at the uncached input rate." `…/guides/prompt-caching`: "Use top-level `instructions` for developer guidance that applies only to the current request." Probed 2026-12-08 on `gpt-6.2-sol` and `gpt-6.2-astra`: rendered after `input`, never cached (`openai_adapter.py:165-170`). |
| Caching | `…/guides/prompt-caching`: "Cache reuse requires the entire rendered prefix to match"; in implicit mode a request also checks "up to 20 earlier eligible message endings", which is how the next turn finds the end of the previous turn's last tool output. |

## 4. Design

### 4.1 The adapter swap: turn context into `instructions`

On a model of `_INSTRUCTIONS_AFTER_INPUT_PREFIXES` the adapter sends no `instructions` today and puts the system
prompt in the leading `developer` item (`openai_adapter.py:363-368`, `:394-395`). The swap: **every turn-local part goes
into top-level `instructions`, in the order it arose, and none into an `input` item.** That covers the anchor and the
persona block (today lifted into a `developer` item, `:256-291`, `:341-361`), the turn note with the pilot's pointers,
the placed cards, the awaiting-answers part, the running-jobs note (today a separate user item after the own words,
`_convert_input`, `:654-665`), and the engine's notes and hints, which today sit inside the tool-results message:
- the `guidance` field of a delegated result (`src/domain/llm.py:419-421`, filled by the hook
  `src/infrastructure/delegation_engine.py:794-845`) becomes a turn-local part naming the call it belongs to, so the
  `function_call_output` holds the result alone;
- the pilot's in-run notes and the wrap-up note (`delegation_engine.py:846-847`, `:596`, via `_append_user_note`,
  `:201-216`) are marked turn-local in project mode.

Each call's `instructions` carry every turn-local part of the run so far, so the model sees what it sees today, where
those parts stay in the messages for the whole run. They stay keyed as today: `instructions` are never stored, so the
key never reaches storage. Third-party text is not instructions: the inbox items and the messages that arrived during a
long turn (`delegation_engine.py:870-890`) stay user items, as today and unstored; a turn that carries them reads the
cache only up to its own words once. A run's event that holds outside text (`TurnEvent.outside`, a course's call
review) stays a user item too.

Every other model and provider keeps today's bytes (`tests/unit/adapters/openai_pre_6_2_layout_payloads.json`).

### 4.2 Storage

For a project owner turn served by such a model, Smart asks the adapter for the turn's native items and the handler
stores them on the turn, next to `prompt_text`:

```json
"native": {"provider": "openai", "model": "gpt-6.2-sol", "items": [ …wire JSON… ]}
```

`items` are, in order, each call's response `output` items (`reasoning` with `encrypted_content`, `function_call`,
`message`) and the `function_call_output` items as sent, without the turn-local text (§4.1), which is never part of
them. The owner's own words stay rendered from `text`, `text_parts` and `message_at` as today. A turn whose run rotated,
or any of whose calls another provider answered, stores no `native`: `native_items` returns None when a model message
of the run does not carry this adapter's item list, and Smart does not ask after a rotation. A turn whose document would
pass `MAX_CONTENT_BYTES` (`src/adapters/firestore_project_store.py:75`) with its items is stored as text only. Files a
tool returned are recorded as sent (inline base64, `_file_input_part`, `:818`).

### 4.3 Replay

`turns_to_history` attaches a turn's stored `native` to its model message (`Message.native`, in memory only, never
dumped). **The OpenAI adapter sends a model message's `native.items` in place of its text when `native.model` equals the
request's model and the model has the channel; every other adapter and every other model ignores the field and sends
the text, as today.** The decision lives where the model knowledge lives (REQ-ARCH-12/13), and needs no switch:
- a model switch, a configuration change of the tier's model, or a cross-provider failover sends text;
- `Message.native` is not `raw_content`, so a history with stored items is not provider-locked
  (`src/agents/base_agent.py:1083-1086`): the first call of a turn still fails over as today, and the other provider
  reads text (decision 3);
- kept turns after a fold are replayed natively under a new system prompt; GPT-6.2 then drops their reasoning items
  (`prefix_mismatch`), which is no error, and the cache restarts at the new generation anyway.

The fold and the keep-alive render their history through the same `turns_to_history`
(`src/agents/project_fold_agent.py:216-239`, `src/agents/project_keepalive_agent.py:156-174`) and send it with the
frame's model, so they replay natively. This is required, not an extra: a keep-alive that sent text would differ from
the next turn's prefix from the first native turn on, miss, and end its chain. The keep-alive also keeps the pinged
turn's native items up to its last `function_call_output`, the input of that turn's last call, so the ping keeps warm
the entry the next turn reads (`ProjectKeepaliveAgent._messages`); a turn with no native record is pinged as before. What the fold
reads as content (its turns block, the archive), the export (`_TURN_CONTENT`, `src/services/user_data_export_service.py:79`)
and every other reader keep reading the text form.

### 4.4 Code changes (the one PR)

| Where | Change |
|---|---|
| `src/domain/llm.py` | `NativeItems` (`provider`, `model`, `items: list`); `Message.native: Optional[NativeItems] = Field(None, exclude=True)` |
| `src/domain/project.py` | `ProjectTurnDraft.native` (an answered owner turn only, checked in `_by_kind`, `:428-442`); `turns_to_history` attaches it |
| `src/ports/` (`LLMPort`) | `native_items(run: List[Message], model_name) -> Optional[list]`, default None; proxies forward it |
| `src/adapters/openai_adapter.py` | §4.1 for the tuple's models; `native_items` (the run's output items dumped `mode="json", exclude_none=True`, the outputs converted by the same `_convert_input`); `_convert_input` takes the request's model and extends `native.items` per §4.3 |
| `src/infrastructure/delegation_engine.py` | in project mode the guidance becomes a turn-local part and the notes are marked turn-local (text-form requests keep today's bytes) |
| `src/agents/core/smart_response_agent.py` | at the end of a project turn (`:1076-1079`), when no rotation happened, put `native_items` into the metadata |
| `src/handlers/conversation_handler.py:1363-1404`, `src/services/project_session_service.py:116-133` | pass and store `native` |
| `src/adapters/bigquery_prompt_content_adapter.py:38-54` | render a message's `native.items` as JSON, prefixed `native:`, and the call's `instructions`, so `prompt_content` shows what was sent |

## 5. Tests (per `docs/how_to/ADAPTER_WIRE_TESTING.md`)

- Wire, at `client.responses.create`: on `gpt-6.2-sol` every turn-local part is in `instructions` and none in `input`;
  the `function_call_output` carries no `guidance`; pre-6.2 payloads and `test_openai_instructions_layout_wire.py` stay
  green unchanged.
- Wire: a model message with `native` of the request's model is sent as its items verbatim; of another model, as text;
  Claude, Gemini and Grok ignore it.
- `native_items` equals what the run sent (outputs and items), and survives a JSON round trip unchanged.
- Two scripted turns on a fake SDK: turn K+1's `input` equals turn K's last `input` followed by K's final output items,
  byte for byte, up to K+1's own words (the cache test the PoC made by hand).
- Domain: `ProjectTurnDraft.native` validator, store round trip with chunking, the size fallback, no `native` after a
  rotation or a failover, the export without `native`; the keep-alive's and the fold's history equal Smart's.
- Contract (`tests/contracts/adapter_contracts.py`): every `function_call` has its reasoning item and its output; no
  turn-local text in `input` on a model with the channel.

Pre-6.2 and text-form requests keep their bytes (the pinned payload fixture). The tests that pin a 6.2 project turn's
layout, a pilot note's turn-local mark and the keep-alive's cut change with §4.1 and the ping fix; each such change
goes to the reviewer (root `CLAUDE.md`).

## 6. Risks

- **The turn context is billed uncached on every call** (the documented cost of the channel). On a run with large
  placed cards and many calls the saving shrinks; `prompt_content` shows both legs.
- **A byte drift in stored items** (an SDK upgrade changing the dump) drops reasoning on 6.2 and costs the cache, never
  a 400; the two-turn byte test pins it.
- **Files re-sent in every later turn** of the generation, cached.
- **The turn context moves from after the owner's words to the end of the context**: hints may weigh differently than
  today; the pilot's own measurements watch it.

## 7. Later (out of this scope)

- **Claude:** the turn-scoped `role: "system"` message with `clear_at: "next_user_message"` (beta), whose bytes must be
  stored and re-sent.
- **A provider or model switch folds first** instead of replaying the old turns as text.
- **Background turns** (reminders, draft events, deliveries into a workroom) stored natively.
- **The S0 eval:** every call's turn context in full against only what each round adds, by behaviour and cost.
