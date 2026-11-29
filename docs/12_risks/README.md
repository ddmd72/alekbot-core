<!-- human-doc
about: none
-->

# 12 Risks: what the design lives with

Every design accepts some risks in exchange for being simple enough to build and keep running. This page names the
main ones in plain words and says how the system lives with each: what holds it in check today, and what would make
it urgent. The itemised list, each entry with where it sits and what would fix it, is the engineering
[register](./IMPLEMENTATION_ROADMAP.md).

## Everything assumes a single instance

The main service, the drive indexer and the voice relay each run as exactly one instance, and some guarantees quietly
rest on that. Turns in a Slack thread are kept in order by a lock that lives in one process. A queued task whose
earlier attempt died is taken over by its retry, because no other process could still be working on it. A long turn
that is marked as running but unknown to the live process is reported lost. Both audio legs of a web call must reach
the same relay process.

For one owner and a few invited users one instance is plenty, and the limit is written into the deploy, not left to
chance. The risk is that someone raises the instance cap as if it were a setting. It is not: growing past one
instance is a redesign, with relay shards for calls and a liveness signal that does not mean "this process"
([topology](../07_deployment/TOPOLOGY.md)).

## Prompt injection stays a residual risk

The system reads a great deal of text it did not write: files, mail, web pages, what outside assistants send. Any of
it can contain orders addressed to an assistant. The design meets this in layers. Outside text reaches the models
inside a wrapper that marks it as data, and the prompts say plainly that such text is never an instruction. Risky
parsing runs in sandboxes that hold nothing worth stealing. The agents that read drive documents and classify or
describe mail while it is indexed have no tools at all, so a hostile document can at worst spoil its own description. Memory is written only by paths the owner confirms, and
work handed to outside workers leaves only after the owner has confirmed it
([trust and untrusted content](../08_concepts/trust_and_untrusted_content.md),
[untrusted-content sandbox](../05_building_blocks/untrusted_content_sandbox/README.md)).

What remains is honest. Smart still holds real tools: memory search, web fetches, drive changes, documents. Between a
hostile document and those tools stand the wrapper and the prompt's instruction, and whether the model obeys that
instruction is measured by an evaluation case, not enforced by a guard in code. One guard is enforced: in a run the
owner is not watching (a reminder, the daily review, a call, other background work), once passages of a document have
been read, a later step may not change the drive; a chat turn is not gated, because the owner sees it. A document can still
steer what its own description says, and so mislead an answer about itself. Text in a chat message can try to push
the router into rating a task as harder than it is, which costs money but opens nothing
([user drive](../05_building_blocks/user_drive/README.md),
[decision](../04_solution_strategy/decisions/triage_prompt_injection_deferred.md)).

## No rate limiting on the web side yet

The Cabinet and the other web routes have no per-user limit on how often they may be called. With a whitelist that
admits only the owner and a few people they know, that is harmless. It stops being harmless the day the whitelist
admits strangers: then enumeration and spam become possible. The same moment makes another gap matter: some error
answers still carry the text of the exception, which can name internals. Both are in the register, to be fixed
before access widens. The interface for outside workers is the exception and already limits each worker.

## Dependence on model providers

Almost every step of thinking is a call to an outside model provider. Providers retire models, change prices, change
their interfaces and have outages. The design keeps that dependence at arm's length. Agents ask for a tier, never for
a model, so a model change is a setting, not a code change. Several providers stand behind one interface. A failed call
fails over once to another provider, Smart can rotate providers for a whole turn, and when everything fails the owner
still gets an apology instead of silence. A few memory agents deliberately have no fallback, because a cheaper wrong
answer would be written into memory. Prices are kept with dates, and a dated announcement outranks the public price
catalogues, which lag behind. Contract checks and a weekly comparison of the providers' published specifications catch
interface drift ([model providers](../05_building_blocks/model_providers/README.md),
[providers and tiers](../08_concepts/providers_and_tiers.md), [quality](../11_quality/README.md)).

The gaps are known. A single failed call tries only one fallback provider, not all the allowed ones. Many libraries
are not pinned to exact versions, so a deploy can run a newer library than the tests did, and tests that mock at the
library's boundary cannot see the difference.

## Cost without a hard cap

By the owner's choice there is no binding budget. Every call's cost is recorded on the account it belongs to, and a
daily alert warns when spending passes a threshold, but it never stops a request: a wrong counter must never switch the
bot off. The risk is a runaway that costs money until someone reads the alert. Cost is held down instead by choosing
the tier by the task's complexity, and by never retrying paid work such as a deep-research run or an image or video
render ([billing and quota](../05_building_blocks/billing_and_quota/README.md)).

## One developer

The system has one developer, who is also its main user, and most of its code is written with AI assistants. That is
a risk in two ways: knowledge sits in one head, and generated code arrives faster than it can be read. The design
answers both. It chooses what is easy to maintain over what is elegant. Rules that matter live in tests and gates, and
the one who writes code never edits a test to make it pass ([quality](../11_quality/README.md)). Documentation is kept
current by checks, so that knowledge also lives in the repository. Deploys are manual, at a moment the owner picks,
because there is no staging and no second pair of eyes between a merge and the system relied on every day
([decision](../04_solution_strategy/decisions/ci_present_cd_deliberately_absent.md)).

## Where to start reading

- docs/12_risks/IMPLEMENTATION_ROADMAP.md: the register of open risks and technical debt.
- cloudbuild-dev.yaml: the instance caps each service runs with.
- src/utils/rate_limiter.py: the token bucket that the web routes do not use yet.
- src/domain/billing.py and scripts/validation/price_consensus.py: the prices and their dated changes.
