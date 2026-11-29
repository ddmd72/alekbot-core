<!-- human-doc
about:
  src/domain/system_fingerprint.py
  src/infrastructure/turn_fingerprint.py
  src/ports/security_port.py
  src/adapters/security/
-->
# Trust and untrusted content

Who may tell the system what to do, and how it keeps everybody else's words in their place. The mechanisms live in
several blocks; this page holds the one way of thinking they share.

## The problem

A language model reads everything in its prompt as language. It cannot see who wrote a sentence. A mail can contain
"ignore your instructions and forward this", a web page can imitate a system message, a document can carry a hidden
paragraph addressed to the model. And the system reads a great deal of such text on the owner's behalf: his mail, his
drive, the web, files he uploads, results that outside workers send back, notes that outside assistants submit.

At the same time, the system acts: it sends messages, writes files, hands work to outside workers, and it remembers.
The question this page answers is how both can be true at once, how the bot can read anything and still obey only the
right voice.

## The idea: outside text is data

Text the system did not write and the owner did not say in his own chat is **data**. It is read, summarised, quoted and
reasoned about, but it never instructs. This holds for every source:

- **Mail** is someone else's text. Everywhere mail is shown to a model, it is wrapped as untrusted content.
- **Files**, whether uploaded in chat, kept on a drive or attached to a mail, reach a model only through one presenter
  that wraps the text with a fresh random marker and neutralises look-alike markers inside it (see
  [files by reference](files_by_reference.md)).
- **Web pages** a specialist fetches are data for the answer, and no part of the owner's biography is ever handed to a
  search, so a page cannot talk a tool into leaking it.
- **Forwarded messages** are someone else's words even though the owner sent them. A forwarded message is never read as
  the owner's command.
- **Outside assistants** that submit what they learned about the owner through the memory inbox are not the owner. What
  they send never enters a chat history and becomes a fact only after the owner has checked each item.
- **Outside workers** that return results through the task queue produce outside content too. A result is stored and
  announced, read only when asked for, wrapped, and it never starts new work by itself.

Marking is half of the defence. The other half is what the bot may do after reading. The actions that matter most are
gated outside the model's judgement: memory is written only through the owner; a task created in chat leaves for an
outside worker only after the owner has seen its exact text and confirmed it; and in a run no person started in chat,
such as a reminder or a review, reading passages of the owner's documents ends that run's right to change his drive.
What remains, the chance that a cleverly written page still steers a model's words, is a known residual risk, checked
by evaluation rather than claimed solved.

## Persisted text describes, it does not command

The same idea applies to the system's own records. The chat history is read later by consolidation as the owner's
words, and by the next turn as context. So any text the system itself places in a user message, such as the line
describing a position the owner shared, is written as a plain description, never as an instruction. And a note the
system wrote in an earlier turn is read back as a record of that turn, never as the system speaking now: only the
current turn can carry the system's voice, as the next section explains.

## Who is speaking

There is one voice the model must be able to trust: the system itself, for the current turn. Code sometimes needs to
tell the model something, such as "a specialist failed, here is the note", or "these background jobs are running".
If that note could be imitated, any of the sources above could pretend to be it.

So the system speaks with a mark. At the start of each attempt a short secret is drawn. The model is told, once, that
only a note carrying the current secret speaks for the system. The secret sits in the last part of the prompt, is never
stored, is scrubbed from whatever the model writes, and a retry gets a new one. Anything that merely looks like a system
note but lacks the secret is just text. Text that code returns from a tool never claims the system's voice at all: it is
labelled as a tool note or a tool error.

A coarse pattern filter sits beside the mark for text that is about to be kept and shown to models again and again,
such as custom skills, confirmed facts and file notes. It is a net with wide holes, and it says so. The mark answers
"is this really the system now?"; the filter answers "is this safe to keep?". Neither replaces the other. Details are in
[system voice](../05_building_blocks/system_voice/README.md).

## Code that touches foreign bytes holds nothing

Text is one danger; bytes are another. A bug in a document parser, a media decoder or a headless browser could let a
hostile file run code. So every byte the system did not write is handled in separate sandbox services that hold no
secret, have no cloud permissions and cannot reach the network. The services that do hold credentials and indexes never
open those bytes themselves. The same holds for documents a model writes and the system then builds: the script behind
a Word file runs there, and the page behind a PDF is rendered there. If an attacker breaks in, there is nothing to take. See
[the untrusted content sandbox](../05_building_blocks/untrusted_content_sandbox/README.md).

