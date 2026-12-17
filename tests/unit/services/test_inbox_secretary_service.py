"""InboxSecretaryService (decisions/inbox_secretary.md): one session over a box's pending letters, over the real owner
inbox store (the handed letters it compares with), the real `WorkspaceService` on the in-memory store (the batch, the
prune), a scripted opener (the open path's answers per ref) and a scripted letter reader. Assertions are on what is
handed, what the batch file holds and how it is stored, and what the reader was given.

Invented cast: Alex Doe (`usr-1`, `acc-1`) and Alex's money box; the hardware shop Ferretería El Tornillo Feliz, invoice
FA-0137; the statement of the account ending 4821."""
import logging
import os
import tempfile
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Sequence, Tuple, Union

import pytest

from src.domain.document_open import OpenedFile
from src.domain.document_read import ReadOutcome, ReadStatus
from src.domain.inbox_secretary import (
    ATTACHMENT_TEXT_MAX, SECRETARY_ORIGIN, LetterPart, LetterReading, SecretaryBox, batch_path,
)
from src.domain.money_inbox_skill_texts import default_money_inbox_skill
from src.domain.native_format import NativeFormat
from src.domain.owner_inbox import (
    InboxRunContext, OwnerInboxItem, OwnerInboxState, handed, prepared, received_item,
)
from src.domain.workspace import BackgroundWrite
from src.ports.letter_reader_port import LetterReaderPort
from src.services.inbox_secretary_service import InboxSecretaryService
from src.services.workspace_service import WorkspaceService
from tests.support.clock_instants import BERLIN
from tests.support.owner_inbox_store import owner_inbox_store
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

UTC = timezone.utc
USER, ACCOUNT, BOX = "usr-1", "acc-1", "money_transaction"
START = datetime(2026, 10, 20, 5, 0, tzinfo=UTC)            # 07:00 in Berlin: the session, and its batch's name
NAME = "2026-10-20-0700"
PATH = batch_path(BOX, NAME)
CALL = timedelta(minutes=10)
KEEP = timedelta(days=60)
SECRETARY = SecretaryBox(profile="inbox_secretary_money_transaction", skill=default_money_inbox_skill)
STATEMENT, RECEIPT = "b81c55e09a7d3f12" * 4, "3f9a0c2d81b7e645" * 4
PDF = [NativeFormat("application/pdf", 1024, 10)]

Answer = Union[OpenedFile, BaseException]


class Opener:
    """The open path's answers per ref (a native file is staged as a real temporary file); records the calls."""

    def __init__(self) -> None:
        self.answers: Dict[str, Answer] = {}
        self.calls: List[Tuple[str, tuple]] = []
        self.staged: List[str] = []

    def native(self, ref: str) -> None:
        fd, path = tempfile.mkstemp(suffix=".pdf")
        os.close(fd)
        self.staged.append(path)
        self.answers[ref] = OpenedFile(ReadOutcome(status=ReadStatus.NATIVE), native_path=path,
                                       native_mime="application/pdf")

    async def open(self, ref: str, user_id: str, account_id: str, *, consumer=(), deadline_at: float,
                   caller: str = "open") -> OpenedFile:
        self.calls.append((ref, tuple(consumer)))
        answer = self.answers[ref]
        if isinstance(answer, BaseException):
            raise answer
        return answer


class Reader(LetterReaderPort):
    def __init__(self, *answers: LetterReading) -> None:
        self.answers = list(answers)
        self.calls: List[dict] = []
        self.formats_fail = False

    async def native_formats(self, user_id: str):
        if self.formats_fail:
            raise RuntimeError("no provider")
        return tuple(PDF)

    async def read(self, user_id: str, account_id: str, *, profile: str, parts: Sequence[LetterPart], notes: str,
                   deadline_at: float) -> LetterReading:
        self.calls.append({"profile": profile, "parts": list(parts), "notes": notes,
                           "staged": [p.path for p in parts if p.path and os.path.exists(p.path)]})
        return self.answers.pop(0)


