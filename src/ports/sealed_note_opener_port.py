"""SealedNoteOpenerPort — the boundary that opens a sealed voice note (docs/10_rfcs/VOICE_NOTES_RFC.md §7).

The phone seals each note to a public key whose private half never leaves a key service; only that service can recover
the shared secret from the note's header. This port hides which service and which KEM: the caller gives the whole blob and
gets the audio back, and asks for the public key the phone seals to.

Errors, by what the caller does about them: `NoteOpenError` — this blob can never open (bad envelope, a key version this
deployment does not hold, the key service refused it, a chunk failed authentication): retrying cannot help. Anything the
service could not answer now (`NoteOpenUnavailable`, or an unexpected SDK error) is transient: the caller counts an attempt
and tries again.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass

from ..domain.voice_note_envelope import NoteHeader, NoteKem


class NoteOpenError(Exception):
    """The blob can never open; `code` is stable (bad_magic, bad_version, bad_field, truncated, unknown_key_version,
    kms_refused, chunk_auth)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class NoteOpenUnavailable(Exception):
    """The key service could not answer now (outage, quota, a failed integrity check on its answer)."""


@dataclass(frozen=True)
class OpenedNote:
    """`pcm` is 16-bit little-endian mono audio; `cut_short` is True when no final chunk was found (the recording ended
    abruptly and what authenticated was kept)."""
    pcm: bytes
    cut_short: bool
    header: NoteHeader


@dataclass(frozen=True)
class SealedNoteKey:
    """The public key a phone seals to: the KMS key version number, the KEM and the key bytes (X-Wing raw public key, or
    an RSA SubjectPublicKeyInfo DER)."""
    key_version: str
    kem: NoteKem
    public_key: bytes


class SealedNoteOpenerPort(ABC):

    @abstractmethod
    async def open(self, sealed: bytes) -> OpenedNote:
        """The audio of a `.vnote` blob. Raises NoteOpenError for a blob that can never open; a transient failure of the
        key service propagates (NoteOpenUnavailable or the SDK's own error)."""

    @abstractmethod
    async def public_key(self) -> SealedNoteKey:
        """The key a phone seals to. Errors of the key service propagate (a missing permission among them)."""
