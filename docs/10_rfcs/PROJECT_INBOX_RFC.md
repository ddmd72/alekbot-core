# RFC: Project inbox — handing information to a project without writing its files

**Status:** Accepted (2026-12-04). All of §5 is built: the store and delivery (S1, S2; PR #659), sending through the projects specialist (S3; PR #662), the board in the main chat's prompt (S4; PR #664) and the write gate of §4.2 with its read twin (S5; "Delta as built, S5" at the end of §5).
**Related:** `PROJECT_CHANNELS_RFC.md` (sessions, generations, the fold, the cache layout),
`docs/05_building_blocks/project_channels/ENGINEERING.md` (the map, cited below as ENG §n),
`MCP_MEMORY_SUBMISSIONS_RFC.md` and `decisions/memory_inbox_external_submissions.md` (outside items, one owner check
each), `AGENT_SKILLS_RFC.md` (how the owner's skills reach Smart), `SYSTEM_TURN_FINGERPRINT_RFC.md` (code text never
claims the system's voice), `decisions/external_task_voice_entry.md` (an entry set by code, never by a model).
`decisions/` = `docs/04_solution_strategy/decisions/`. Line numbers are as of `main` 0a0221875; where this text and the
code differ once built, the code is the truth. The owner's words are quoted in English translation throughout.

## 1. Problem

Today the owner says in his main chat "put this into the garden-shed project", and Smart there writes the project's
files with its `workspace` tool: nothing stops a model command from outside the workroom from changing
`projects/garden-shed/` (`src/domain/workspace.py:134-152` refuses only `rules.md` and the fold-owned files). That
breaks the project's one-writer model: the project's conversation never hears of the change, the fold of the
workroom's session does not know why a registry moved, and a voice call or another project's channel can rewrite a
project the owner is not looking at. The owner decided (2026-12-03) that only the project's own channel writes its
files; what other places want to hand to a project goes into its **inbox**, and the project handles it when the owner
next comes. This RFC designs that inbox, the gate that makes it the only way in, the sending path, and how the main
chat knows which projects exist.

## 2. Owner decisions (binding)

**2026-12-03** (alek-ops design `project_inbox.md`):
- **Only the project's own channel writes the project's files**, plus the project's own background work (the fold, a
  module attach). The main chat, other projects' channels and the voice companion read them, never write.
- **What other places want to hand to a project goes into its inbox.**
- **No wake-ups.** An item never starts a project turn ("otherwise I would be waking it up… paying money just for the
  wake-up", translated). The project handles its inbox on the owner's first turn there, with what he came to say.
- **A general session-to-session bus** is the liked end state, deferred; the inbox is shaped so that a later bus treats
  a project as one kind of addressee.

**2026-12-04, the route** ("Definitely through the projects specialist… why a tool? We have an agent, an intent. This
is not even about the cache, it is about the consistency of the orchestrator's behaviour. The projects specialist should
handle all of these matters", translated):
- **No new top-level tool anywhere in Smart.** Sending goes through the existing projects specialist and its intent
  `manage_project` (`src/agents/projects_agent.py`, `src/infrastructure/agent_manifest.py:755-781`): Smart delegates;
  the specialist owns all project routing, resolves the target and writes the item; code sets its provenance.

**2026-12-04, the answers** (translated):
- **A1 Waiting items.** Nothing is posted anywhere when items wait; `$project` status shows that new items exist ("a
  counter is more than enough, or just an indicator that there are new items").
- **A2 Voice items are the owner's words** ("Lelik won't pass his opinion off as my words; if Lelik relays something,
  it is my words; he wouldn't relay anything without my request"). Code still sets the source to `voice`.
- **A3 Any primary chat sends**, Telegram included when it is the owner's primary: a send is a delegation to the
  specialist and needs no button. If the build finds Telegram non-trivial, v1 ships Slack-only and the owner is told.
- **A4 Background runs send** (a reminder's run, the daily email review), always as the sender's judgement ("anything
  sent as the bot's opinion is never written into the project until agreed with me in that project anyway").
- **A5 Closing a project clears its inbox** ("a closed project is closed").
- **A6 A file is handed over by its ref only**, which may expire; a project that takes an item whose file is gone says
  the file is no longer available. No copying, no file inbox. *Amended 2026-12-17 (`decisions/workspace_cases_root.md`):
  a workspace file goes as a copy kept in the target project's folder, since a project's run reads only its own
  folder; a drive or chat file still goes by its ref.*
- **A7 The main chat sees a short board of open projects** (name and description) with one rule on when to delegate,
  in the primary chat only, never in a workroom or an unbound channel: the owner will teach routing with his own skills,
  and they fire only if the projects are in front of the bot ("if the block of projects isn't in front of him, he simply
  won't remember it"). This is his explicit exception to keeping the main chat's prompt as it is.

**2026-12-04, the board's place** (at the build of S4, translated): the board sits **after the cache marker, next to
the reminders** ("like reminders"): the main bot's caching is not touched, so nothing is added to the cached static
part. And it is **also shown on a call** (the Smart a call reaches through Lelik and the Alek gateway): the owner routes
things to projects from calls too. It stays absent in a workroom, a channel bound to nothing and a background run.

**Requirements** carried from the project channels design (each cited where it is met):
- **R1 Cache layout.** Items enter the owner's turn only as a turn-local part after his own words
  (`MessagePart.turn_local`, `src/domain/llm.py:200`; `src/adapters/CLAUDE.md` "Turn-local parts"): never the system
  prompt, the request frame or the stored bytes before the breakpoint (§4.6).
- **R2 Never the owner's turn.** Provenance is code-set; an item is never stored as an owner turn; like the thread note
  (`src/domain/project_thread_note.py`) it has no seq, no owner mark, no fold `turns` line, and a decision quoting it is
  refused.
- **R3 The main session stays untouched:** nothing sent from the main chat lands in a user-role message of the main
  session (the consolidator reads every user message as the owner's words). Its prompt changes only by A7 (§4.9).
- **R4 The gate** sits in `parse_workspace_path`, keeps the project's own background work writing, and ships with the
  inbox, never before.
- **R5 Spend.** Inbox handling in an owner turn is `turn` spend through the `history_session_id` tag (ENG §11); this
  design adds no background job and no tag kind.
- **R6 Notices** of a project go to its channel, never the main chat (ENG §1 step 8). A1 leaves none to send.
- **R7 The reverse direction** (a morning digest of project activity into the main chat, from `log.md`) reuses the
  provenance and addressing model (§4.8).

**Dependency: the project board** (`feat/project-description`, owner-approved, built by the project channels work).
Each project gets a one-sentence `description` (at most 160 characters, saved only through a Save proposal; the fold
never writes it), and the specialist's `list_projects` becomes a board: one line per project with its name,
description, type, modules and channel. The inbox resolves its target against that board (§4.4) and the main chat's
block reads its lines (§4.9). Every inbox slice lands after that branch is on `main`.

## 3. Current state (verified in code)

- **Path rules.** `parse_workspace_path` (`src/domain/workspace.py:134-152`) is the one place the write rules live:
  `rules.md` is refused for every write but the owner's save (`:93-100`, `:141-147`); `state.md`, `log.md` and
  `archive/` are refused for a model command (`by_model`, `:103-131`, `:148-151`). Every model mutation passes
  `writable=True, by_model=True` (`src/services/workspace_service.py:389, 517, 532-533, 590, 625`); background writes
  pass `writable=True` alone (`:733`, `:804`), the owner's save `by_owner=True` (`:787`). The model's command context is
  `WorkspaceCall` (`src/domain/workspace.py:1063-1074`), built per execution by `make_workspace_handler`
  (`src/infrastructure/workspace_tools.py:212-252`), which Smart wires on every path
  (`src/agents/core/smart_response_agent.py:747-761`). `projects/` also holds plain files and folders that are no
  project ("one file per task or recurring job", `workspace_tools.py:38`).
- **The projects specialist.** Offered by Smart only under `_offer_projects` (`smart_response_agent.py:967-986`): the
  owner's interactive Slack turn, no call chain, a place from `ProjectManagementService.place`
  (`src/services/project_management_service.py:158`; kinds `src/domain/project_proposal.py:62-65`). The agent repeats
  the gate (`refusal_reason`, `src/agents/projects_agent.py:101-116`: CHAT entry, chain exactly `[projects_agent]`,
  Slack). Its tools are chosen by place (`src/infrastructure/project_management_tools.py:593`); its answer is composed
  by code from the tool results. Names resolve by `match_projects` (`src/domain/project_names.py:110`). The external
  task specialist already admits a voice chain: `[*VOICE_CALL_CHAIN, agent]` (`src/agents/external_task_agent.py:116-122`).
- **What a delegated specialist sees.** `current_message_parts` reaches it intact: set by the handler
  (`src/handlers/conversation_handler.py:1040`), copied by the Router (`src/agents/core/router_agent.py:373-374`), by
  Smart into the engine's context (`smart_response_agent.py:820-823`), by the engine with `params`
  (`src/infrastructure/delegation_engine.py:1090-1093`), and by the coordinator through `_specialist_context`
  (`src/infrastructure/agent_coordinator.py:39-44`, `:570-583`). The parts carry code text besides the owner's (a geo
  note, attachment labels, alerts: `conversation_handler.py:944-1011`); `context.text` alone is his message. In a voice
  run the gateway sets the parts to Lelik's relay (`src/agents/alek_gateway_agent.py:109`). A `context_schemas` field is
  read by code from the payload, never through the specialist's model (`agent_manifest.py:465-471`,
  `src/agents/notes_agent.py:381-390`).
- **Entries set by code.** `task_entry` (`src/domain/external_task_entry.py:35-46`): CHAT for the owner's interactive
  turn, VOICE for a Lelik-routed run, REMINDER for a reminder's run. A run that `notify` starts carries
  `run_origin = background:<detail>` (`src/services/user_notification_service.py:814`; the daily email review's detail,
  `src/services/daily_email_review_task.py:103`). A project's own reminder passes `project_slug` to `notify`
  (`src/services/execute_reminder_task.py:170`), which uses it to find the workroom (`user_notification_service.py:719-731`)
  but puts no context key naming the project when there is none; the spend tag reads only `history_session_id`
  (`src/agents/base_agent.py:542-550`).
- **A project turn.** The owner's own words lead the last user message; the anchor and the notes follow as turn-local
  parts (PROJECT_CHANNELS_RFC §5.3 delta 2026-12-03); a code-started run's event is appended the same way
  (`SmartResponseAgent._with_turn_event`, `smart_response_agent.py:955-965`). The stored model message is the prompt
  text, the tool activity then the answer (`src/domain/project.py:457-474`, `src/domain/project_tool_activity.py:136`),
  which Smart returns and the handler stores (`conversation_handler.py:1355-1367`). The keep-alive drops that model
  message (`src/agents/project_keepalive_agent.py:163-164`). OpenAI puts a breakpoint on the last text block of the
  previous user item (`src/adapters/openai_adapter.py:579-610`). The fold checks a decision's quote against owner turns'
  `text` only (`src/services/project_fold_task.py:259-262`, normalised by `src/domain/project_fold.py:521-523`).
- **Long turns** store a project's question and answer as background pairs `mark:<turn>` and `late:<turn>`
  (`src/services/long_turn_service.py:106-130`, `:151-156`; `conversation_handler.py:1109-1114`, `:1730-1752`);
  `save_late_answer` returns nothing today (`long_turn_service.py:151-152`).
- **The main prompt.** Stable blocks come before `PROMPT_CACHE_BOUNDARY`: the knowledge base, the skills catalog, then
  the standing directives as the last static block (`src/services/prompt_v3/prompt_assembly_service.py:573-590`). After
  it, per request: `active_reminders` (a named block, `//` header lines saying what it is and how to act on it, one
  `    - ` line per entry with its id in brackets; `:596-643`), the date, the query context, the turn key (`:644-653`).

## 4. Design

### 4.1 End to end

1. In the main chat the owner says something about the garden shed. Smart sees the project on its board (§4.9) and,
   asked or following his skill (§4.5), delegates `manage_project` with what to hand over and, in the context field
   `quoted_owner_words`, the exact words of his message it rests on.
2. The specialist resolves the project and calls its new tool `send_to_project_inbox`. Code stamps the source from the
   run's context, checks the quote against his message, and stores one item `new`. The result says where it went and
   how it is marked; Smart tells the owner in one line. Nothing is posted in the workroom and no model runs there.
3. Days later the owner writes in the garden-shed channel. Smart sees the waiting items as a keyed turn-local part
   after his words, says what came and proposes what to do (acting on his words, asking before acting on judgement).
4. Smart writes a record of the items it showed into the turn's model message and returns their ids; once the turn is
   stored, the handler marks them `taken`. The fold reads the record as data, never as the owner's words.

### 4.2 The write ownership gate

**The rule.** A model command that changes a path under `projects/<x>/`, where `<x>` is one of the owner's projects
(closed ones included), is refused unless the run is that project's own. Everything else is as today: reads (`view`,
`grep`, `history`), background writes (the fold, the module attach, the create, the owner's Brief and rules save), the
other folders, top-level `projects/<name>.md` files and subfolders of `projects/` that name no project.

**Whose run it is** (`room`, code-set, never a model's word): the slug of `history_session_id` when it parses as a
project session of this user (`parse_project_session_id`, `src/domain/project.py:61`), which covers the owner's turns
and every background run delivered into the workroom (ENG §1 steps 6-7, §11.2); else the new code-only context key
`project_run_slug`, which `notify` sets whenever it is passed `project_slug` (a project's own reminder, also when it
fires in the main chat because the project has no channel: that run is the project's background work). The spend tag
reads the same key (`base_agent.py:542-550` gains the fallback), so such a run is the project's `turn` spend too. Any
other run (the main chat, another project's channel, a voice-routed run, an ordinary reminder) has another room or none.

**Where it sits.** In `parse_workspace_path`, beside the two existing rules, as one more keyword pair used only with
`writable and by_model`: `room: Optional[str]` and `projects: Container[str]` (the owner's slugs). The function stays
pure; every mutating command already routes through it, `rename` checks both paths and `copy` its destination.
`WorkspaceCall` gains `room`, and the handler a resolver of the owner's slugs (`ProjectStorePort.list_projects`, wired
from composition) that runs at most once per execution and only for a mutating command under a `projects/<x>/`
subfolder with `x != room`; a failed read refuses that command (fail closed, the note says to try again).

**The note the model reads** (`reason="foreign_project"`, `Tool note:` form), explaining before the rule: the folder
belongs to project <x>, whose files are written only from its own channel, where its conversation and its fold keep
them consistent; the file can be read here; to hand the project something, ask the projects specialist to send it to
the project's inbox, where it waits for the owner's next message in that project.

**Ships with the inbox, never before** (§5: the last slice; it may share the sending slice's deploy, never precede it),
so "say it in the main chat, the bot puts it in the project" keeps working until the inbox replaces it.

### 4.3 The inbox item

**Fields** (domain model `InboxItem`, `src/domain/project_inbox.py`, pydantic):

| Field | Set by | Meaning |
|---|---|---|
| `item_id` | code | the document id: a hash of (sender turn id, slug, the checked quoted words when there are any, the normalized text) |
| `user_id`, `account_id` | code | the owner, from the run's context |
| `addressee` | code | `{kind: "project", ref: <slug>}` (the bus shape, §4.8) |
| `source` | code | `{kind: main_chat \| project \| voice \| background, ref, turn_id}`: `ref` is the sending project's slug (a workroom, or a background run in one) or the run's `run_origin` (background) |
| `whose` | code | `owner_words` or `sender_judgement` (below) |
| `quoted_owner_words` | Smart proposes, code checks | the owner's own words the item rests on, verbatim (named apart from `project.owner_words`, `src/domain/project.py:441`) |
| `text` | the specialist's model | what the sender hands over, in its words (≤ 1,500 characters) |
| `file_ref` | the specialist's model, shape checked | optional: a `workspace:`, drive or chat-file ref, kept as given (A6) |
| `created_at`, `state` | code | `new` → `taken` or `dropped` |
| `held_by`, `held_at` | code | the owner turn that is showing it now (§4.6) |
| `taken_seq`, `taken_generation`, `taken_at` | code | the stored turn that showed it (an owner turn, or a long turn's `late:` pair) |
| `dropped_at`, `drop_reason` | code | `owner` (withdrawn from the sending chat) or `project_closed` (A5) |
| `purge_after` | code | below; never `expires_at` (root TTL trap) |

**Whose words, by source** (code reads the source from the context the specialist received; no tool parameter names it):
- `main_chat` (the place is the owner's primary chat) and `project` (`history_session_id` is another project session of
  this user, interactive): `owner_words` only when `quoted_owner_words`, read by code from the delegation payload and
  normalised as the fold normalises a decision quote (`project_fold._plain`), is found in the owner's message, which
  the handler puts on the context under its own key (`OWNER_TEXT_KEY`, from `context.text`): never in
  `current_message_parts`, whose code-written parts would let a quote of a label pass. Not found: the item is stored as
  `sender_judgement` and the result says so (a paraphrase must not lose the owner's item).
- `voice` (`is_voice_call`): `owner_words` (A2), with `quoted_owner_words` = only the owner's own lines on the call: the
  last two runs of `user`-role exchanges of the structured call context (a run ends where a line not his begins: the
  request that started this errand and his answer to Lelik's offer to pass it on, or the one run when there is one; at
  most `CALL_OWNER_WORDS_MAX_CHARS`, its end kept), which the Alek gateway joins in code and puts on the routed
  run's context (`CALL_OWNER_WORDS_KEY`, `voice_errand.call_owner_words`); with no line of his, Lelik's request alone
  (timestamp stripped), still as his words. Lelik's lines, the gateway's header and caveat and "Lelik's note" never count.
- `background` (a `notify` run: `run_origin` starts with `background:`): always `sender_judgement`, never a quote (A4).

**Storage.** A subcollection of the project record, `{prefix}projects/{user_id}:{slug}/project_inbox/{item_id}`, beside
`usage/summary` (ENG §11.4): prefix and tenant come with the record, export and the future project data deletion cover
one tree, and the query "state == new" is a single-field equality (the few open items are ordered in code), so
"Composite indexes: none" (ENG Invariants) still holds.

**The port.** `ProjectInboxPort` (`src/ports/project_inbox_port.py`): `put(item)` (create-only by id; an existing id
returns the stored item), `hold_open(user, slug, turn_id, now)` (a transaction: the `new` items not held by a live turn
become held by this one, and are returned), `take(user, slug, ids, seq, generation)` (only items held by that turn move),
`drop(user, slug, id, reason)`, `drop_all(user, slug, reason)`, `open_count(user, slug)`. Implemented by
`FirestoreProjectStore`, as `ProjectSpendRecorder` is (`src/ports/project_spend_recorder.py:10`): a system boundary
with a test substitute, narrow so the specialist and the handler never hold the whole project store.

**Retention.** `taken` and `dropped`: `purge_after` = then + 30 days (the stored turn and later the archive hold what
was shown); `new`: none; a Firestore TTL policy on the `project_inbox` collection group's `purge_after`. The name is
`project_inbox`, not `inbox`: a TTL policy is set on a collection-group name and covers every collection of that name
in the database, so a generic name would expire any other store's `inbox` too.

**Dedup.** The id makes a retry (the engine's, the coordinator's, the specialist re-calling) one item; the result of
every send lists the items this turn already sent to that project, so the model does not send one twice in other words.
The id holds the normalized text beside the quote, so two different items resting on one quote stay two items, the same
text sent twice in a turn is stored once, and a resend of an item withdrawn earlier in the turn is not sent again.

### 4.4 Sending: through the projects specialist

**The delegation payload.** Smart delegates `manage_project` as today: `query` in natural language (which project, as
the owner named it, and what to hand over); one new `context_schemas` field, `quoted_owner_words` (string): "Only when
handing something to a project's inbox: the owner's own words from his current message that the item rests on, copied
exactly. Code checks them against his message; words he did not write make the item your judgement, which the project
will put to him before acting." The capability description gains two sentences: the specialist hands information to a
project's inbox from anywhere but that project's own channel, and the project takes it up when the owner next writes
there; projects' files are written only from their own channels, so this is the way to put something into one from
elsewhere. The delegate tool's declaration changes once at deploy: the main chat's cached prefix is rewritten once, and
every project's next turn reads its history cold once (its tool list holds the same declaration). A one-time cost.

**Where it is offered.** The tool `send_to_project_inbox` joins the place-chosen tool set
(`project_management_tools.declarations`). Both gates (`_offer_projects` and `refusal_reason`) decide VOICE and
BACKGROUND first, before the Slack check, `turn_channel` and `place()`, which a call or a background run cannot pass:
- **PRIMARY** (the owner's primary chat, on any platform, A3): the target by any of its names (`match_projects`); when
  the words name none exactly, the specialist reads the board and answers with the projects whose name or description
  fits, for Smart to ask the owner which; it never picks one by its own judgement. A Telegram primary gets the
  specialist with reads, `send_to_project_inbox` and `withdraw_inbox_item` only (no proposal: they carry a Slack
  button). If the build finds the Telegram path non-trivial, v1 ships Slack-only and the owner is told (A3).
- **PROJECT** (another project's channel, which members may read): an exact name only, no list of near names; the
  room's own project is refused ("say it here: this is its channel").
- **VOICE**, a new `ProjectPlaceKind`: `task_entry` VOICE, chain exactly `[*VOICE_CALL_CHAIN, projects_agent]` (as
  `external_task_agent.py:116-122`), `_entry_chain_holds` on Smart's side (`smart_response_agent.py:944-953`). Tools:
  `list_projects`, `send_to_project_inbox`, `withdraw_inbox_item`; no proposal.
- **BACKGROUND**, a new `ProjectPlaceKind`: a run `notify` started (`run_origin` `background:…`), chain exactly
  `[projects_agent]`. Tools: `list_projects` (names only) and `send_to_project_inbox`, exact names only, every item the
  sender's judgement (A4). Such a run may read outside content (an email): what it sends is untrusted-wrapped at
  delivery and acted on only after the owner's yes in the project, which is what makes this entry safe; the open cap
  bounds a runaway sender.
UNBOUND channels get no sending.

**The tool a model reads** (texts in `src/domain/project_management_texts.py`, shipped by deploy; explain, then rules,
no examples): what the inbox is for (a project's files are written only from its own channel, so that its conversation
and its fold stay the one account of the work; the inbox is how anything from elsewhere reaches it); when it is read
(on the owner's next message in that project: nothing wakes the project, so the item may wait for days); who reads it
(the project's bot, in a channel other members may read: send what belongs to the project's work and nothing private
beyond it); what the project does with it (acts on the owner's own words, puts everything else to him first); that a
file goes by its ref only and may be gone by then. Parameters: `project` (as the owner named it), `text` (one
self-contained item: it is read without this conversation), `file_ref` (optional). One call per item.

**What the sending chat sees.** The specialist's answer is composed by code from the tool results (as today): the
item's number and the project's display name; whether it is marked as the owner's words or the sender's judgement, and
why; where it waits ("until his next message in the project's channel", or "until the project has a channel again");
the items this turn already sent there. Smart relays it in one line. The main session stores only the owner's message
and Smart's answer (R3).

**Refusals** (results, not errors): an unknown name (near names in PRIMARY only); a closed project ("closed on <day>
as <outcome>; it takes nothing"); the room's own project; `MAX_OPEN_ITEMS` (30) waiting ("the owner has not been there
since; tell him rather than add more"); an empty text; a gate refusal (place, entry).

**Withdrawing.** `withdraw_inbox_item(project, item)` drops an item still `new` on the owner's request (CHAT or VOICE).

**Spend.** A send runs in the sending turn: no tag in the main chat, a call or an ordinary background run; the sending
project's `turn` tag in a workroom (ENG §11.2 inheritance). One specialist call per send, at its configured tier.

### 4.5 Skills drive the routing — no new mechanism

An owner skill is a trigger line in Smart's catalog and a body loaded on demand (`AGENT_SKILLS_RFC.md` §5-§6). A skill
like "when I talk about the shed — its roof, the felt, the door — hand what I said to the garden-shed project" is
followed by Smart wherever the specialist is offered: it delegates `manage_project` with the target named and his
words in `quoted_owner_words`. The skill decides *that* and *where*; code decides *whose words* and *from where*, so a
skill cannot make the bot's judgement pass as the owner's. The board block (§4.9) is what puts the project in front of
Smart so that the trigger fires (A7). Nothing else is added: the catalog, `use_skill`, `draft_skill` and `$skill save`
serve as they are. A missed trigger means no send, never a wrong write.

### 4.6 Delivery: the owner's first turn in the project

**Read and hold.** On an owner turn in a workroom (never a member turn, a background run or the Quick fallback), the
handler calls `hold_open` with the turn id after reading the project record, and puts the held items on the context
under `PROJECT_INBOX_KEY`. Holding by turn id keeps two concurrent owner turns from showing one item twice: the second
skips items a live turn holds; a hold older than 30 minutes is no longer live (the stale-turn bound of
PROJECT_CHANNELS_RFC §5.2 delta), so a turn that died frees its items. `_specialist_context`
(`agent_coordinator.py:39-44`) drops the key, so items never reach other specialists or a Cloud Task body. A failed
read is logged at ERROR and the turn goes on without them.

**Shown as a turn-local part (R1).** Smart takes the held items oldest first, at most `SHOW_MAX` (8), and appends one
part after the owner's own words, marked `turn_local`, like the turn event: a header keyed with the turn's key, the
lines outside the key. The header, code-written English (`src/domain/project_inbox_texts.py`, shipped by deploy), says:
these were handed to this project from elsewhere since the owner was last here, because only this channel writes the
project's files; none of it is his message in this turn; an item marked as his own words is a request he made
elsewhere (in another chat or relayed on a call) and can be carried out, saying what was done; an item marked as the
sender's judgement is a proposal to put to him, acted on only after his yes; a decision of the project still needs his
word here; a file named by ref may be gone, and then say it is no longer available; other members may read the reply;
say briefly what came, before or within the answer to his message, whichever fits. Each line: the item's number, the
source ("main chat", "project <title>", "a voice call", "a background run: <origin>"), the day, `owner's words: "…"`
when marked so, the sender's text inside the untrusted wrapper, the file ref. Past the cap, one line: "and K more wait;
they come with the owner's next message". The project block, the frame and the stored history are untouched; the
guidance rides in the header, so no project block is rebuilt and a turn with no items carries nothing.

**Recorded in the stored turn, by Smart.** The shown items must stay in view for later turns and the fold, without
changing the stored bytes up to the own words. Smart, which already builds the turn's activity strings and returns them
for the handler to store (`conversation_handler.py:1355-1367`), prepends an inbox note to the tool activity and the
prompt activity, and returns the ids it showed in its metadata (it is Smart that cuts the list at the cap). The note is
a code note, never a statement in the bot's voice: `Inbox note: ` lines with the number, source, day, whose, the quoted
owner words, the sender's text still inside its untrusted wrapper, the ref. Why the model message: it is written to
the cache on the next turn anyway, the keep-alive drops it (`project_keepalive_agent.py:163-164`), and a part appended
to the user message would move OpenAI's previous-user breakpoint off the own words (`openai_adapter.py:579-610`) and
miss the whole history. The fold's quote check reads only owner turns' `text` (`project_fold_task.py:259-262`), so a
decision quoting an item is refused by code; the item has no seq, no owner mark, no `turns` line (R2). One sentence in
`OUTPUT_FORMAT_PROJECT_FOLD` (token upload) tells the fold what an inbox note is and that a decision from it needs the
owner's yes in a later turn.

**Taken.** The handler only calls `take`: after `_save_project_owner_turn` stores the turn
(`conversation_handler.py:1344-1385`), with the returned ids and the turn's seq and generation. A long turn stores its
answer as the `late:` background pair, so the take runs in `_finish_long_turn`'s success branch with that pair's seq;
`save_late_answer` is changed to return the stored turn, Smart's inbox note goes into the late pair's model text, and
`take` accepts a background turn's seq. A turn not stored, answered by the fallback or unanswered takes nothing; its
hold lapses and the items show again. A failed `take` is logged; the item shows once more, and the earlier turn's note
lets the bot see it was raised already.

**Waiting items (A1).** Nothing is posted anywhere. `$project` status gains one line when `open_count` > 0, a new
localized `PROJECT_INBOX_WAITING` ("New items wait in the inbox: N"); a failed count leaves the line out.

**Closing (A5).** `ProjectCommandService.close_project` calls `drop_all(reason="project_closed")` after the close is
recorded (ENG §9); a repeated press drops nothing more. A reopened project starts with an empty inbox.

### 4.7 Cost and failure

- **No wake-up, no new background job:** nothing runs when an item arrives; no new spend tag kind (R5).
- **One item** costs one specialist call in the sending turn, then ~50-400 uncached input tokens in the one project
  turn that shows it, then the same tokens written once to the cache with the next turn's history and read at 5-10%
  after (PROJECT_CHANNELS_RFC §5.4). It is the project's `turn` spend.
- **Pile-up:** at most 8 items shown per turn, each text at most 1,500 characters, so at most ~4k added input tokens,
  well under the ceiling fold (ENG §4, §10); sending stops at 30 open items.
- **Fold:** the note is part of a turn, so it is folded, kept or archived with it; items never shown never reach the
  fold. A pending fold does not block a send or a take (they touch the inbox, not the session).
- **Failure:** a store error at send is a failed result ("not sent"), never a partial item; at delivery a read error
  skips the inbox for that turn; at take the item shows again. No path loses an item silently.

### 4.8 The deferred bus and the reverse direction

The item already has the bus shape: an `addressee` (`kind`, `ref`), a `source` (`kind`, `ref`, the turn), provenance set
by code (`whose`, `quoted_owner_words`), a body (`text`, `file_ref`) and a state. A project is one addressee kind whose
delivery policy is "the owner's next turn there, as a turn-local part, recorded in the model message". A later bus adds
addressee kinds with their own policy and moves the store from the project's subcollection to a per-owner collection
keyed by addressee, with no change to the item. The reverse direction R7 fits the same shape: a digest built by code
from each project's new `log.md` lines is an item addressed to `main_chat`, source `project`, whose `fold`; its policy
cannot be a turn-local part (the main chat marks no part) and must not be a user message the consolidator reads as the
owner's, so it would be a literal post plus the bare-frame pair the consolidator discards, as the closed project's
reminders are (ENG §9).

### 4.9 The board in the main chat's prompt (A7)

Sending starts with Smart noticing that what the owner said belongs to a project. It cannot ask the specialist on
every message, the intent description names no project (`agent_manifest.py:766-779`), and the owner's routing skills
fire only when the projects are in front of it. So Smart's prompt in the primary chat, and on a call, carries the
board's open projects.

**The block** `open_projects`, shaped like `active_reminders` (`prompt_assembly_service.py:599-643`): a named block whose
`//` header lines say what it is and how to act on it, then one `    - ` line per open project, oldest first:
`model_name` (`src/domain/project_names.py:136-139`) and the description (`render_board_line`, the head of the
specialist's own list line, so the board has one format). The header explains first, then gives the rule: these are
the owner's open projects; a project's files are written only by its own conversation in its channel, and what its
work needs (a decision, a fact, a task, a file) reaches it from elsewhere only as an inbox item through the projects
specialist, waiting until the owner next writes in the project's channel (or until it has one). The list is there so
that a skill in `available_skills` that routes his words to a project can fire, and so that Smart knows which project
he means when he asks to pass something on. An item is handed over when such a skill or his own request says so; when
neither does but his message carries something the project's work needs, Smart may say so once, in one line, as a
statement (if he agrees later, the item rests on words outside his current message, so it is stored as the sender's
judgement and the project asks him before acting); a question about a project, or a project merely named, is answered,
never offered. Names and descriptions only: the specialist has the rest. The list is a snapshot taken at the start of
the request. Closed projects are left out; with no open project there is no block. The block is shown only where the
projects specialist is offered and `manage_project` is available to the user (not turned off on his profile).

**Where it sits** (owner, 2026-12-04, §2). After the cache marker, right after `active_reminders` and before the date,
the query context and the turn key: the main chat's cached static part is never touched, whatever the board holds, as
the reminders block already does. Shown when the turn is the owner's own in his primary chat (any platform, A3) and
when the Smart is the one a call reaches (`VOICE_CALL_CHAIN`, `_entry_chain_holds`): nobody else reads either. Never in
a workroom (there the system prompt is the generation's cached prefix, PROJECT_CHANNELS_RFC §5.3, and the per-turn
parts move into the last user message), never in an unbound channel others may read or another project's channel,
never in a background run, never in a Smart reached by any other delegation. Smart reads the place once per turn
(`_chat_place`, shared with the specialist's offer) and the board once (`ProjectManagementService.open_projects_board`,
one `list_projects`), concurrently with the facts and the skills; a failed read leaves the block out and the turn goes
on.

**Size and cost.** A line is the title (≤ 80 characters, `project_names.py:37`), the slug, the aliases (≤ 5 × 40,
`:38-39`) and the description (≤ 160): about 170 characters, ~45 tokens, for a typical project with a title and no
aliases, ~115 at every cap; the header ~380 tokens (about 1,700 characters). Ten open projects: ~830 tokens, uncached
input on every turn's first call (the dynamic part is never cached): at the main tier's Sonnet 5 input price
(`src/domain/billing.py:236`, $2/M) about $0.0017 a turn. The owner chose this over the cached placement (before the
marker, ~$0.0001 a warm call) to keep the main chat's cached prefix as it is.

**What it does not do.** The block helps Smart notice; it routes nothing. The specialist resolves the target (§4.4) and
code sets the provenance (§4.3).

## 5. Slices and test plan

Each slice is one PR with its docs (ENG, `DATABASE_SCHEMA.md` §3.8). Order: after `feat/project-description` is on
`main` (§2), S1, S2, S3, S4, S5; S5 (the gate) never deploys before S3.

**S1 — the store.** `src/domain/project_inbox.py`, `ProjectInboxPort`, the Firestore methods, an in-memory fake, the
TTL policy (an ops step in the PR), open items in the user data export. Tests (a store kit over the fake and, under
`make test-cloud`, Firestore): `put` with an existing id returns the stored item and writes nothing; `hold_open` returns
`new` items not held by a live turn, skips those held by another live turn, retakes a hold older than 30 minutes;
`take` moves only items held by that turn and records seq and generation, a second `take` changes nothing; `drop` and
`drop_all` set the reason and `purge_after`; `purge_after` is absent on `new` and +30 days on `taken`/`dropped`; no
field is named `expires_at`; every document carries `account_id`.

**S2 — delivery** (inert until S3: nothing sends yet). Hold at read, the context key and its removal in
`_specialist_context`, Smart's turn-local part, Smart's inbox note and shown ids, `take` after an owner turn and after a
long turn's late pair, the status line. Tests: the request's last user message is the own words then the inbox part,
marked `turn_local`, keyed header and lines outside the key; the stored turn's `text` and `text_parts` equal the
owner's words alone; the stored model message starts with `Inbox note:` lines and the sender's text keeps its untrusted
wrapper; the keep-alive byte-for-byte test (`tests/unit/agents/test_project_keepalive_agent.py`) passes unchanged; a
decision quoting an item's words fails `DECISION_QUOTE_NOT_OWNERS`; a specialist delegated from that turn gets no
inbox key; nine items show eight and a count line, the ninth stays `new`; a save failure, a fallback answer and an
unanswered turn take nothing; a long turn takes its items with the late pair's seq; a member turn and a background run
read no inbox; a read failure logs ERROR and the turn answers; `$project` status shows the line only when items wait.

**S3 — sending.** The tool and its texts, `quoted_owner_words` in `context_schemas`, the description, the VOICE and
BACKGROUND places, the primary chat on any platform (A3), `withdraw_inbox_item`, `OWNER_TEXT_KEY`, `project_run_slug`
in `notify` and the spend tag, `drop_all` at close. Tests: the tool schema has no source or whose field; the source is
`main_chat`, `project`, `voice` or `background` from the context alone; a quote found in the owner's text → owner's
words; a quote matching only a code-written part (an attachment label) → judgement; a voice send → owner's words with
the relay as the quote; a background send → judgement whatever the payload says; a closed project, the room's own
project, an empty text and the open cap are refused; PROJECT and BACKGROUND resolve exact names only and list none; a
retried call stores one item and the result lists this turn's items; `refusal_reason` passes
`[*VOICE_CALL_CHAIN, projects_agent]` and a background run, and refuses a deeper chain and an UNBOUND place, deciding
VOICE before the Slack check; a Telegram primary is offered reads and sending only; a send from a workroom records spend
under that project's `turn` tag; a project reminder fired in the main chat carries `project_run_slug` and is that
project's `turn` spend; a close drops every `new` item. No new entry point (the specialist runs inside existing ones).

**S4 — the board block.** `open_projects` in Smart's prompt after the cache marker, next to `active_reminders`, in the
primary chat and on a call (§2, 2026-12-04). Tests: the static part before the marker is byte-identical with and
without open projects, and the block follows `active_reminders` and precedes the turn key; it lists open projects only,
one line each with name and description (or "no description yet"), and no open project is no block; a call request
carries it after the marker; it is absent (and not read) in a workroom, an unbound channel, another project's channel,
a background run and a Smart reached by other delegation; two requests with the same board give the same prompt bytes;
a rename changes only the part after the marker; a failed read leaves it out and the turn answers.

**S5 — the gate.** `parse_workspace_path(room, projects)`, `WorkspaceCall.room`, the lazy resolver, the note. Tests
(a domain table and the service): every mutating command (`create`, `str_replace`, `insert`, `delete`, `rename` source
and destination, `copy` destination, `restore`) on `projects/<other>/…` is refused with `foreign_project`; the same in
the room passes; a `projects/` subfolder that is no project and a top-level `projects/x.md` pass; reads pass;
`write_background`, `replace_background`, `append_background` and `replace_owner_file` are never gated; the resolver is
not called for a turn that touches no foreign project folder and once at most otherwise; a resolver error refuses the
command; a project reminder fired in the main chat writes its own project's files.

**Delta as built, S5 (2026-12-14).** The gate is as §4.2 says, with these differences:
- **The read twin** (owner decision 2026-12-14, PROJECT_CHANNELS_RFC §5.9): a run bound to a project (`room` set) is
  refused a read (`view`, `history`, `grep`, a `copy` source) under another project's folder, and a listing or a search
  over `""` or `projects/` leaves those files out; a run of no project reads as before. Same rule, same place, same
  lazy list. §4.2's "reads pass" holds for runs of no project only.
- **The refusal is a `Tool error:`** that says the path belongs to another project and that this run works only on its
  own project (in a run of no project: that a project's files are changed only by its own runs). It does not say the
  file can be read here (not true for a bound run) and points to no other route: the board block (§4.9) already says
  how to hand a project something. A failed read of the project list is a `Tool note:` asking to try again.
- **Where the slugs come from:** `WorkspaceService(project_slugs=...)`, wired as `ProjectRegistryGuard.slugs` (one
  `list_projects`), memoised per execution in `WorkspaceSession.project_slugs` and handed to every `WorkspaceCall`
  beside the command; the handler builds no resolver of its own.
- **The room is the execution's, not the handler's:** `project_inbox_sending.project_room` of the run's context (shared
  with the sending path), held for the execution in `src/domain/run_project.py` (set by `BaseAgent.process` and by
  `AgentWorkerHandler` around a queued task) and read where the rule applies, so no caller passes it.
- **Reads outside the workspace tool** apply the same rule: every `workspace:` ref read passes
  `FileConversionService._read_workspace` (the coordinator's `file_ref` prefetch, `open_file`, `send_file_to_user`, a
  drive copy's source, the generators' reference images, `draft_skill`'s `from_file`, an external task's files).
  `decisions/project_workspace_gate.md`.

Tests: `tests/unit/services/test_workspace_project_gate.py` (the domain table, the service, the per-execution read of
the list, the binding from the run's context, every reader above, and that a finished bound run leaves no project
behind), and the production wiring in `tests/unit/composition/test_workspace_wiring.py`.

## 6. Rejected alternatives

- **A top-level Smart tool** ("send to project"): rejected by the owner for the orchestrator's consistency (§2).
- **Keep writing project files from elsewhere** (today's path): two writers of one project, the workroom's conversation
  and fold blind to the change, and a call or another channel editing a project nobody is looking at.
- **A wake-up run** in the workroom on arrival: pays a cold-cache first turn for nothing the owner is there to answer.
- **A notice in the project's channel when items arrive:** the owner wants only the status indicator (A1).
- **The item as a stored session turn** (member- or background-kind): it would get a seq, a `turns` line for the fold
  and stored bytes in the history (R2).
- **The items in the project block or the frame:** every arrival would rewrite the cached prefix of every later turn.
- **The record as a stored part after the owner's words:** moves OpenAI's previous-user breakpoint and misses the whole
  history every turn after (§4.6).
- **The handler writing the record:** Smart already owns the activity text and the cut at the cap; one writer.
- **The owner's whole message as "his words"**, or a quote checked against all message parts: carries unrelated
  main-chat text into a channel others may read, or lets a quote of a code-written label pass.
- **The specialist's model sets whose words or the source:** a model's claim; code reads both from the context.
- **An inbox file in the project's folder:** an outside write into the folder the gate closes, with no state, no dedup
  and no delivery unless the model happens to read it. **Copying handed-over files** into a file inbox: rejected (A6).
- **The board before the cache marker** (after the skills catalog, cached): cheaper per call, but it changes the main
  chat's cached static part, which the owner keeps as it is (§2, 2026-12-04).
- **No board:** the owner's routing skills would rarely fire (A7).
- **The memory inbox's store:** another consumer, another check, another lifecycle.
- **The general bus now:** deferred by the owner; §4.8 keeps the shape ready.

## 7. Docs to update at implementation

`docs/05_building_blocks/project_channels/ENGINEERING.md` and `README.md` (a § Inbox, the gate under Invariants, the
board block), `PROJECT_CHANNELS_RFC.md` (a pointer in §5.9), `docs/08_concepts/DATABASE_SCHEMA.md` §3.8 (the `inbox`
subcollection), `docs/05_building_blocks/agent_skills_workspace/README.md` (the gate beside the owner-only and
fold-owned files), `docs/05_building_blocks/prompts/README.md` (the board block), `src/agents/CLAUDE.md` (the projects
specialist's new places and tools), the RFC index (`docs/10_rfcs/README.md`), and a decision record for the gate and
the recording choice of §4.6.