class World:
    def __init__(self, *answers: LetterReading) -> None:
        self.inbox = owner_inbox_store()
        self.store = InMemoryWorkspaceStore()
        self.workspace = WorkspaceService(self.store)
        self.opener = Opener()
        self.reader = Reader(*answers)
        self.now = START
        self.service = InboxSecretaryService(store=self.inbox.repo, files=self.opener,  # type: ignore[arg-type]
                                             workspace=self.workspace, reader=self.reader, call_timeout=CALL,
                                             clock=lambda: self.now)

    async def letter(self, source: str, *, text: str = "", files: Sequence[Tuple[str, str]] = (),
                     received: datetime = START - timedelta(hours=20), state: str = "pending",
                     batch: str = "") -> OwnerInboxItem:
        """A letter of the box (stored); `files` are (name, sha256) pairs, their refs answered as text by default."""
        item = received_item(user_id=USER, account_id=ACCOUNT, type_id=BOX, source_id=source, body_hash=source,
                             occurred_at=received, now=received, payload={})
        refs = [{"path": f"owner-inbox/{USER}/{BOX}/{item.item_id}/{n}-{sha[:16]}.pdf", "kind": "pdf", "name": name,
                 "sha256": sha, "size": 9} for n, (name, sha) in enumerate(files, start=1)]
        for ref in refs:
            body = f"[File: {ref['name']}]\nstatement rows\n[/File: {ref['name']}]"
            self.opener.answers.setdefault(ref["path"], OpenedFile(ReadOutcome(status=ReadStatus.TEXT), body=body))
        payload = {"text": text, "attachments": refs, "client_id": "c1", "client_name": "test-client"}
        await self.inbox.repo.create_if_absent(item)
        step = prepared(item, payload, received)
        await self.inbox.repo.apply(step)
        item = step.item
        if state == "done":
            step = handed(item, batch, received + timedelta(hours=1), KEEP)
            await self.inbox.repo.apply(step)
            item = step.item
        return item

    async def session(self, items: Sequence[OwnerInboxItem], *, at: datetime = START):
        context = InboxRunContext(user_id=USER, account_id=ACCOUNT, zone=BERLIN, now=at)
        return await self.service.session(items, context, SECRETARY, title="Money transactions", keep=KEEP)

    def batch(self, path: str = PATH) -> Optional[str]:
        return self.store.live_text(USER, path)


async def test_a_read_letter_and_a_refused_one_are_written_in_one_read_only_batch_and_both_handed():
    world = World(LetterReading.ok("**1 · Receipt.** Ferretería El Tornillo Feliz, invoice FA-0137."),
                  LetterReading.refused("declined by the model"))
    first = await world.letter("a", text="the receipt for the new lock", files=[("IMG_0412.pdf", RECEIPT)])
    second = await world.letter("b", files=[("statement-2026-09.pdf", STATEMENT)],
                                received=START - timedelta(hours=10))
    outcome = await world.session([second, first])
    assert outcome.started and dict(outcome.refs) == {first.item_id: NAME, second.item_id: NAME}
    text = world.batch()
    assert text is not None and text.startswith(f"# Money transactions · batch {NAME}\n")
    assert text.index(f"Letter {first.label}") < text.index(f"Letter {second.label}")     # in order of receipt
    assert "invoice FA-0137" in text and "Letter not read: declined by the model." in text
    [entry] = world.store.versions_of(USER, PATH)
    assert entry.read_only and entry.origin == SECRETARY_ORIGIN
    call = world.reader.calls[0]
    assert call["profile"] == SECRETARY.profile and f"## Letter {first.label}" in call["notes"]
    text_part, label, file_part = call["parts"]
    assert "the receipt for the new lock" in text_part.text and "<external_content" in text_part.text
    assert label.text == "Attachment 1: IMG_0412.pdf"
    assert "statement rows" not in text_part.text and "<external_content" in file_part.text


async def test_identity_notes_name_a_handed_letter_and_an_earlier_letter_of_the_session():
    world = World(LetterReading.ok("statement rows"), LetterReading.ok("statement rows again"))
    old = await world.letter("old", files=[("statement-2026-09.pdf", STATEMENT)], received=START - timedelta(days=9),
                             state="done", batch="2026-10-11-0700")
    first = await world.letter("a", text="statement for the tax return", files=[("s.pdf", RECEIPT)])
    again = await world.letter("b", text="statement for the tax return", files=[("statement.pdf", STATEMENT)],
                               received=START - timedelta(hours=2))
    await world.session([first, again])
    notes = world.reader.calls[1]["notes"]
    assert f"Identical to attachment 1 of letter {old.label}" in notes and "(batch 2026-10-11-0700)" in notes
    assert f"The letter's text is identical to the text of letter {first.label}" in notes and f"(batch {NAME})" in notes


async def test_an_unavailable_letter_stays_pending_and_logs_an_error_and_two_in_a_row_end_the_session(caplog):
    world = World(LetterReading.ok("rows"), LetterReading.unavailable("429"), LetterReading.unavailable("429"))
    letters = [await world.letter(s, text=f"letter {s}", received=START - timedelta(hours=10 - n))
               for n, s in enumerate("abcd")]
    with caplog.at_level(logging.ERROR):
        outcome = await world.session(letters)
    assert dict(outcome.refs) == {letters[0].item_id: NAME} and len(world.reader.calls) == 3      # d never read
    lines = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert any(f"[InboxSecretary] type={BOX} letter={letters[1].label} received=" in line and "unread: 429" in line
               for line in lines)
    assert f"Letter {letters[1].label}" not in (world.batch() or "")


