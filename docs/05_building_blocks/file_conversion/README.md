<!-- human-doc
about:
  src/services/file_conversion_service.py
  src/services/document_service.py
  src/composition/document_service_setup.py
  src/domain/document_open.py
  src/domain/document_open_texts.py
  src/domain/email_open_texts.py
  src/domain/document_read.py
  src/domain/document_presentation.py
  src/domain/document_limits.py
  src/domain/document_extraction.py
  src/domain/document_kind.py
  src/domain/native_format.py
  src/domain/active_kind.py
  src/domain/file_ref.py
  src/domain/untrusted_text.py
  src/domain/container_facts.py
  src/domain/audio_transcript.py
  src/utils/file_conversion.py
  src/utils/document_hardening.py
  src/ports/document_read_port.py
  src/ports/container_facts_port.py
  src/ports/pdf_splitter_port.py
  src/ports/audio_transcription_port.py
  src/ports/transcript_cache_port.py
  src/adapters/openai_transcription_adapter.py
  src/adapters/firestore_transcript_cache.py
-->
# File Conversion: How a File Becomes Something a Model Can Read

The technical map of this block is [engineering reference](ENGINEERING.md) next to this page.

## What it is for

A model cannot read a PDF, a spreadsheet or a photographed contract by itself, and the providers differ in what they
accept. This block is the one road every file takes before a model sees it. A file reference goes in. Out comes text, a
short note saying why there is no text, or the file itself when the model can read that kind natively.

Because of this road, reading files does not depend on the model provider. The model adapters never parse anything.
Switching a user from one provider to another changes nothing about which files can be read.

The same road serves every way of opening a file in a conversation: a chat upload, a delivered document, a file from the
agent workspace, an email attachment, and the file-reading half of opening something from the drive. It also serves the
specialists, which are handed the text of a file when a delegation names one.

A second, smaller job: for the two actions no model reads, saving a file to the drive and sending it to the chat, the
block resolves a reference to plain bytes. It also decides which email attachments may not be forwarded at all.

What it is not. It does not store uploads: that is [file storage](../file_storage/README.md). It runs no parser itself:
parsing happens in the [sandbox](../untrusted_content_sandbox/README.md). It does not decide how much of a drive file
is shown or how folders and recordings are opened: the drive side does.

## How it fits

- **File storage** holds the bytes. This block asks it for them by reference.
- The **sandbox** runs the parsers. This block sends bytes there and gets text back, so the main service never opens an
  untrusted document in its own process.
- The **drive** has its own rules for how much of a file to show. It uses this block for the reading itself.
- The **email index** uses the same reading service, with its own limits on when a paid model may help.
- The **model providers** appear twice: a reader model for scans and sparse documents, and a speech-to-text model for
  chat audio. Both are billed to the user's account.
- **Delegation** calls the prefetch path, so a specialist gets file text without the main model ever holding it.

The boundary is drawn so that everything that touches foreign bytes happens in one place, with one set of safety rules,
and everything that decides what to do with the answer stays with the caller.

## How it works

**Opening a file for a model.** The reference's shape picks the store. The file is fetched, with ownership and access
checks and size checks on metadata where the store offers them. Its kind is decided from its bytes. Then one of three
things happens. If the model can read this kind natively and the file fits what the model accepts, it is attached as
it is. Otherwise the bytes go to the parser in the sandbox. If the parser finds nothing or little, as with a scan or a
photographed page, the file is passed to a reader model that looks at the pages. The outcome is raw text with facts
about how it was read.

**Presenting the text.** The reading service returns raw text. The caller's presenter wraps it so that the model treats
it as data, cuts it at a sensible place and adds a line saying what was shown. This presenter step is the only way file
text reaches a model.

**Failures.** Every problem becomes a short, plain note that tells the model what to say to the user. Nothing raises
into the conversation. Notes never speak in the system's own voice.

**Prefetch.** A specialist gets the text only, or a one-line note when the file could not be read. It never triggers
speech transcription, so a specialist cannot spend money on audio unasked.

**Audio.** Only an audio file uploaded in chat and opened interactively is transcribed. The cost is booked to the
account. A transcript is cached by the file's content, so opening the same file again costs nothing.

**Email attachments.** A file that came by email may carry active content such as macros. Before such a file is saved
or sent on, a check reads its container in the sandbox. If the check cannot be done, the file is refused.

**Deadlines.** Every open has one absolute deadline. Each wait and each child process is shortened to the time that is
left, and a read that runs out of time ends as a timeout note.

## Principles and what must never break

- **The bytes decide the kind, never the name.** A file called a PDF that is not one is not read as a PDF. A name that
  suggests active content blocks a send, and never unblocks one.
- **Text from outside is data and is marked as such.** File text reaches a model only through the presenter, wrapped
  with a fresh random marker, with look-alike markers inside the text neutralised. A new way of opening files that skips
  the presenter would hand the model unmarked text from a stranger.
- **Every failure is a note, never an exception, and never in the system's voice.** The rejected alternatives were an
  empty reply, a bot-level error message and silent loss. Notes say what to tell the user; the technical detail stays
  in logs.
- **A parser outage is never the file's fault.** When the parser or the reader model is down, the answer says so
  and callers must not record "unreadable file". The email index, for instance, keeps the mail waiting.
- **Log level is part of alerting.** Systemic failures are logged as errors, so someone is paged. A clock-driven timeout
  is only a warning. A systemic failure logged as a warning would never page anyone.
- **Active content from email fails closed.** Not checked means refused.
- **One table of limits, stdlib only.** All size limits live in one small module that the parser child also imports,
  so it must not grow dependencies.
- **One narrow door for the document-conversion library.** It is allowed only inside the sandboxed parser, with an
  explicit list of the converters it may use. The ones that unpack everything in memory, call out to third parties or
  fetch addresses stay off.
- **File content never leaves in telemetry.** File parts of model calls are replaced by a marker in exported traces.
- **A native file is a temporary file with an owner.** Whoever attaches it must delete it.

## Decisions behind it

- The idea it shares with file storage and the drive: [files by reference](../../08_concepts/files_by_reference.md).
- [External files: references, the open path, the document service, limits, marking](../../10_rfcs/EXTERNAL_FILES_RFC.md).
- [The untrusted-content sandbox](../../10_rfcs/UNTRUSTED_CONTENT_SANDBOX_RFC.md), where the parser lives.
- [Active content in an email attachment is checked in the sandbox](../../04_solution_strategy/decisions/email_send_macro_check_in_sandbox.md).
- [Voice message transcription](../../04_solution_strategy/decisions/voice_message_transcription.md): why a voice
  message is not an audio file.
- [Drive prefetch wrapper](../../04_solution_strategy/decisions/drive_prefetch_wrapper_slice3.md): why file text handed
  to a specialist is marked untrusted too.

## Where to start reading

- `src/services/file_conversion_service.py` (opening, prefetch, saving and sending, the email check)
- `src/services/document_service.py` (kind, native or parsed, parser, reader)
- `src/domain/document_read.py` (the request and outcome contract)
- `src/domain/document_presentation.py` (marking, cutting, notes)
- `src/domain/document_limits.py` (the one table of limits)
- `src/domain/active_kind.py` (which email attachments are blocked)
