<!-- human-doc
about:
  src/services/file_conversion_service.py
  src/services/document_service.py
  src/services/file_link_service.py
  src/domain/document_presentation.py
-->
# Files by reference

How files move through a system whose conversations are made of text. The blocks that store, read and deliver files
are [file storage](../05_building_blocks/file_storage/README.md),
[file conversion](../05_building_blocks/file_conversion/README.md) and the
[user drive](../05_building_blocks/user_drive/README.md); this page holds the idea they share.

## The idea: a reference, not the bytes

A conversation is kept as text, and every turn sends a model the recent part of it. If an uploaded contract or a photo
went into that history as bytes, every later turn would carry it again: slower, dearer, and soon too large to fit. So
files never enter the history. What enters is a short label with a **reference**, a name that says which store holds
the file and which file it is. The bytes stay in their store, and the model reads them only when it decides it needs
them.

The same holds for files the system makes, such as a generated document, a report or a research result: the history
records the reference, and the file is kept privately in storage.

Two things follow:

- **A conversation stays small** however many files it has seen, and a file stays readable on later turns, as long as
  its store keeps it.
- **A reference can outlive its file.** Stored uploads and deliveries expire by rule. A reference to a file that is gone
  is answered honestly: the file is no longer there.

## Blind until opened

When a file arrives in chat, the main model sees only its label on that turn, not the file. It decides whether to open
it, just as it decides whether to search memory. This keeps the routing of a turn about what the owner asked, not about
whatever is attached, and it keeps every model adapter simple: on the upload turn, each one sends only the text.

The label carries the unique reference the store assigned, never the original file name. Chat platforms give many files
the same name, and a label with the original name would let the model open an older file with that name and describe
the wrong picture.

A voice message is not a file at all: it is transcribed first, and its words join the turn as text.

## One way to open anything

Files live in several places: chat uploads, delivered documents, the bot's own workspace, skill files, mail
attachments, the owner's drives. They all open through one path. The shape of the reference, never the model, decides
which store is read; the store checks that the file belongs to the person asking; and then the file becomes something a
model can read:

- if the serving model reads that kind of file natively, and the file fits what it accepts, the file goes to it as is,
  for that one step;
- otherwise the file is parsed into text in the sandbox, and a scan or a photographed page is read by a reader model.

The file's bytes decide its kind, never its name. Whatever comes out reaches the model through one presenter that marks
it as outside content (see [trust and untrusted content](trust_and_untrusted_content.md)). Every expected failure becomes
a short note that says what to tell the person, never an error message and never in the system's voice.

Why one path: reading files is where foreign bytes, provider differences and money meet. Doing it once, with one set of
safety rules, means a new store or a new provider changes nothing about how files are read, and a new way of opening
files cannot skip the marking by accident. It also keeps reading independent of the provider: switching a person to
another model vendor changes nothing about which files they can use.

When the orchestrator hands work to a specialist and names a file, the file is read for the specialist and only its text
is passed on. The main model does not see that text on the way.

## A link is the capability

People do not get references; they get links. A link to a delivered file is a signed token on the system's own domain.
It proves what it opens and for how long. A click checks it, and for sensitive files checks that the signed-in person is
the owner, and only then hands out a storage address that lives for moments. Nothing in the bucket is public.

Agents never follow these links. They read a stored file on the server, by its reference, because the public web cannot
reach a private file and has no session.

## What must never break

- **No bytes in the history.** Only labels with references.
- **The main model is blind to an upload until it chooses to open it.**
- **The label carries the unique reference, never the original name.**
- **Every file opens through the one path and reaches a model only through the presenter.**
- **The bytes decide the kind.**
- **The bucket is private; the link is the capability.**
- **Ownership is checked before any read.**

## Decisions behind it

- [The external files RFC](../10_rfcs/EXTERNAL_FILES_RFC.md): references for every store and one open path.
- [The file storage RFC](../10_rfcs/FILE_STORAGE_RFC.md).
- [Private file storage behind a token redirect](../04_solution_strategy/decisions/private_file_storage_token_redirect.md).
- [Voice message transcription](../04_solution_strategy/decisions/voice_message_transcription.md).
- [The untrusted content sandbox RFC](../10_rfcs/UNTRUSTED_CONTENT_SANDBOX_RFC.md).

## Where to start reading

- `src/services/file_conversion_service.py`: the one open path, from a reference to something a model can read.
- `src/services/document_service.py`: bytes in, text or a note out.
- `src/domain/document_presentation.py`: the presenter that marks file text as outside content.
- `src/services/file_link_service.py`: signed links and the gate.
- `docs/05_building_blocks/file_storage/README.md` and `docs/05_building_blocks/file_conversion/README.md`.