async def test_an_unavailable_letter_between_two_read_ones_does_not_end_the_session():
    world = World(LetterReading.unavailable("503"), LetterReading.ok("rows"), LetterReading.unavailable("503"),
                  LetterReading.ok("more rows"))
    letters = [await world.letter(s, text=f"letter {s}", received=START - timedelta(hours=10 - n))
               for n, s in enumerate("abcd")]
    outcome = await world.session(letters)
    assert set(outcome.refs) == {letters[1].item_id, letters[3].item_id}


async def test_a_new_letter_starts_only_while_the_run_lock_covers_its_call():
    world = World(LetterReading.ok("rows"), LetterReading.ok("rows"))
    letters = [await world.letter(s, text=f"letter {s}", received=START - timedelta(hours=5 - n))
               for n, s in enumerate("ab")]
    reader_read = world.reader.read

    async def slow(*args, **kwargs):
        world.now += timedelta(minutes=19)              # 19 + 10 + 1 is not under the 30-minute run lock
        return await reader_read(*args, **kwargs)

    world.reader.read = slow                            # type: ignore[method-assign]
    outcome = await world.session(letters)
    assert list(outcome.refs) == [letters[0].item_id] and len(world.reader.calls) == 1


async def test_a_name_taken_by_another_file_moves_the_batch_a_minute_and_all_taken_raises():
    world = World(LetterReading.ok("rows"))
    letter = await world.letter("a", text="invoice FA-0137")
    assert await world.workspace.write_background(USER, PATH, "the bot's own", origin="chat") is BackgroundWrite.WRITTEN
    outcome = await world.session([letter])
    assert dict(outcome.refs) == {letter.item_id: "2026-10-20-0701"}
    assert world.batch() == "the bot's own" and "invoice FA-0137" not in (world.batch() or "")
    assert "batch 2026-10-20-0701" in (world.batch(batch_path(BOX, "2026-10-20-0701")) or "")
    assert world.reader.calls[0]["notes"].startswith("## Letter")     # chosen before reading: see the next test

    full = World(LetterReading.ok("rows"))
    letter = await full.letter("a", text="invoice FA-0137")
    for minute in range(5):
        full.store.seed(USER, batch_path(BOX, f"2026-10-20-070{minute}"), "x", origin="chat")
    with pytest.raises(RuntimeError):
        await full.session([letter])


async def test_the_name_is_chosen_before_reading_so_a_note_on_this_session_names_the_batch_written():
    world = World(LetterReading.ok("statement rows"), LetterReading.ok("statement rows again"))
    world.store.seed(USER, PATH, "the bot's own", origin="chat")
    first = await world.letter("a", files=[("statement.pdf", STATEMENT)])
    again = await world.letter("b", files=[("statement.pdf", STATEMENT)], received=START - timedelta(hours=2))
    outcome = await world.session([first, again])
    assert set(outcome.refs.values()) == {"2026-10-20-0701"}
    assert "(batch 2026-10-20-0701)" in world.reader.calls[1]["notes"]
    assert "(batch 2026-10-20-0701)" in (world.batch(batch_path(BOX, "2026-10-20-0701")) or "")


async def test_a_file_that_takes_the_chosen_name_during_the_session_fails_the_run_and_hands_nothing():
    world = World(LetterReading.ok("rows"))
    letter = await world.letter("a", text="invoice FA-0137")
    reader_read = world.reader.read

    async def meanwhile(*args, **kwargs):
        world.store.seed(USER, PATH, "the bot's own", origin="chat")
        return await reader_read(*args, **kwargs)

    world.reader.read = meanwhile                       # type: ignore[method-assign]
    with pytest.raises(RuntimeError):
        await world.session([letter])
    assert world.batch() == "the bot's own" and world.batch(batch_path(BOX, "2026-10-20-0701")) is None