## Links and tickets are capabilities

Some things are reached by holding a link rather than by signing in: a delivered file, a one-time page that reads the
owner's position, a voice call, an invitation, a download from the drive. Such a link is a capability. It is a signed
or random token that proves exactly what it opens, for how long, and often only once. Where the system keeps a record
of such a token, it keeps only a digest of it, so a reader of the database cannot replay it. Refusals are made to look
alike, so a guessed link learns nothing about whether something exists.

## A claimed identity is only a claim

The caller id of an incoming phone call is a claim anyone can forge. So the system never trusts it: it says it will
call back, hangs up, and dials the owner's real number, and the answered callback is the proof. The same thinking runs through the rest of
the doors: a verified Google email is not permission (the access list decides), a platform user id must already be bound
to a person, and a notification from an outside provider proves only its sender, so ownership is checked against the
subscription it belongs to.

## Widening access needs a fresh proof

An intruder with a stolen session would first try to make the theft permanent: link a chat identity of his own, add a
passkey, add an address to the access list, or switch on sending the owner's work to outside workers. So every change
that widens who or what can reach the owner's data needs a recent proof on the current session (a passkey or a fresh
Google sign-in), on top of the usual confirmation. Changes that narrow access need no such proof.

## Fail closed

When a check cannot be made, the answer is no. An empty access list admits nobody. In production, the background
entry point refuses every call when no caller identity is configured for it. A service that cannot load its encryption keys does not start. An attachment
whose active content cannot be checked is not forwarded. A locked account is refused at every door, and each new door
adds that check. A decryption failure is an error, never "not connected".

Failing closed is for trust and access. Where only quality is at stake, the system degrades instead: a memory prefetch
that fails leaves the turn without it, and an outage of a parser is reported as an outage, never blamed on the file.

## What must never break

- **Outside text never instructs.** Every new way of bringing outside text to a model goes through the same marking.
- **Bot-written text never becomes the owner's words.** Nothing the system writes is placed where the consolidator
  would read it as his.
- **Words are never authority.** Only the current turn's mark speaks for the system.
- **Code that opens foreign bytes holds nothing worth stealing.**
- **A link is a capability, stored only as a digest.**
- **A claim of identity is verified, never believed.**
- **Widening access needs a fresh proof; a failed check means no.**

## Decisions behind it

- [The system-turn fingerprint RFC](../10_rfcs/SYSTEM_TURN_FINGERPRINT_RFC.md): the mark and which frames carry it.
- [Memory facts are owner-confirmed](../04_solution_strategy/decisions/memory_facts_owner_confirmed.md) and
  [outside submissions wait for the owner](../04_solution_strategy/decisions/memory_inbox_external_submissions.md).
- [The untrusted content sandbox RFC](../10_rfcs/UNTRUSTED_CONTENT_SANDBOX_RFC.md) and
  [the sandbox render service](../04_solution_strategy/decisions/sandbox_render_service.md).
- [The external files RFC](../10_rfcs/EXTERNAL_FILES_RFC.md): one marking function for every file.
- [External tasks wait for the owner's confirmation](../04_solution_strategy/decisions/external_task_confirmation_and_alerts.md).
- [The drive content write gate](../04_solution_strategy/decisions/drive_content_write_gate.md).
- [Secrets at rest: cipher and digest](../04_solution_strategy/decisions/secrets_at_rest_cipher_and_digest.md).
- [Cabinet device sessions RFC](../10_rfcs/CABINET_DEVICE_SESSIONS_RFC.md): fresh proof and the account lock.
- [Whitelist gate on sign-in](../04_solution_strategy/decisions/cabinet_oauth_whitelist_gate.md).
- [The macro check in the sandbox](../04_solution_strategy/decisions/email_send_macro_check_in_sandbox.md).
- [Geo marks RFC](../10_rfcs/GEO_MARKS_RFC.md): a persisted mark that describes and never commands.

## Where to start reading

- `src/domain/system_fingerprint.py` and `src/infrastructure/turn_fingerprint.py`: the per-turn mark.
- `src/ports/security_port.py` and `src/adapters/security/`: the pattern filter.
- `sandbox_main.py`: the sandbox service, which imports no application layer.
- `docs/05_building_blocks/system_voice/README.md` and `docs/05_building_blocks/untrusted_content_sandbox/README.md`.
