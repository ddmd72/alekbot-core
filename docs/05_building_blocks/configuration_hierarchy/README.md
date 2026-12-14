<!-- human-doc
about:
  src/domain/setting_registry.py
  src/domain/config_resolution.py
  src/domain/account_level.py
  src/domain/config_admin.py
  src/domain/complexity_settings.py
  src/domain/model_settings.py
  src/domain/provider_catalogue.py
  src/services/configuration_service.py
  src/services/config_admin_service.py
  src/adapters/firestore_system_config_store.py
  src/ports/system_config_store.py
  src/composition/built_in_config.py
  src/composition/config_admin_setup.py
  src/web/cabinet_admin.py
  src/web/cabinet_owner.py
  src/config/system_owner.py
-->
# Configuration hierarchy

## What it is for

The system has many settings: which specialists a person may use, how much memory a prompt may carry, which model a
specialist runs on, which voice provider answers a call, how large a daily cost the owner wants to hear about. One rule
decides the value that applies to a given person at a given moment, and one place lets the system owner see and change
those values safely.

The rule is simple. A setting's value comes from the most specific place that sets it: the person, else their account,
else the system as a whole, else the default built into the code. A level stores only what it changes. Remove a value
and the setting goes back to inheriting.

This block is not about prompts or system skills, which have their own storage and their own override rules. It is not
about personal facts and consents, such as a person's timezone or languages, which only the person decides. And it does
not hold the model catalogue or the kill switches, which are code.

## How it fits

Almost every other block reads a setting from here: the orchestrator asks whether a specialist is available to this
person, the session window asks for its size, the agent factory asks which tier, provider and model each agent runs on,
the voice companion asks which provider and which life areas to open, billing asks for the alert threshold. They all ask
the same service and get the same answer, with a note of where the value came from.

The levels live where their owners already live. The person's level is part of the person's profile and the account's
level is part of the account (see [identity and access](../identity_and_access/README.md)). The system level is a single
stored document of its own. The built-in level is not stored at all: it is built at startup from the code that owns each
default, such as the agent declarations. This is what keeps tests and a brand new environment working with nothing in
the database.

The editing side is a part of the [Cabinet](../user_cabinet/README.md) that only the system owner can see.

## How it works

1. **A registry declares every setting.** Each declaration says what the setting is, what values it accepts, which levels
   may set it, where it is stored, how it is explained to the owner, and what a change has to refresh. A key the
   registry does not know is not a setting and is ignored at every level. The owner's screens are generated from the
   registry, so a new setting is one declaration and not a new screen.
2. **Levels have different reach.** Most settings can be set at all three editable levels. Some are only meaningful for
   a whole account, such as how much biography a cache keeps. The cost alert can be set for
   the system or for an account, never for one person. Some belong to the whole system only,
   such as the access list and the size of the session window. Personal consents are the person's alone and the owner's
   screens show them read-only.
3. **A resolver walks the levels.** For each setting it takes the person's value if present, then the account's, then the
   system's, then the built-in, and returns the value together with its source. Consumers read named accessors, never
   raw keys. The resolution is read fresh for quick decisions such as availability of a specialist, and once per build
   for things that are assembled and cached, such as an agent.
4. **A failed read lowers one level, not the whole answer.** If the system level cannot be read, the person's and
   account's own values still apply, so an outage of the system document never lifts a person's or an account's own
   setting. If the person or the account cannot be read, the system's values apply.
5. **The owner's administration area** sits in the Cabinet as a group visible only to the system owner. It shows three
   views: the system, any account, any user. Every row shows the effective value, which level it came from, and what the
   value would be without an own value. Models appear as two dense tables: one row per agent, and one row per task
   complexity for Smart.
6. **Nothing is written without a preview.** Edits collect into a pending set. The server computes a preview for each
   change: what the setting does, the old and the new effective value, who is affected, when it takes effect, what side
   effects follow and how to revert. Only after confirmation is the set applied, in one write per target. If anything
   changed since the preview, the whole set is refused and the owner previews again.
7. **A fresh proof for changes that widen reach.** Adding someone to the access list, or switching on sending a user's
   work to outside workers, needs a recent passkey or Google sign-in on the owner's session, in addition to the
   confirmation. Narrowing changes need only the confirmation.
