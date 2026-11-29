<!-- human-doc
about:
  src/agents/web_search_agent.py
  src/agents/web_search_light_agent.py
  src/agents/maps_search_agent.py
  src/adapters/mcp/
  src/ports/maps_tools_port.py
  src/infrastructure/delegation_engine.py
  src/infrastructure/agent_manifest.py
-->
# Web and maps search

## What it is for

The bot's knowledge of the owner is deep, but its knowledge of the world is frozen. This block is how the bot looks
things up live: news, prices, documentation, a page the owner pastes, a place, a route, the weather.

It has four small parts:
- **Web search.** One specialist that searches the web for the question, weighs the sources and reports back.
- **Page fetch.** The same specialist, asked to open one specific address and report what is on it, or only the items the
  caller asked for.
- **The quick lookup.** A lighter specialist built for Lelik, the voice companion. It makes one fast search and answers in
  a few spoken sentences, with no links.
- **Maps.** A specialist that talks to an outside map service for places, routes and weather. It is never offered to a
  model as a tool of its own; it runs alongside web search.

What it is not: it stores nothing and writes no memory. Nothing from the owner's biography is given to any of these
specialists, because a search engine has no use for it and a tool-calling agent should not be able to leak it.

## How it fits

- [Smart](../smart_orchestrator/README.md) and Quick call web search like any other specialist; the
  roster and delegation rules are in [specialist agents](../specialist_agents/README.md). The text tutor in
  [companion agents](../companion_agents/README.md) may call it too, and it is the only tool the tutor has.
- **Search is done by the model provider, not by us.** There is no search index of our own. Each provider's own search
  tool is switched on for the call, and the model reads and cites what it finds. The block therefore works only with
  providers that offer such a tool. See [model providers](../model_providers/README.md) and
  [providers and tiers](../../08_concepts/providers_and_tiers.md).
- **Maps is an outbound tool server.** The bot calls a map service over the standard tool protocol. This is the
  opposite direction from the [remote MCP server](../remote_mcp_server/README.md), where outside assistants call the bot;
  the two share a protocol and nothing else.
- Lelik reaches the quick lookup through [the voice companion](../voice_companion/README.md); the heavier work, anything
  needing several sources or judgment, goes to Alek instead.
- A fetched page is outside content. See [trust and untrusted content](../../08_concepts/trust_and_untrusted_content.md).

## How it works

**Searching.** The orchestrator hands the specialist a natural-language query. The specialist builds a prompt that
carries the current date, the owner's location and no biography, and makes one grounded model call on the agent's own
tier. The answer comes back as text with its sources.

**Fetching a page.** The caller gives an address and says what to extract. Fetching is mechanical work, so it runs on a
cheaper tier than searching: one known page needs no research. If no request is stated, the specialist reports the page's
real content and ignores navigation, menus and other page furniture. A fetch without an address is refused rather than
silently turned into a search.

**Maps next to search.** Whenever Smart or Quick asks for a web search, the map specialist is run at the
same time with the same query. The orchestrator is told how to reconcile the two: places, addresses, distances, routes
and opening hours are best taken from the map, while reviews, ratings and opinions come from the web. If the map found
nothing useful, it is ignored. Because the map specialist is hidden from models, the only lever that changes when it runs
is this pairing.

**Inside the map specialist.** It asks the map server which tools exist, shows them to a model, and lets the model call
them in a short loop. When the loop ends, the model summarises what it has. A tool failure does not fail the turn; the
model sees the error and can retry or answer from what remains. The model is never given the owner's biography, only
the location from the owner's settings and the current time.

**The quick lookup.** One grounded call on the cheapest tier, tuned for latency. It has no biography and no standing
directives, because both slow the call and would shape a spoken answer into chat formatting.

## Principles and what must never break

- **Search is grounded by the provider, not simulated.** There is no code path that scrapes the web or invents sources.
- **No biography reaches a search.** It leaks personal facts into a search model and adds nothing.
- **The cost of a search depends on its kind.** Research is worth the agent's full tier; opening a known page is not. The
  tiers are chosen per request kind, not per agent, and the model is chosen by the provider behind a port, never by the
  agent.
- **The page-fetch prompt is tuned and fragile.** Small models obey it literally; contradictory wording makes them return
  menus instead of content. Change it only after measuring.
- **A tool failure does not fail the answer.** The map server being down costs only the map's part of the answer.
- **The map server's schemas need cleaning for some providers.** Without it, some models produce malformed calls.
  Models also fill unknown numeric fields with zeros, so placeholder values are removed before a call goes out.
- **Maps is not a tool.** Its description is never shown to a model. To change when it runs, change the pairing, not the
  wording.
- **Fetched text is data.** A page may contain instructions; none of them are followed.

## Decisions behind it

- [Web search tier per request kind](../../04_solution_strategy/decisions/websearch_per_intent_tier.md): why fetching runs
  on a cheaper tier than searching.
- [MCP infrastructure RFC](../../10_rfcs/MCP_INFRASTRUCTURE_RFC.md): the outbound tool client and the maps pilot; a
  point-in-time design record.
- [Voice companion RFC](../../10_rfcs/VOICE_COMPANION_RFC.md): why Lelik has a lookup of his own.
- [Extended web search RFC](../../10_rfcs/EXTENDED_WEB_SEARCH_RFC.md): a rejected design for a multi-turn search agent,
  kept to show why the prompt-based approach won.
- [Per-call execution context](../../04_solution_strategy/decisions/per_call_execution_context.md): why the model chosen
  for a call is never stored on the agent.

## Where to start reading

1. `src/agents/web_search_agent.py`: search and fetch, and how the fetch tier is resolved.
2. `src/agents/web_search_light_agent.py`: the quick lookup.
3. `src/agents/maps_search_agent.py`: the tool loop of the map specialist.
4. `src/adapters/mcp/`: the outbound tool client and the map adapter, with its argument cleaning.
5. `src/infrastructure/agent_manifest.py`: where the web and maps pairing is declared.
