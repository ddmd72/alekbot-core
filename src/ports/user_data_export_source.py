"""The per-user reads of the GDPR data export (docs/05_building_blocks/user_cabinet/README.md "Data export")."""
from abc import ABC, abstractmethod
from typing import AsyncIterator

from ..domain.user_data_export import ExportArea, ExportDocument, ExportScope


class UserDataExportSource(ABC):
    """One streaming read per `ExportArea`: every stored document of the scope's user (or account, for the memory
    areas), in no promised order, one at a time (memory stays bounded by the largest document).

    Tenancy: only the scope's own documents; another user's never appear. Documents come back as stored (store types:
    datetimes, vectors as lists of floats, nested maps), with a subcollection folded in under its own key where the
    area says so (skills: `versions`, `files`; skill drafts: `draft_files`; transcripts: `segments` of every part of the
    stored write; notes: `versions`). A transcript is one whole document, never its parts. A drive index record comes
    without `card_vector`. Nothing is filtered for secrets here: that is the caller's `strip_secrets`.
    Errors: a failed read propagates; a missing document is simply absent."""

    @abstractmethod
    def documents(self, area: ExportArea, scope: ExportScope) -> AsyncIterator[ExportDocument]:
        """The area's documents of the scope, lazily."""
