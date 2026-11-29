<!-- human-doc
about:
  src/locales/
  src/adapters/file_localization_adapter.py
  src/ports/localization_port.py
  src/ports/language_service_port.py
  src/services/language_preference_service.py
  src/services/language_resolver.py
  src/services/localization_service.py
  src/domain/language.py
  src/domain/ui_messages.py
  src/domain/owner_language_block.py
  src/composition/language_setup.py
-->
# Languages: what the bot says and what it answers in

## What it is for

A user sees one language setting in the Cabinet. Behind it are two different things that work through unrelated
mechanisms and that only a single form keeps in step.

- **The interface language** is the language of the bot's own fixed words: status phrases while it thinks, prompts for
  a file sent without text, short system messages. These are strings kept in code, one set per supported language, and
  they are chosen per request.
- **The response language** is the language the model answers in. It is not set in code at all. It is a policy
  fragment inside the model's instructions. By default the model mirrors the language of the person it is talking to.
  The owner can instead fix a language, and then the instruction says to keep it.

This block exists so that both settings are resolved in a predictable way, and so that adding a language or changing a
preference has one clear path. It does not translate what the model writes, and it does not detect the language of the
user. The set of languages for voice transcription is a separate, open list and is deliberately not tied to the
interface languages.

## How it fits

- The chat platforms (see [chat platforms](../chat_platforms/README.md)) resolve the interface language right after
  they authorize a user, and draw their status phrases from it.
- The prompt machinery (see [prompts](../prompts/README.md)) carries the response language as an ordinary swappable
  fragment. This block has no special path into the prompt: a fixed language is just another override.
- The Cabinet (see [user cabinet](../user_cabinet/README.md)) hosts the single form that writes both settings.
- Notifications, the drive, call text files, review questions and the voice web pages ask the resolver for the
  interface language when they need to write something fixed.
- Background work that starts a turn with no user words, such as the daily email review, needs the language decided
  in code. See [daily email review](../daily_email_review/README.md) and
  [delivery and notifications](../delivery_and_notifications/README.md).
- Voice calls (see [voice companion](../voice_companion/README.md)) treat the configured language as a default, not a
  lock.

Readers and the writer are kept separate on purpose. The part that only reads the language is small and safe to use
everywhere. The part that writes it also refreshes agents and sends a notice, so nothing that merely wants to know the
language may depend on it.

## How it works

**The interface language.** For each request the platform door resolves the language in a fixed order: the user's own
preference, then the default of the user's account, then the deployment's default. The reply channel is built with that
language and asks the localization service for each fixed phrase. Where a phrase has several variants, one is picked at
random each time, so the bot does not sound like a form.

**The response language, mirror mode.** This is the default. The standard fragment says to answer in the language the
user writes in. If the user switches language mid-conversation, the answer follows.

**The response language, fixed.** When the owner chooses a language and turns mirroring off, the system writes a small
override for that user, which swaps the mirror fragment for a fixed-language one. The prompt cache is cleared so the
next turn uses it. If notifications are available, the agents of the user are refreshed and an alert that carries the
new rule is sent to the conversation, so that the model has the policy in front of it even when earlier turns were in
another language. Going back to mirror mode clears the override and sends the mirror rule the same way. The chosen language still drives the interface
language in both modes.

**Background turns with no user words.** Mirroring depends on the words of a user. A reminder or a review that the
system starts has none, and its triggering message is written by code, often in English. Such a turn takes the stored
language preference if there is one; otherwise a mirroring user gets the interface-language chain and a fixed-language
user gets the deployment default. The language is named in the alert so the model has no reason to guess.

**Voice and other special cases.** For spoken replies, the fixed language is described to the model as a default, not a
lock, because a strict rule made the model refuse an explicit spoken request to switch. Text chats keep the strict
rule. Outputs that are produced from stored profiles, such as the summaries of calls, follow the interface-language
chain and not a fixed policy fragment.

**Unknown languages never break anything.** An unknown code falls back rather than failing, so a bad stored value
costs only a wrong language.

## Principles and what must never break

- **Two settings, one form.** They are written together by one call and nothing else keeps them in step. If a new path
  writes one of them alone, they will drift.
- **The response language is never decided in code on the chat path.** It is a prompt fact. Only turns that have no
  user words are resolved in code.
- **The override works only where a mirror slot exists.** Every agent profile that should honour the setting must keep
  the mirror fragment in a form that may be overridden. If it is locked, the setting silently does nothing.
- **A change must reach the next turn.** The assembled prompt is cached in each process, so saving a preference clears
  the cache, but it can only clear the process that served the request. Other instances catch up when their cache
  expires.
- **Validate before storing.** The parser for a language code never returns "nothing"; it quietly falls back to a
  default. The check that a code is supported must be explicit.
- **Fallbacks are deliberate and differ by layer.** The localization adapter falls back to English; a reply channel
  built with no localization falls back to Ukrainian. Do not unify them without reading why.
- **Adding a language touches several places.** A new language value, a new locale with every string, the registry, a new
  fixed-language fragment uploaded to the prompt store, the preference service's list of language fragments and its
  notice texts, and the hand-written language chooser in the Cabinet page. Missing one leaves a user stuck with an
  old fragment or without a notice.
- **Readers never depend on the writer.** See above.

## Decisions behind it

- [Multilingual support RFC](../../10_rfcs/MULTILINGUAL_SUPPORT_RFC.md): the design record.
- [Composition root consumers](../../04_solution_strategy/decisions/composition_root_consumers.md): why readers and the
  writer are built in different places.
- [Prompts as stored data](../../08_concepts/prompts_as_data.md): the idea that makes a language a swap and not a code path.

## Where to start reading

- src/services/language_preference_service.py
- src/services/language_resolver.py
- src/adapters/file_localization_adapter.py
- src/domain/language.py
- src/composition/language_setup.py
- src/locales/en.py
