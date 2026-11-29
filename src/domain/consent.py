"""Versioned consents (decisions/consent_records_and_legal_pages.md).

A consent is the owner's acceptance of one text at one version. The record lives on the user document under the kind's
value; a text change bumps its version here, and every older record then reads as not current, so the Cabinet asks again.
"""
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Mapping, Optional


class ConsentKind(str, Enum):
    TERMS = "terms"      # Terms of Use and Privacy Policy
    MAIL = "mail"        # reading and indexing the mailbox
    DRIVE = "drive"      # indexing a Google Drive or OneDrive


# The version of each text as published: the date of its effective day.
CURRENT_VERSIONS: Mapping[ConsentKind, str] = {
    ConsentKind.TERMS: "2026-12-01",
    ConsentKind.MAIL: "2026-12-01",
    ConsentKind.DRIVE: "2026-12-01",
}

@dataclass(frozen=True)
class ConsentRecord:
    version: str
    accepted_at: datetime


def is_current(kind: ConsentKind, record: Optional[ConsentRecord]) -> bool:
    """Whether `record` accepts the text of `kind` as it stands now."""
    return record is not None and record.version == CURRENT_VERSIONS[kind]
