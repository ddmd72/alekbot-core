<!-- living-doc
covers: none
-->

# Writing a Prompt Token

How to write or edit a token: one stored fragment of an agent's system prompt. Why prompts are stored data shaped like
code is told in [Prompts as data](../08_concepts/prompts_as_data.md); how tokens are assembled into a prompt is in the
[prompts block](../05_building_blocks/prompts/README.md).

## Rules

- **Scope everything.** A token holds bare block content. A sentence outside a block is global and leaks into every
  agent that includes the token.
- **Do not redefine personality** in a non-personality token. Personality blocks (`archetype`, `voice`,
  `humor_engine`) and functional blocks (`policies`, `protocols`, `cognitive_process`, `output_format`) stay apart;
  tokens extend the agent class implicitly.
- **Steps must be concrete.** "Think", "do something", "return result" give the model nothing to follow. Name the
  action and the check: what to identify, which tool to call, what to verify, what to deliver. For a sequence, prefer a
  numbered `steps: [...]` list with a verb per step.
- **Explain, then rule.** Use `//` comments for intent; the model reads them as the developer's reason. Per the root
  `CLAUDE.md`, a prompt text first explains what its output is for and which gap it bridges, then states the rules; it
  contains no examples (models copy them) and what must hold is enforced in code.
- **Choose between rules and judgment per case.** A domain default ("this data type goes in this format") gives
  consistent behaviour for known types; a quality question ("would this help?") leaves novel cases to the model but
  tends to be answered "no" for simple ones. Mixed — defaults plus an override — is the usual choice.
- **No runtime data in a token.** Biography, history, date and reminders are injected by code after assembly. A
  variable inside a token is dead text, and anything per-request above the cache boundary breaks caching.
- **A selectable alternative shares its default's class and category**, or the override that should swap it does
  nothing.
- **A token is not live until uploaded.** Tokens ship by token upload, not by code deploy, and the assembled static
  template is cached per instance (`PromptAssemblyService._assembled_cache`, TTL `cache_ttl`), so an upload reaches a
  warm instance after the TTL, a restart or `invalidate_cache()`. After an upload, check the logs for tokens that
  failed to load: a missing token is left out with only a warning.

## Where to look

- Real tokens to copy the shape from: `prompts_snapshot/tokens/` (`COGNITIVE_PROCESS_*`, `PROTOCOL_*`,
  `OUTPUT_FORMAT_*`); the mirror and the edit workflow: `prompts_snapshot/README.md`.
- Assembly and block order: `src/services/prompt_v3/prompt_assembly_service.py`.
- Prompt text rules: the "Code Conventions" section of the root `CLAUDE.md`.