async def test_a_gone_original_is_noted_and_the_rest_still_read_and_nothing_readable_is_recorded_without_a_call():
    world = World(LetterReading.ok("rows"))
    letter = await world.letter("a", text="statement attached", files=[("statement.pdf", STATEMENT)])
    world.opener.answers[letter.payload["attachments"][0]["path"]] = FileNotFoundError("gone")
    empty = await world.letter("b", files=[("statement.pdf", RECEIPT)], received=START - timedelta(hours=1))
    world.opener.answers[empty.payload["attachments"][0]["path"]] = OpenedFile(
        ReadOutcome(status=ReadStatus.NO_TEXT), note="[Tool note: 'statement.pdf' holds no text.]")
    outcome = await world.session([letter, empty])
    assert set(outcome.refs) == {letter.item_id, empty.item_id} and len(world.reader.calls) == 1
    assert "Not read: the file is no longer stored." in world.reader.calls[0]["notes"]
    text = world.batch() or ""
    assert "Not read: no text could be found in the file." in text and "Tool note" not in text
    assert "Letter not read: nothing in it could be read." in text


@pytest.mark.parametrize("status, note, reason", [
    (ReadStatus.TOO_LARGE, "[Tool note: Ask the user to send a smaller file.]", "the file is above the size limit"),
    (ReadStatus.TIMEOUT, "[Tool note: could not be read in time; try again.]", "it could not be read in time"),
    (ReadStatus.ERROR, "[Tool note: Ask the user to convert the file.]", "the file could not be converted to text"),
])
async def test_a_file_not_read_gets_the_secretarys_own_reason_never_the_chat_note(status, note, reason):
    world = World(LetterReading.ok("rows"))
    letter = await world.letter("a", text="statement attached", files=[("statement.pdf", STATEMENT)])
    world.opener.answers[letter.payload["attachments"][0]["path"]] = OpenedFile(ReadOutcome(status=status), note=note)
    await world.session([letter])
    text = world.batch() or ""
    assert f"Not read: {reason}." in text and note not in text and note not in world.reader.calls[0]["notes"]


async def test_a_long_text_is_cut_by_the_secretary_and_the_header_says_so():
    world = World(LetterReading.ok("rows"))
    letter = await world.letter("a", files=[("statement.csv", STATEMENT)])
    ref = letter.payload["attachments"][0]["path"]
    rows = "\n\n".join(f"15/09/2026;FERRETERIA EL TORNILLO FELIZ;-249,00;EUR;row {n}" for n in range(3000))
    world.opener.answers[ref] = OpenedFile(ReadOutcome(status=ReadStatus.TEXT),
                                           body=f"[File: statement.csv]\n{rows}\n[/File: statement.csv]")
    await world.session([letter])
    line = f"Text cut at {ATTACHMENT_TEXT_MAX:,} characters; the rest is not in this record — open the original."
    assert line in world.reader.calls[0]["notes"] and line in (world.batch() or "")
    _, part = world.reader.calls[0]["parts"]
    assert "Tool note" not in part.text and "row 2999" not in part.text and "row 0" in part.text


async def test_an_open_that_read_nothing_is_an_outage_and_the_letter_stays_pending():
    world = World()
    letter = await world.letter("a", files=[("statement.pdf", STATEMENT)])
    world.opener.answers[letter.payload["attachments"][0]["path"]] = OpenedFile(
        None, note="[Tool note: The file converter is temporarily unavailable.]")
    outcome = await world.session([letter])
    assert dict(outcome.refs) == {} and world.reader.calls == [] and world.batch() is None


async def test_an_outage_of_the_open_path_keeps_the_letter_pending():
    world = World()
    letter = await world.letter("a", files=[("statement.pdf", STATEMENT)])
    world.opener.answers[letter.payload["attachments"][0]["path"]] = OpenedFile(
        ReadOutcome(status=ReadStatus.PARSER_UNAVAILABLE), note="[Tool note: the parser is unavailable.]")
    outcome = await world.session([letter])
    assert outcome.started and dict(outcome.refs) == {} and world.reader.calls == [] and world.batch() is None


async def test_a_native_file_is_attached_by_path_with_the_readers_formats_and_removed_after():
    world = World(LetterReading.ok("rows"))
    letter = await world.letter("a", files=[("statement.pdf", STATEMENT)])
    ref = letter.payload["attachments"][0]["path"]
    world.opener.native(ref)
    await world.session([letter])
    assert world.opener.calls == [(ref, tuple(PDF))]
    label, part = world.reader.calls[0]["parts"]
    assert label.text == "Attachment 1: statement.pdf"
    assert part.path == world.opener.staged[0] and part.mime == "application/pdf"
    assert world.reader.calls[0]["staged"] == [part.path] and not os.path.exists(part.path)


