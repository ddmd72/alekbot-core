# RFC: Project inbox — handing information to a project without writing its files

**Status:** Draft (2026-12-04), for the owner's review. Not built.
**Related:** `PROJECT_CHANNELS_RFC.md` (sessions, generations, the fold, the cache layout),
`docs/05_building_blocks/project_channels/ENGINEERING.md` (the map, cited below as ENG §n),
`MCP_MEMORY_SUBMISSIONS_RFC.md` and `decisions/memory_inbox_external_submissions.md` (outside items, one owner check
each), `AGENT_SKILLS_RFC.md` (how the owner's skills reach Smart), `SYSTEM_TURN_FINGERPRINT_RFC.md` (code text never
claims the system's voice), `decisions/external_task_voice_entry.md` (an entry set by code, never by a model).
`decisions/` = `docs/04_solution_strategy/decisions/`. Line numbers are as of `main` 0a0221875; where this text and the
code differ once built, the code is the truth.

## 1. Problem

Today the owner says in his main chat "put this into the garden-shed project", and Smart there writes the project's
files with its `workspace` tool: nothing stops a model command from outside the workroom from changing
`projects/garden-shed/` (`src/domain/workspace.py:134-152` refuses only `rules.md` and the fold-owned files). That
breaks the project's one-writer model: the project's conversation never hears of the change, the fold of the
workroom's session does not know why a registry moved, and a voice call or another project's channel can rewrite a
project the owner is not looking at. The owner decided (2026-12-03) that only the project's own channel writes its
files; what other places want to hand to a project goes into its **inbox**, and the project handles it when the owner
next comes. This RFC designs that inbox, the gate that makes it the only way in, and the sending path.

## 2. Owner decisions (binding)

From the 2026-12-03 discussion (alek-ops design `project_inbox.md`):
- **Only the project's own channel writes the project's files**, plus the project's own background work (the fold, a
  module attach). The main chat, other projects' channels and the voice companion read them, never write.
