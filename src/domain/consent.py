"""Versioned consents (decisions/consent_records_and_legal_pages.md).

A consent is the owner's acceptance of one text at one version. The record lives on the user document under the kind's
value; a text change bumps its version here, and every older record then reads as not current, so the Cabinet asks again.

The terms consent's text is two public pages (`src/web/static/privacy.html`, `terms.html`). `LEGAL_PAGE_DIGESTS` records
the sha256 of each page's bytes at every version of the kind, so any change of a page (a word, a tag, a space) is a new
version and a new consent round: tests/unit/domain/test_consent.py fails while a page's bytes differ from
the row of the current version. A row of a published version is never edited.
"""
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Mapping, Optional


class ConsentKind(str, Enum):
    TERMS = "terms"      # Terms of Use and Privacy Policy
    MAIL = "mail"        # reading and indexing the mailbox
    DRIVE = "drive"      # indexing a Google Drive or OneDrive


# The version of each text as published: a date-shaped label that sorts after the one before it. The effective date
# is printed next to it on the pages and may differ from it.
CURRENT_VERSIONS: Mapping[ConsentKind, str] = {
    ConsentKind.TERMS: "2026-12-02",
    ConsentKind.MAIL: "2026-12-01",
    ConsentKind.DRIVE: "2026-12-01",
}

# Kind -> version -> page file (src/web/static/) -> sha256 of the page's bytes as published at that version. Append a
# version when a page changes; the newest one is the kind's CURRENT_VERSIONS entry, and each page shows it.
LEGAL_PAGE_DIGESTS: Mapping[ConsentKind, Mapping[str, Mapping[str, str]]] = {
    ConsentKind.TERMS: {
        "2026-12-01": {"privacy.html": "01e89bc4877089c6ac084fad1e8b42480d08c70ccdca82a404cbd944a3f517fe",
                       "terms.html": "9c1c33902ad14e2076abefc8869b5522a733a5114ae480b392b0537c00b01473"},
        "2026-12-02": {"privacy.html": "3fb9c99180ab3a421fa93d93b743e57aff4b57369e3a4ce972937f132b9f71f8",
                       "terms.html": "11be198e3af14b78c84d74bb2e01bdeb37e4adede29078856a19893a0c2c6cba"},
    },
}


@dataclass(frozen=True)
class ConsentRecord:
    version: str
    accepted_at: datetime


def is_current(kind: ConsentKind, record: Optional[ConsentRecord]) -> bool:
    """Whether `record` accepts the text of `kind` as it stands now."""
    return record is not None and record.version == CURRENT_VERSIONS[kind]
