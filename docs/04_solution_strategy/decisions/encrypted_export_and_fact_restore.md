# The data export can be encrypted, and the owner can restore memory facts from it

Human docs: docs/05_building_blocks/user_cabinet/README.md

**Date:** 2026-11-30 · **Status:** Built · **Extends:** `disconnect_purge_24h.md` (the export and the index restore)
and `memory_facts_owner_confirmed.md` (a third owner-confirmed way to write facts).

## Decision

**Encrypted export.** `POST /api/user/export/encrypted` streams the same archive as `GET /api/user/export`, wrapped in
the age v1 passphrase format (`utils/age_stream.py`: scrypt at work factor 18, ChaCha20-Poly1305 in 64 KiB chunks). The
passphrase has a minimum length (`PASSPHRASE_MIN_LENGTH`), travels in the request body and is never stored or logged. The
file opens with the standard `age` tool. The plain export is unchanged and stays the second choice in the dialog.

**Decryption on the server, in stateless slices.** The browser reads the archive in pieces, so the server never holds a
whole file. `POST /api/user/import/decrypt/open` turns the file's header and the passphrase into the payload key and the
offset of the first chunk (one scrypt run); `POST /api/user/import/decrypt/chunks` opens whole sealed chunks from the key
and a counter. The browser (`cabinet-age.js`, `AgeBlobView`) asks for the last chunk first, flagged final, so a truncated
file is refused before anything is read, and then fetches only the chunks of the files being restored. A semaphore in the
route limits concurrent scrypt runs.

**Facts restore.** The restore is a part of the existing batch import (`ImportPart.FACTS`):
- Create-only by id: a fact is written only when its id is absent; the live store always wins. An id stored under another
  account is skipped, and so is a user-private fact of another member.
- Vectors in the archive are never used. The browser strips them, and the server computes them again in the same request
  with the texts a new fact gets. If the embedding call fails the whole batch is refused with nothing written (503); the
  same batch can be sent again.
- Facts may come from an archive of another account (the account and the creating user are rewritten to the caller's; ids are kept). Mail and transcripts
  keep the same-user, same-account rule.
- The restore asks what to restore. Mail index and transcripts are pre-selected for an archive of the same user and
  account, memory never; a caller that passes no selection sends no facts.
- The confirmed people list and the profile answers come back with the facts, in the same choice (the dialog's memory
  row), as their own parts (`confirmed_people`, `profile_answers`, one line each) sent before the facts batches: whole,
  create-only, under the caller's account, and only when that account has none (for the answers: none stored, or a
  stored document with no answer). An existing one is never changed and counts `present`; a record that does not read
  as the archive account's document counts `invalid` and does not stop the facts. Into another account each answer's
  question id is derived again for the caller's account; fact lineages and names are kept. Nothing is refreshed after
  either document: every reader reads the store fresh. The memory parts live in `MemoryRestoreService`.
- People cards and the biographical cache are derived and rebuilt. Mail restore still trusts the vectors of archived
  mail cards.

## Why

A data export holds the most private text the system stores; an archive in plain form is a liability once it leaves
the page. A restore into a new or emptied installation is the use that makes the
backup worth having. Facts are the one write path where the text is the owner's own, already confirmed once, and chosen
again explicitly at restore time. The memory parts are restored by the account owner only (a member's batch is 403 `owner_only`).

## Rejected

- **Argon2id with a custom container.** No standard tool opens it, and the format becomes ours to maintain.
- **Encryption or decryption in the browser.** WebCrypto has no ChaCha20-Poly1305 or scrypt, so a hand-written cipher
  would ship to every client; the owner asked for the server.
- **An AES-encrypted ZIP.** Weak key derivation, and the file names stay visible.
- **A separate facts-only backup file without vectors.** One archive and one mechanism were preferred.
- **The passphrase sent with every slice.** One scrypt run per request.
- **Reassembling the whole plaintext in the browser.** Memory.
- **Trusting archived fact vectors when the dimension matches.** A dimension does not identify an embedding space, and
  facts carry no space stamp.
- **Overwrite or merge on restore.** The live store always wins; a restore never changes what memory holds now.
- **Restoring facts by default.** It cannot be undone and can duplicate.
- **A separate choice for the people list and the profile answers.** Facts depend on them (a fact naming a listed person,
  a profile question already answered); restoring facts without them asks the questions again and re-profiles by model.
- **Merging an archived list or answers into stored ones.** Both are whole documents the owner wrote; a merge would
  write a list or answers the owner never confirmed.

## Accepted effects

- Duplicates when memory already holds the same information under other ids. The dialog says so before the owner chooses.
- A lost passphrase makes the file unrecoverable; there is no reset.
- Each open costs one scrypt run of about a quarter of a gigabyte of memory, hence the limit on concurrent runs.
- A restored file travels about three times: sealed up, plain back, then in batches.
- Restored facts are embedded now, which counts as use on the account.
- An account that already has a people list or answers keeps them as they are: the archived ones are not added to them.

## Triggers

- An installation with another embedding space: the mail vectors must then be computed again too.
- Restores time out.
- Duplicates are reported after a restore.
