<!-- human-doc
about:
  src/adapters/gcs_file_storage_adapter.py
  src/adapters/gcs_media_adapter.py
  src/adapters/firestore_short_link_repository.py
  src/ports/file_storage_port.py
  src/ports/media_storage_port.py
  src/ports/short_link_repository_port.py
  src/agents/file_management_agent.py
  src/services/file_access_token_service.py
  src/services/file_link_service.py
  src/services/document_delivery_service.py
  src/services/short_link_service.py
  src/web/file_access_app.py
  src/web/short_link_app.py
  src/domain/file_access.py
  src/domain/short_link.py
  src/composition/file_delivery_setup.py
-->
# File Storage

## What it is for

Two kinds of files pass through the system: the ones the user attaches in a chat, and the ones the system makes for the
user (a PDF, a web page, a Word document, an email review, a research report, a video). This block keeps all of them in
one private bucket and hands them out in two ways. The user gets a link on our own domain. The agents re-read the file
on the server, by its key.

The central idea is that files are kept **by reference, not by bytes**. The bytes of an attachment never enter the
conversation history, and the main model does not see them on the turn the file arrives. What enters the history is a
short label with a reference. The model reads the content later, only if it decides it needs it. A conversation that
has seen many files therefore stays small, and a file stays readable on later turns.

What it is not. Turning a file into text a model can read is [file conversion](../file_conversion/README.md). The
user's long-term cloud drive is [the user drive](../user_drive/README.md). Writing documents is
[document generation](../document_generation/README.md). The agent's own working files are the
[agent workspace](../agent_skills_workspace/README.md). This block only stores, addresses and serves bytes.

## How it fits

- The **conversation entry point** is where an attachment arrives. It stores the file through this block and writes the
  label into the message.
- **File conversion** reads stored files when a model asks to open one. Storage knows nothing about file formats.
- **Document generation, deep research, video generation, the daily email review and the external task queue** all
  deliver what they make here, each under its own area of the bucket.
- The **Cabinet** matters for one case: links to sensitive files can require the person to be signed in.
- The **data export** (see the [Cabinet](../user_cabinet/README.md)) lists a user's uploaded files by name, type, size and
  time; it never copies the bytes.
- The **drive** is the other store. A reference's shape tells the system which store holds the file, so the two never
  get confused.

The boundary sits here because storage has a different failure profile from reading. Storage is cheap, boring and must
be private. Reading is expensive, provider-dependent and a security risk. Keeping them apart means a reader bug can
never expose the bucket, and a storage change never touches parsing.

## How it works

**An attachment arrives.** A voice message is never a file: it is transcribed first, its text joins the turn, and the
audio is dropped. Any other attachment is downloaded from the chat platform and stored under a name made safe and
unique. The user's message then holds only a label that carries the file's reference, its size and kind. If the
download fails, or storage is down, the message gets an honest note instead of the label, an error is logged for the
alert, and the turn goes on. The bot never guesses at a file that did not arrive.

**The model opens a file.** When the model wants the content, it asks to open the reference. The shape of the
reference, never the model, decides which store to read: chat upload, delivered document, agent workspace, skill file,
email attachment or drive file. Before reading a delivered file the system checks that it belongs to the person asking.
An image or a PDF can go to the model as a native file for that one tool turn; anything else becomes text.

**A specialist needs a file.** The coordinator reads the file for it and passes the text along. The main model never
holds the content, and the specialist gets text only. A specialist that reads files itself, such as the drive
specialist, opts out of this.

**The model sends or deletes a file.** Sending a file to the user's chat accepts any reference, including email and
drive ones. Deleting is allowed only for chat uploads, and the refusal for the other stores points to the right tool.

**The system delivers a file.** The bytes are stored privately. The history gets the file's key, worded so the agent
knows to open it by key later. The user gets a link made of a signed token. A click checks the token and, for gated
files, that the signed-in person is the owner. It then hands out a short-lived storage address, or a landing page for
a video. A short alias exists for places where a long link is awkward.

**Time passes.** Retention is a rule on the bucket, and different areas expire at different speeds, with the most
sensitive ones shortest. History keeps references, so a reference can outlive its file. The reader then answers that
the file is gone, and a click on an old link says the same.

## Principles and what must never break

- **The label carries the unique reference, never the original file name.** The model addresses a file by the name in
  the label. Chat platforms name every pasted image the same, and the store makes names unique. A label with the
  original name would open some older file that happens to hold that name, and the bot would describe the wrong
  picture.
- **The main model is blind to an attachment until it chooses to open it.** Every model adapter sends only the text of
  the label on the upload turn. Adding the file next to the label would defeat the design, bloat every later turn and
  change how requests are routed.
- **The bucket is private and the link is the capability.** Nothing in the bucket is public. A link is a signed token
  that proves what it opens and for how long. A click turns it into a storage address that lives only briefly, so link
  lifetime is never limited by what the storage provider allows.
- **Ownership is proven by where the file lives.** A delivered file's key carries the owner. A request for a key that
  belongs to someone else is refused before any read.
- **Gating is decided in one place.** Only the link service decides whether a file needs a signed-in owner. Storage
  adapters return keys and know nothing of tokens. The delivery service repeats the lifetime per storage area for its
  short alias, so the two must be kept in step.
- **Agents read stored files on the server, never through the public web.** The public fetch tool cannot reach a
  private object and has no session. This is why the history holds the key and not the link.
- **Names are made safe and never overwrite.** Names are normalised, awkward characters are replaced, and a taken name
  gets a numbered sibling. The write is conditional, so two uploads at once cannot replace each other. Skipping the
  normalisation breaks names in non-Latin scripts.
- **Voice is handled before files.** If a voice message took the file path, history would hold only a "no text, one
  attachment" stub and consolidation would have nothing to read.
- **Without the bucket the block is off, and loudly.** Every attachment then gets the storage-unavailable note and an
  error line, so a mis-wired deployment cannot look healthy.

## Decisions behind it

- The idea it shares with file conversion and the drive: [files by reference](../../08_concepts/files_by_reference.md).
- [The file storage design](../../10_rfcs/FILE_STORAGE_RFC.md): the original proposal.
- [Private bucket, capability route, server-side re-read](../../04_solution_strategy/decisions/private_file_storage_token_redirect.md).
- [Why voice messages skip the file path](../../04_solution_strategy/decisions/voice_message_transcription.md).
- [External files: references, the open path, caps, untrusted marking](../../10_rfcs/EXTERNAL_FILES_RFC.md).
- [The agent workspace](../../10_rfcs/AGENT_WORKSPACE_RFC.md) and [the user drive](../../10_rfcs/USER_DRIVE_RFC.md): the
  other places a reference can point to.

## Where to start reading

- `src/handlers/conversation_handler.py` (the upload turn, voice and failure notes)
- `src/services/file_conversion_service.py` (storing the upload and picking the store by reference)
- `src/agents/file_management_agent.py` (open, delete and send)
- `src/services/document_delivery_service.py` and `src/services/file_link_service.py` (store, key, link and gating)
- `src/web/file_access_app.py` (what a click on a link does)
- `src/adapters/gcs_file_storage_adapter.py` (names, uniqueness, conditional write)