async def test_old_batches_of_the_secretary_are_pruned_and_the_bots_own_files_kept():
    world = World()                                     # the store's clock stamps seeds at 2026-10-20 06:00
    later = datetime(2026, 12, 20, 6, 30, tzinfo=UTC)   # 61 days on: past the 60 days a batch is kept
    world.now = later
    old = world.store.seed(USER, batch_path(BOX, "2026-08-01-0700"), "old", origin=SECRETARY_ORIGIN, read_only=True)
    mine = world.store.seed(USER, f"references/inbox/{BOX}/notes.md", "mine", origin="chat")
    letter = await world.letter("a", text="x")
    world.reader.formats_fail = True                    # the session ends at once: the prune ran first
    outcome = await world.session([letter], at=later)
    assert dict(outcome.refs) == {} and world.reader.calls == []
    assert world.store.live_text(USER, old.path) is None and world.store.live_text(USER, mine.path) == "mine"
    fresh = World()
    kept = fresh.store.seed(USER, batch_path(BOX, "2026-10-19-0700"), "kept", origin=SECRETARY_ORIGIN, read_only=True)
    fresh.reader.formats_fail = True
    await fresh.session([await fresh.letter("a", text="x")])
    assert fresh.store.live_text(USER, kept.path) == "kept"   # a batch younger than 60 days stays


async def test_the_runs_progress_counts_every_letter_whatever_its_answer_from_zero_of_all():
    world = World(LetterReading.ok("rows"), LetterReading.refused("declined by the model"),
                  LetterReading.unavailable("503"))
    letters = [await world.letter(s, text=f"letter {s}", received=START - timedelta(hours=10 - n))
               for n, s in enumerate("abc")]
    letters.append(await world.letter("d", received=START - timedelta(hours=5)))       # nothing readable: no call
    reported = []

    async def progress(done: int, total: int) -> None:
        reported.append((done, total))

    context = InboxRunContext(user_id=USER, account_id=ACCOUNT, zone=BERLIN, now=START, progress=progress)
    outcome = await world.service.session(letters, context, SECRETARY, title="Money transactions", keep=KEEP)

    assert reported == [(0, 4), (1, 4), (2, 4), (3, 4), (4, 4)]
    assert set(outcome.refs) == {letters[0].item_id, letters[1].item_id, letters[3].item_id}


# ------------------------------------------------------------------------------------------------ the read note

def _unreadable(status: ReadStatus) -> OpenedFile:
    return OpenedFile(ReadOutcome(status=status), note="[Tool note: 'statement.pdf' could not be read.]")


@pytest.mark.parametrize(("answer", "text", "opened", "note", "batch_line"), [
    (LetterReading.ok("rows"), "statement attached", None, None, None),
    (LetterReading.refused("declined by the model"), "statement attached", None, "letter_refused",
     "Letter not read: declined by the model."),
    (None, "", _unreadable(ReadStatus.NO_TEXT), "nothing_readable", "Letter not read: nothing in it could be read."),
    (LetterReading.ok("rows"), "statement attached", _unreadable(ReadStatus.ENCRYPTED), "encrypted",
     "Not read: the file is password-protected."),
    (LetterReading.ok("rows"), "statement attached", FileNotFoundError("gone"), "gone",
     "Not read: the file is no longer stored."),
    (LetterReading.ok("rows"), "statement attached", _unreadable(ReadStatus.ERROR), "conversion",
     "Not read: the file could not be converted to text."),
])
async def test_each_handed_letter_carries_its_read_note_and_the_batch_keeps_its_words(answer, text, opened, note,
                                                                                    batch_line):
    world = World(*([answer] if answer is not None else []))
    letter = await world.letter("a", text=text, files=[("statement.pdf", STATEMENT)])
    if opened is not None:
        world.opener.answers[letter.payload["attachments"][0]["path"]] = opened
    outcome = await world.session([letter])
    assert dict(outcome.refs) == {letter.item_id: NAME}
    assert dict(outcome.notes) == ({} if note is None else {letter.item_id: note})
    batch = world.batch() or ""
    assert (batch_line is None and "not read" not in batch.lower()) or (batch_line is not None and batch_line in batch)


async def test_a_letter_with_two_unread_attachments_notes_the_first_by_number_and_an_unavailable_one_none():
    world = World(LetterReading.ok("rows"), LetterReading.unavailable("429"))
    letter = await world.letter("a", text="statement and receipt", files=[("statement.pdf", STATEMENT),
                                                                         ("IMG_0412.pdf", RECEIPT)])
    first, second = (ref["path"] for ref in letter.payload["attachments"])
    world.opener.answers[first] = _unreadable(ReadStatus.TOO_LARGE)
    world.opener.answers[second] = PermissionError("not this owner's")
    later = await world.letter("b", text="the receipt", received=START - timedelta(hours=1))
    outcome = await world.session([letter, later])
    assert dict(outcome.notes) == {letter.item_id: "too_large"} and later.item_id not in outcome.refs