- **What other places want to hand to a project goes into its inbox.**
- **No wake-ups.** An item never starts a project turn ("otherwise I would be waking it up… paying money just for the
  wake-up", the owner's words, translated). The project handles its inbox on the owner's first turn there, together
  with what he came to say.
- **A general session-to-session bus** is the liked end state, deferred; the inbox is shaped so that a later bus treats
  a project as one kind of addressee.

From 2026-12-04, in the owner's words (translated): "Definitely through the projects specialist… why a tool? We have
an agent, an intent. This is not even about the cache, it is about the consistency of the orchestrator's behaviour. The
projects specialist should handle all of these matters." Therefore:
- **No new top-level tool anywhere in Smart.** Sending goes through the existing projects specialist and its intent
  `manage_project` (`src/agents/projects_agent.py`, `src/infrastructure/agent_manifest.py:755-781`): Smart delegates;
  the specialist owns all project routing, resolves the target and writes the item; code sets its provenance.
- The main chat's cache is not a question for the sending path: the delegate tool's declaration changes once at deploy
  (§4.4). Whether the main prompt names the projects at all is a separate question (§4.9, owner question 7).

Requirements carried from the project channels design (each cited where it is met):
- **R1 Cache layout.** Items enter the owner's turn only as a turn-local part after his own words
  (`MessagePart.turn_local`, `src/domain/llm.py:200`; `src/adapters/CLAUDE.md` "Turn-local parts"): never the system
  prompt, the request frame or the stored bytes before the breakpoint. How a handled item is recorded is decided
  explicitly (§4.6).
- **R2 Never the owner's words.** Provenance is code-set; an item is never stored as an owner turn; like the thread
  note (`src/domain/project_thread_note.py`) it has no seq, no owner mark, no fold `turns` line, and a decision
  quoting it is refused.
- **R3 The main chat stays untouched** in its prompt and its session: nothing it sends lands in a user-role message of
  the main session (the consolidator reads every user message as the owner's words).
- **R4 The gate** sits in `parse_workspace_path`, keeps the project's own background work writing, ships with the
  inbox, never before.
- **R5 Spend.** Inbox handling in an owner turn is `turn` spend through the `history_session_id` tag (ENG §11); any
  new background job gets its own tag kind (this design adds none).
- **R6 Notices** of a project go to its channel, never the main chat (a project turn's notices follow its origin channel: ENG §1 step 8).
- **R7 The reverse direction** (a morning digest of project activity into the main chat, from `log.md`) reuses the
  provenance and addressing model (§4.8).

**Dependency: the project board** (`feat/project-description`, owner-approved, built by the project channels work).
Each project gets a one-sentence `description` (at most 160 characters, saved only through a Save proposal; the fold
never writes it), and the specialist's `list_projects` becomes a board: one line per project with its name,
description, type, modules and channel. The inbox resolves its target against that board (§4.4) and the main chat's
project awareness reads its lines (§4.9). Every inbox slice lands after that branch is on `main`.

## 3. Current state (verified in code)

- **Path rules.** `parse_workspace_path` (`src/domain/workspace.py:134-152`) is the one place the write rules live:
  `rules.md` is refused for every write but the owner's save (`:93-100`, `:141-147`); `state.md`, `log.md` and
  `archive/` are refused for a model command (`by_model`, `:103-131`, `:148-151`). Every model mutation passes
  `writable=True, by_model=True` (`src/services/workspace_service.py:389, 517, 532-533, 590, 625`); background writes
  pass `writable=True` alone (`:733`, `:804`), the owner's save `by_owner=True` (`:787`). The model's command context is
  `WorkspaceCall` (user, origin, fire key; `src/domain/workspace.py:1063-1074`), built per execution by
  `make_workspace_handler` (`src/infrastructure/workspace_tools.py:212-252`), which Smart wires on every path
  (`src/agents/core/smart_response_agent.py:747-761`). `projects/` also holds plain files and folders that are no
  project (the tool description: "one file per task or recurring job", `workspace_tools.py:37-39`).
- **The projects specialist.** Offered by Smart only under `_offer_projects` (`smart_response_agent.py:967-986`): the
  owner's interactive Slack turn, no call chain, a place from `ProjectManagementService.place`
  (`src/services/project_management_service.py:158`): his project's channel, an unbound channel that passes the BIND
  checks, or his primary chat (`src/domain/project_proposal.py:62-65`). The agent repeats the gate
  (`refusal_reason`, `src/agents/projects_agent.py:101-116`: CHAT entry, chain exactly `[projects_agent]`, Slack). Its
  tools are chosen by place (`src/infrastructure/project_management_tools.py:593`); its answer is composed by code from
  the tool results (`projects_agent.py` module docstring). Names resolve by `match_projects`
  (`src/domain/project_names.py:110`): exact normalized name, else near names listed only in the primary chat.
- **What a delegated specialist sees.** The engine copies Smart's context whole and adds `params`
  (`src/infrastructure/delegation_engine.py:1090-1093`); the coordinator appends the agent to the chain
  (`src/infrastructure/agent_coordinator.py:425-431`). The handler's context carries `current_message_parts` (the
  owner's message as sent), `interactive_delivery`, `origin_channel_id`/`origin_platform`, the turn id and, in a
  workroom, `history_session_id` (`src/handlers/conversation_handler.py:1031-1052`). A context field declared in
  `context_schemas` is read by code from the payload, never through the specialist's model (precedent
  `about_this_project`: `agent_manifest.py:465-471`, `src/agents/notes_agent.py:381-390`).
- **Entries set by code.** `task_entry` (`src/domain/external_task_entry.py:35-46`) gives CHAT for the owner's
  interactive turn and VOICE for a Lelik-routed run (`run_origin` `voice:ask_alek`/`voice:send_to_chat`,
  `src/domain/voice_errand.py:23-25`); `is_voice_call` also requires the chain to start with Lelik and the gateway
  (`src/infrastructure/voice_call.py:25-35`).
- **A project turn.** The owner's own words lead the last user message; the anchor, the turn note and other notes
  follow as turn-local parts (PROJECT_CHANNELS_RFC §5.3 delta 2026-12-03). A code-started run's event is appended the
  same way, keyed header plus lines outside the key (`SmartResponseAgent._with_turn_event`,
  `smart_response_agent.py:955-965`). The stored turn's model message is its prompt text, the tool activity then the
  answer (`src/domain/project.py:457-474`, `src/domain/project_tool_activity.py:136`); the keep-alive re-sends history up
  to the owner's own words and drops that model message (`src/agents/project_keepalive_agent.py:156-170`). OpenAI puts
  a breakpoint on the last text block of the previous user item (`src/adapters/openai_adapter.py:579-610`), so any
  stored part appended after the own words would move it. The fold checks a decision's quote against the owner turns'
  `text` only (`src/services/project_fold_task.py:259-262`, normalised by `src/domain/project_fold.py:521-523`).

## 4. Design

### 4.1 End to end

1. In the main chat the owner says something meant for the garden shed. Smart (asked, or following his skill, §4.5)
   delegates `manage_project` with what to hand over and, in the context field `owner_words`, the exact words of his
   message it rests on.
2. The specialist resolves the project by name and calls its new tool `send_to_project_inbox`. Code stamps the source
   (main chat / which project / voice) from the run's context, checks `owner_words` against the owner's message, and
   stores one item `new` in the project's inbox. The tool's result says where it went and how it is marked; Smart tells
   the owner in one line. Nothing is posted in the workroom and no model runs there.
3. Days later the owner writes in the garden-shed channel. The handler reads the project's `new` items, Smart sees them
   as a keyed turn-local part after his words, says what came and proposes what to do (acting on his own words, asking
   before acting on the sender's judgement).
4. The turn is stored with a record of the items it showed (inside its model message, §4.6); the items become
   `taken`. The fold reads the record as data, never as the owner's words.

### 4.2 The write ownership gate

**The rule.** A model command that changes a path under `projects/<x>/`, where `<x>` is one of the owner's projects
(closed ones included), is refused unless the run is that project's own. Everything else is as today: reads (`view`,
`grep`, `history`), background writes (the fold, the module attach, the create, the owner's Brief and rules save), the
other folders, top-level `projects/<name>.md` files and subfolders of `projects/` that name no project.

**Whose run is it** (`room`, code-set, never a model's word): the slug of `history_session_id` when it parses as a
project session of this user (`parse_project_session_id`, `src/domain/project.py:61`). That covers the owner's turns
and every background run delivered into the workroom (a project reminder, the draft event, an external-task or
deep-research delivery: ENG §1 steps 6-7, §11.2). It is also the slug of a project's own reminder that fires in the
main chat because the project has no channel (ENG §1 step 7): that run is the project's background work, which the
owner's decision keeps writing. Anything else (the main chat, another project's channel, a voice-routed run, a reminder
not tied to the project) has `room = None` or another slug.

**Where it sits.** In `parse_workspace_path`, beside the two existing rules, as one more keyword pair used only with
`writable and by_model`: `room: Optional[str]` and `projects: Container[str]` (the owner's project slugs). The function
stays pure; `_text_path` and every mutating command already route through it, `rename` checks both paths and `copy`
its destination. `WorkspaceCall` gains `room` and the handler a resolver of the owner's slugs; the resolver runs at most
once per execution, and only for a mutating command whose path is under a `projects/<x>/` subfolder with `x != room`,
so a turn that never touches another project's folder reads nothing. A failed read refuses that command (fail closed,
the note says to try again). Smart passes `room` and the resolver from composition (`ProjectStorePort.list_projects`).

**The note the model reads** (`reason="foreign_project"`), explaining before the rule: the folder belongs to project
<x>, whose files are written only from its own channel, where its conversation and its fold keep them consistent; the
file can be read here; to hand the project something, ask the projects specialist to send it to the project's inbox,
where it waits for the owner's next message in that project. It names no other place and claims no system voice
(`Tool note:` form).

**Ships with the inbox, never before** (§5: the gate is the last slice; it may share the sending slice's deploy, never
precede it), so "say it in the main chat, the bot puts it in the project" keeps working until the inbox replaces it.

### 4.3 The inbox item

**Fields** (domain model `InboxItem`, `src/domain/project_inbox.py`, pydantic):

| Field | Set by | Meaning |
|---|---|---|
| `item_id` | code | the document id: `sha256(user, slug, sender turn id, normalized text)[:24]`, so a retried send stores one item |
| `user_id`, `account_id` | code | the owner, from the run's context (multi-tenant, as every project document) |
| `addressee` | code | `{kind: "project", ref: <slug>}` (the bus shape, §4.8) |
| `source` | code | `{kind: main_chat \| project \| voice, ref: <sending project's slug or "">, turn_id}` |
| `whose` | code | `owner_words` when `owner_words` passed the check, else `sender_judgement` |
| `owner_words` | Smart proposes, code checks | the owner's own words the item rests on, verbatim from his message of the sending turn |
| `text` | the specialist's model | what the sender hands over, in its words: a proposal, never the owner's (≤ 1,500 characters) |
| `file_ref` | the specialist's model, code-checked shape | optional: a `workspace:`, drive or chat-file ref, kept as given |
| `created_at`, `state` | code | `new` → `taken` (shown in a stored owner turn) or `dropped` (§4.6) |
| `taken_seq`, `taken_generation`, `taken_at` | code | the stored turn that showed it |
| `dropped_at`, `drop_reason` | code | `owner` (he withdrew it from the sending chat), `expired` |
| `purge_after` | code | see Retention below; never `expires_at` (root TTL trap) |

**What code knows, what a model may claim.** The source is read from the context the specialist received: `main_chat`
when the place is the owner's primary chat; `project` (ref = slug) when `history_session_id` is a project session of
this user; `voice` when `is_voice_call(context)`. No tool parameter names a source. The model may claim the owner's
words only by quoting them: code takes `owner_words` from the delegation payload (not from the specialist's model) and
keeps it only when, normalised as the fold normalises a decision quote (`project_fold._plain`), it is found in the text
of `current_message_parts`. Not found: the item is still stored, as `sender_judgement`, and the result says so (a
paraphrase must not lose the owner's item). A voice run never has `owner_words`: its message is Lelik's relay, not the
owner's text (owner question 2).

**Storage.** A subcollection of the project record, `{prefix}projects/{user_id}:{slug}/inbox/{item_id}`, beside
`usage/summary` (ENG §11.4): the environment prefix and the tenant come with the record, export and the future project
data deletion cover one tree, and the per-project query "state == new" is a single-field equality (automatic index;
the few open items are ordered by `created_at` in code), so "Composite indexes: none" (ENG Invariants) still holds.

**The port.** `ProjectInboxPort` (`src/ports/project_inbox_port.py`): `put(item) -> InboxItem` (create-only by id;
an existing id returns the stored item), `open_items(user, slug)`, `take(user, slug, ids, seq, generation)` (a
transaction: only `new` items move), `drop(user, slug, id, reason)`, `open_count(user, slug)`. Implemented by
`FirestoreProjectStore`, as `ProjectSpendRecorder` is (`src/ports/project_spend_recorder.py:10`). Justified as a
system boundary (Firestore) with a test substitute; narrow, so the specialist and the handler never hold the whole
project store.

**Retention.** `taken` and `dropped`: `purge_after` = then + 30 days (the stored turn and later the archive hold what
was shown); `new`: none, it waits for the owner; a Firestore TTL policy on the `inbox` collection group's
`purge_after`. A closed project keeps its `new` items untouched, to be shown when it is reopened (owner question 5).

**Dedup.** The id makes a retry (the engine's, the coordinator's, the specialist re-calling) one item; and a send whose
normalized text equals an open item's of the same project answers "already waiting as item N" without storing.

### 4.4 Sending: through the projects specialist

**The delegation payload.** Smart delegates `manage_project` as it does today: `query` in natural language (which
project, as the owner named it, and what to hand over); one new `context_schemas` field on the intent, `owner_words`
(string): "Only when handing something to a project's inbox: the owner's own words from his current message that the
item rests on, copied exactly. Code checks them against his message; words he did not write make the item your
judgement, which the project will ask him about before acting." The intent's capability description gains two
sentences: the specialist also hands information to a project's inbox, for any place but that project's own channel,
where the project takes it up when the owner next writes there; the projects' files are written only from their own
channels, so this is the way to put something into a project from elsewhere. The declaration of the delegate tool
changes once, at deploy (owner decision: not a cache question).

**Where it is offered.** The tool `send_to_project_inbox` joins the place-chosen tool set
(`project_management_tools.declarations`) in three places:
- **PRIMARY** (the main chat): the target by any of its names (`match_projects`); when the words name none exactly,
  the specialist reads the board (`list_projects`, the dependency in §2) and answers with the projects whose name or
  description fits, for Smart to ask the owner which; it never picks one by its own judgement.
- **PROJECT** (another project's channel, which members may read): an exact name only, no list of near names, and a
  name of the room's own project is refused ("say it here: this is its channel").
- **VOICE**, a new `ProjectPlaceKind`: a Lelik-routed run. `_offer_projects` and `refusal_reason` gain one branch:
  `task_entry` VOICE with `_entry_chain_holds` (`smart_response_agent.py:944-953`) on Smart's side, and in the agent a
  chain of `VOICE_CALL_CHAIN` plus Smart plus `projects_agent`. Tools there: `list_projects` (names, the owner alone is
  on the call) and `send_to_project_inbox`; no proposal (no button in a call).
UNBOUND channels and every background run (reminders, daily review) get no sending in v1 (owner question 4); Telegram
main chat as a source is owner question 3 (the gate is Slack-only because proposals carry a button; a send has none).

**The tool a model reads** (texts in `src/domain/project_management_texts.py`, shipped by deploy; explain, then rules,
no examples): what the inbox is for (a project's files are written only from its own channel, so that its conversation
and its fold stay the one account of the work; the inbox is how anything from elsewhere reaches it); when it is read
(on the owner's next message in that project, not before: nothing wakes the project, so the item waits, possibly for
days); who reads it there (the project's bot, and the channel may have other members, so send what belongs to the
project's work and nothing private beyond it); what the project does with it (acts on the owner's own words, proposes
and waits for his yes on everything else). Parameters: `project` (as the owner named it), `text` (one self-contained
item: it will be read without this conversation), `file_ref` (optional). One call per item.

**What the sending chat sees.** The specialist's answer is composed by code from the tool results (as today). The
result line, model-facing English: the item's number and the project's display name; whether it is marked as the
owner's words or as the sender's judgement, and why; and where it waits ("until his next message in the project's
channel", or, for a project with no channel, "until the project has a channel again"). Smart relays it in one line.
The main session stores only the owner's message and Smart's answer, as for any delegation (R3).

**Refusals** (results, not errors): an unknown name (near names in PRIMARY only); a closed project ("closed on <day>
as <outcome>; it takes nothing until reopened"); the room's own project; `MAX_OPEN_ITEMS` (30) already waiting ("the
owner has not been there since; tell him rather than add more"); an empty text; a gate refusal (place, entry).

**Spend.** A send runs in the sending turn: no tag in the main chat or a call, the sending project's `turn` tag in
another workroom (ENG §11.2 inheritance). One specialist call per send, at its configured tier.

### 4.5 Skills drive the routing — no new mechanism

An owner skill is a trigger line in Smart's catalog and a body loaded on demand (`AGENT_SKILLS_RFC.md` §5-§6). A skill
like "when I talk about the shed — its roof, the felt, the door — hand what I said to the garden-shed project" is
followed by Smart in the main chat, in a project channel and in a voice-routed Smart run alike: it delegates
`manage_project` with the target named and his words in `owner_words`. The skill decides *that* and *where*; code still
decides *whose words* (the quote check) and *from where* (the context), so a skill cannot make the bot's judgement pass
as the owner's. Nothing is added: the catalog, `use_skill`, `draft_skill` and `$skill save` serve as they are. Two
limits, stated rather than built around: a skill steers only where the specialist is offered (§4.4), and a skill's
trigger is matched by Smart's judgement, so a missed trigger means no send, never a wrong write.

### 4.6 Delivery: the owner's first turn in the project

**Read.** On an owner turn in a workroom (never a member turn, a background run or the Quick fallback), the handler
reads the project's open items after the project record (one equality query) and puts them on the context under a new
key. A failed read is logged at ERROR and the turn goes on without them; they stay `new`.

**Shown as a turn-local part (R1).** Smart appends one part to the last user message, after the owner's own words,
marked `turn_local`, like the turn event: a header keyed with the turn's key, the lines outside the key. The header,
code-written English (`src/domain/project_inbox_texts.py`, shipped by deploy), says: these were handed to this project
from elsewhere since the owner was last here, because only this channel writes the project's files; none of it is the
owner's message in this turn; an item marked as his own words is his request made in another place and can be carried
out, saying what was done; an item marked as the sender's judgement is a proposal to put to him, acted on only after
his yes; a decision of the project still needs his word here; other members may read the reply; say briefly what came
before or within the answer to his message, whichever fits. Each line: the item's number, the source ("main chat",
"project <title>", "a voice call"), the day, then `owner's words: "…"` when present, then the sender's text inside the
untrusted wrapper, then the file ref. The project block, the frame and the stored history are untouched: no cache cost
beyond the part's own uncached tokens in this one request. The guidance rides in the header rather than the project's
`common/SKILL.md`, so no project block is rebuilt for it and a turn with no items carries nothing.

**Recorded in the stored turn.** The handled items must stay in view for later turns and for the fold, and must not
change the stored bytes up to the own words. They are recorded in the turn's *model* message: the handler prepends
an inbox record (`Inbox record: ` lines: number, source, day, whose, the owner's words, the sender's text, the ref) to
the turn's `tool_activity` and its prompt activity, and stores the item ids on the turn (`ProjectTurnDraft.inbox_ids`).
Why there: the model message is written to the cache on the next turn anyway; the keep-alive drops it
(`project_keepalive_agent.py:163-164`); a part appended to the user message instead would move OpenAI's previous-user
breakpoint off the own words (`openai_adapter.py:579-610`) and miss the whole history. Like a tool result, the record
is data in the history, not the bot's voice and not the owner's: the fold's quote check reads only owner turns' `text`
(`project_fold_task.py:259-262`), so a decision quoting an item is refused by code; the item has no seq of its own, no
owner mark and no `turns` line (R2). One sentence in `OUTPUT_FORMAT_PROJECT_FOLD` (token upload) explains an inbox
record to the fold: what it is, that a decision from it needs the owner's yes in a later turn.

**Taken.** After `_save_project_owner_turn` stores the turn (`conversation_handler.py:1344-1385`), the handler calls
`take` with the turn's seq and generation. A turn that was not stored (save failed), answered by the fallback or
unanswered leaves its items `new`; they show again next turn. A `take` that fails is logged; the item shows once more,
and the stored record of the earlier turn lets the bot see it was already raised.

**Dropped.** The owner withdraws an item from the sending chat ("forget what I sent to the shed project"): the
specialist gets `withdraw_inbox_item(project, item)` wherever it offers `send_to_project_inbox`, on the owner's
request only (entry CHAT or VOICE), for an item still `new`. Nothing else drops an item in v1.

**If the owner never comes back.** Owner question 1. Whatever is chosen, every notice goes to the project's channel or
nowhere (R6): a project's inbox never posts into the main chat.

### 4.7 Cost and failure

- **No wake-up, no new background job:** nothing runs when an item arrives; no new spend tag kind (R5).
- **One item** costs one specialist call in the sending turn, then ~50-400 uncached input tokens in the one project
  turn that shows it, then the same tokens written once to the cache in the next turn's history and read at 5-10% after
  (PROJECT_CHANNELS_RFC §5.4 multipliers). It is `turn` spend of the project.
- **Pile-up:** at most `SHOW_MAX` (8) items per turn, oldest first, each text cut at 1,500 characters; past it one line
  "and K more wait; they come with the owner's next message", and those stay `new`. Sending stops at `MAX_OPEN_ITEMS`
  (30). A turn's added input is bounded at ~4k tokens, well under the ceiling fold (ENG §4, §10).
- **Fold:** the record is part of a turn, so it is folded, kept or archived with it; items never shown never reach the
  fold. A pending fold or a cut does not block a send or a take (they touch the inbox subcollection, not the session).
- **Failure:** a store error at send is a failed result ("not sent"), never a partial item; at delivery, a read error
  skips the inbox for that turn; at take, the item shows again. No path loses an item silently.

### 4.8 The deferred bus and the reverse direction

The item already has the bus shape: an `addressee` (`kind`, `ref`), a `source` (`kind`, `ref`, the turn), provenance set
by code (`whose`, verified `owner_words`), a body (`text`, `file_ref`) and a state. A project is one addressee kind
whose delivery policy is "the owner's next turn there, as a turn-local part, recorded in the model message". A later
bus adds addressee kinds with their own policy and moves the store from the project's subcollection to a per-owner
collection keyed by addressee, with no change to the item. The reverse direction R7 fits the same shape: a digest built
by code from each project's new `log.md` lines is an item addressed to `main_chat`, source `project`, whose `fold`;
its policy cannot be a turn-local part (the main chat marks no part) and must not be a user message the consolidator
reads as the owner's, so it would be a literal post plus the bare-frame pair the consolidator discards, as the closed
project's reminders are (ENG §9).

### 4.9 How the main Smart knows that something belongs to a project

Sending starts with Smart noticing that what the owner just said belongs to one of his projects. It cannot ask the
specialist on every message (one specialist call per turn), and today its main-chat prompt names no project: the
specialist's intent description is generic (`agent_manifest.py:766-779`). Three ways, owner question 7:

- **(a) A board block in the static prompt.** One line per open project, `model_name` and description
  (`src/domain/project_names.py:136-139`), plus one rule: when what the owner says plainly concerns one of these
  projects' work, offer or (under his skill) do the hand-off through the projects specialist, and say so in one line.
  It sits before the cache marker, after the skills catalog and before the standing directives, which keep the last
  static slot (`src/services/prompt_v3/prompt_assembly_service.py:573-590`). It changes only when the board does (a
  create, a rename, a description edit, a close), so the main chat's cached prefix is rewritten rarely; it is still a
  change to the main chat's prompt, which the owner said not to touch ("we do NOT touch the main bot's caching", his
  words, translated, as the project channels session relayed them), so it is his explicit call.
- **(b) No block.** Smart delegates only when the owner names the project or one of his skills says so (§4.5).
- **(c) The block after the cache marker,** with the per-request parts (`prompt_assembly_service.py:592-653`): the
  prefix never changes, but the block is sent uncached on the first call of every main-chat turn.

**Size, from the caps.** A line is the title (≤ 80 characters, `project_names.py:37`), the slug, the aliases (≤ 5 × 40,
`:38-39`) and the description (≤ 160): about 170 characters, ~45 tokens, for a typical project with a title and no
aliases; ~115 tokens at every cap. The header and the rule: ~100 tokens. Ten open projects: ~550 tokens.

**Cost, at the main tier's Sonnet 5 prices** (`src/domain/billing.py:236`: input $2/M, cache read ×0.10, write ×1.25):
- (c): ~550 uncached tokens on each turn's first call, about $0.0011 a turn (later tool rounds of the turn read it
  through the message breakpoints); at 100 main-chat turns a day, ~$0.11 a day.
- (a): the same tokens read from the cache at a tenth, about $0.0001 a call while warm. The main chat's cache lives
  five minutes (the standard lifetime, `src/adapters/claude_adapter.py:364-366`), so its static prefix is written
  again after any pause anyway, and the biography and directives already change it after every consolidation run; a
  board change adds at most one write of the static prefix inside a warm window: a few cents, a few times a month.
- (b): nothing; the price is recall: a remark about the shed in passing is never handed over unless a skill catches it.

**Where it is shown.** Only in the owner's primary chat, the one place the projects are listed (ENG §5 LIST, §8): never
in an unbound channel others may read, and never in a project turn, where the system prompt precedes the whole cached
history at the one-hour lifetime, so a board change would rewrite every project's history (PROJECT_CHANNELS_RFC §5.3);
from a workroom the owner names the target or a skill does, as in (b).

**Recommendation: (a), in the primary chat only.** It gives Smart what it needs to notice the project at a tenth of
(c)'s cost per turn, and its rewrites are rarer than those the main chat already takes from consolidation. (c) pays
every turn for a list that changes monthly. (b) is the fallback if the owner keeps the main prompt closed: sending
still works, only by name or by skill. Whatever he chooses, the specialist still resolves the target (§4.4) and code
still sets the provenance (§4.3): the block helps Smart notice, it routes nothing.

## 5. Slices and test plan

Each slice is one PR with its docs (ENG, `DATABASE_SCHEMA.md` §3.8, `SCHEDULERS.md` unchanged). Order: after
`feat/project-description` is on `main` (§2, the board), then S1, S2, S3, S4; S4 never deploys before S3. The board
block of §4.9, if the owner chooses (a) or (c), is a slice of its own after S3 (S3b): sending works without it.

**S1 — the store.** `src/domain/project_inbox.py`, `ProjectInboxPort`, the Firestore methods, an in-memory fake, the
TTL policy (an ops step listed in the PR), open items in the user data export. Tests (a store kit run over the fake and,
under `make test-cloud`, Firestore): `put` with an existing id returns the stored item and writes nothing; `take` moves
only `new` items and records seq and generation, a second `take` changes nothing; `drop` sets reason and `purge_after`;
`purge_after` is absent on `new` and is +30 days on `taken`/`dropped`; no field is named `expires_at`; every document
carries `account_id`; `open_items` returns `new` only, oldest first.

**S2 — delivery** (inert until S3: nothing sends yet). Handler read, context key, Smart's turn-local part, the record in
the stored turn, `take`. Tests: the request's last user message is the own words then the inbox part, marked
`turn_local`, keyed header and lines outside the key; the stored turn's `text` and `text_parts` equal the owner's words
alone; `turns_to_history` renders the record inside the model message; the keep-alive byte-for-byte test
(`tests/unit/agents/test_project_keepalive_agent.py`) passes unchanged; `_owner_texts` holds no item text and a decision
quoting an item's owner words fails `DECISION_QUOTE_NOT_OWNERS`; a save failure, a fallback answer and an unanswered turn
leave items `new`; nine open items show eight and a count line, the ninth stays `new`; a member turn and a background run
read no inbox; a read failure logs ERROR and the turn answers.

**S3 — sending.** The tool and its texts, `owner_words` in `context_schemas`, the description, the VOICE place and both
gates, `withdraw_inbox_item`. Tests: the tool schema has no source or whose field; the source is `main_chat`,
`project` (with ref) or `voice` from the context alone; `owner_words` found in `current_message_parts` → `owner_words`,
not found → `sender_judgement` and the result says so, on VOICE ignored; a closed project, the room's own project, an
empty text and the open cap are refused with their lines; PROJECT place resolves exact names only and lists none;
an identical open text answers "already waiting"; a retried call stores one item; `refusal_reason` passes a voice chain
and refuses a reminder run, an UNBOUND place and a deeper chain; a send from a workroom records spend under that
project's `turn` tag. No new entry point (the specialist runs inside existing ones), so
`tests/unit/test_locked_user_entry_points.py` is unchanged.

**S4 — the gate.** `parse_workspace_path(room, projects)`, `WorkspaceCall.room`, the lazy resolver, the note. Tests
(a domain table and the service): every mutating command (`create`, `str_replace`, `insert`, `delete`, `rename` source
and destination, `copy` destination, `restore`) on `projects/<other>/…` is refused with `foreign_project`; the same in
the room passes; a `projects/` subfolder that is no project and a top-level `projects/x.md` pass; reads pass;
`write_background`, `replace_background`, `append_background` and `replace_owner_file` are never gated; the resolver is
not called for a turn that touches no foreign project folder and once at most otherwise; a resolver error refuses the
command; a project reminder fired in the main chat writes its own project's files.

## 6. Rejected alternatives

- **A top-level Smart tool** ("send to project"): rejected by the owner for the orchestrator's consistency; project
  routing belongs to the projects specialist (§2).
- **Keep writing project files from elsewhere** (today's path): two writers of one project, the workroom's conversation
  and fold blind to the change, and a call or another channel editing a project nobody is looking at.
- **A wake-up run** in the workroom on arrival: pays a cold-cache first turn for nothing the owner is there to answer;
  rejected by the owner.
- **The item as a stored session turn** (member- or background-kind): it would get a seq, a `turns` line for the fold
  and stored bytes in the history; R2 forbids.
- **The items in the project block or the frame:** every arrival would rewrite the cached prefix of every later turn.
- **The record as a stored part after the owner's words:** moves OpenAI's previous-user breakpoint and misses the whole
  history every turn after (§4.6).
- **The owner's whole message as "his words"** instead of a checked quote: carries unrelated private main-chat text
  into a channel others may read, and cannot tell which part the item rests on.
- **The specialist's model sets whose words or the source:** a model's claim; code reads both from the context.
- **An inbox file in the project's folder** (`projects/<slug>/inbox.md`): an outside write into the folder the gate
  closes, with no state, no dedup and no delivery unless the model happens to read it.
- **The memory inbox's store:** another consumer (the consolidator), another check (one Cabinet card per item) and
  another lifecycle; sharing it would couple the two.
- **The general bus now:** deferred by the owner; §4.8 keeps the shape ready.

## 7. Open questions for the owner

1. **The owner does not come back for days.** (a) Nothing; the count shows in `$project` status and the specialist's
   project view. (b) As (a), plus one literal line in the project's channel when the first item arrives after his last
   turn there (no model, no history, no cost). (c) A reminder in the main chat — against "every project message in the
   project's channel". **My pick: (b).**
2. **Items sent from a voice call.** Lelik relays the owner's request in its own words, so code cannot check a quote.
   (a) Always the sender's judgement (the project asks before acting). (b) Treated as the owner's words, as the task
   queue treats a voice request. **My pick: (a)**: the project asks once, which costs a sentence; acting on a relay
   costs a wrong write.
3. **Telegram main chat as a source.** The specialist is Slack-only because proposals carry a button; a send needs
   none. (a) Offer the specialist in a Telegram primary chat for reads and sending only. (b) Slack only. **My pick:
   (a)**, if the owner uses Telegram as his main chat; else (b).
4. **Background senders** (a reminder's run, the daily email review: "this invoice belongs to the shed project").
   (a) Not in v1: only the owner's own chat turns and calls send. (b) Allowed, always as the sender's judgement.
   **My pick: (a)**, revisit with the bus.
5. **Items waiting when a project is closed.** (a) Kept, shown when it is reopened. (b) Dropped at the close.
   **My pick: (a)**: nothing of a closed project changes until reopened (ENG §9).
6. **A chat upload handed over by ref** may expire under the chat files' bucket retention before the owner comes back.
   (a) Keep the ref as given; the project copies the file into `files/` when it takes the item, or says it is gone.
   (b) Code copies a chat upload at send into `binary_files/` (outside the gated folder). **My pick: (a)** for v1.
7. **How does the main Smart know that something it just learned belongs to a project?** It cannot ask the projects
   specialist on every message (§4.9). (a) A compact board block in the main chat's static prompt: one line per open
   project (name and description, ~45 tokens each, ~550 for ten) and one rule on when to hand over through the
   specialist; it changes only on a create, rename, description edit or close, so the main chat's cached prefix is
   rewritten rarely, but it is a change to the main chat's prompt, which you said not to touch. (b) No block: Smart
   hands over only when you name the project or one of your skills says so. (c) The same block after the cache
   marker: the prefix never changes, but the block is paid uncached on every turn (~$0.0011 a turn on Sonnet 5, about
   ten times (a)'s read). **My pick: (a), shown only in your primary chat**, never in a workroom or an unbound channel;
   (b) if the main prompt stays closed.

## 8. Docs to update at implementation

`docs/05_building_blocks/project_channels/ENGINEERING.md` and `README.md` (a new § Inbox, the gate under Invariants),
`PROJECT_CHANNELS_RFC.md` (a pointer in §5.9), `docs/08_concepts/DATABASE_SCHEMA.md` §3.8 (the `inbox` subcollection),
`docs/05_building_blocks/agent_skills_workspace/README.md` (the gate beside the owner-only and fold-owned files),
`src/agents/CLAUDE.md` (the projects specialist's new place and tool), and a decision record for the gate and the
recording choice of §4.6.