8. **Effects reach the running system.** After a write, the affected users' cached agents are rebuilt on their next use
   and the biographical caches of affected accounts are refreshed. A cached agent also has a maximum age, so edits made
   outside the area still reach it.
9. **Actions as well as settings.** The same area lets the owner lock and unlock a user, reset a user's cached agent,
   clear the prompt cache and rebuild an account's biography cache. The owner cannot lock himself.
10. **Drift is shown.** When the code's default changes under a system override, the area flags it and offers to keep the
    override or take the new default.

The area covers access (which specialists are available, whether outside workers may be used, the access list), memory
and context limits, the models of every agent and of Smart by task complexity, voice and limits, and the owner inbox.
Prompts and system skills are outside this hierarchy and keep their own mechanisms.

The inbox group holds how each kind of inbox item is handled: when it is processed, at which local times of day, how
many days pass between runs, how long an undecided item waits before it moves to the Cabinet and how long a deferred one
is kept, plus two settings of the whole inbox, the quiet hours and the size of one digest. These are set for the system
and for a person, never for an account, and one kind of item can differ from another. Two value kinds exist for them: a
list of one to four local times of day, and one range of local times that may cross midnight. A value typed by hand that
does not fit its kind is ignored and the next level applies. What can only be judged together, such as an expiry that
must come after the move to the Cabinet, is checked after resolution, and a broken pair falls back to the built-in
values of that kind of item. Which kinds exist, and so which rows appear, is decided by the code that registers them.

A person sets their own level for voice notes in Cabinet Settings, under Voice: one choice of when notes are processed
and only that choice's own fields. Each change states the whole choice, so the values of the choice left behind are
removed and inherit again, and the same registry rules judge every value. The quiet hours stay one setting of the whole
inbox; they hold only notes processed right after recording, never a time of day the person chose.

## Principles and what must never break

- **One rule for everything.** A new setting never invents its own way of inheriting. Per-setting copies of the rule
  drift apart.
- **Levels are sparse.** Storing a value equal to what would be inherited hides later changes of the higher level. Only
  real differences are stored.
- **The built-in is code, not data.** Nobody edits it in the area. It is shown as a hint, and the system works with an
  empty database.
- **Reading never fails closed here, by decision.** A level that cannot be read is skipped and logged. The system keeps
  answering.
- **Only the system owner enters the area, and everyone else sees nothing.** The owner is one identity, not an account
  role. Anyone else gets "not found", as if the area did not exist.
- **A change that reaches other people is always previewed and confirmed.** This deliberately overrides the Cabinet's
  usual "a switch saves at once", because here one click can change another person's experience.
- **Turning off a specialist is not turning off a feature.** Availability gates the delegation of a specialist. It does
  not stop a scheduled job, a connector or a command that does a similar thing by another road. A feature that must be
  off needs its own gate at its own entry point.
- **Settings that are the person's own stay theirs.** The area never writes a personal consent.

## Decisions behind it

- The idea in plain words: [configuration levels](../../08_concepts/configuration_levels.md).
- [Configuration override hierarchy](../../10_rfcs/CONFIG_OVERRIDE_HIERARCHY_RFC.md): the rule, the registry, the
  storage, the preview and the owner's binding decisions.
- [Two-layer provider override](../../04_solution_strategy/decisions/two_layer_provider_override.md): how a provider
  choice is layered.
- [Agent tier default enforcement](../../04_solution_strategy/decisions/agent_tier_default_enforcement.md): why an agent
  type has a built-in default tier.
- [Cabinet redesign](../../10_rfcs/CABINET_REDESIGN_RFC.md): the shared components the area is built from.

## Where to start reading

- `src/domain/setting_registry.py`: every setting, its levels and its group.
- `src/domain/config_resolution.py`: the one rule, in code.
- `src/services/configuration_service.py`: how consumers ask for the effective value.
- `src/services/config_admin_service.py`: view, preview and apply.
- `src/composition/built_in_config.py`: where the built-in level comes from.
- `src/web/cabinet_admin.py`: the owner-only routes.
