"""The listing of a user's uploaded files (the data export keeps their metadata only)."""
from abc import ABC, abstractmethod
from typing import List

from ..domain.user_data_export import UploadedFileInfo


class UserFileListingPort(ABC):
    @abstractmethod
    async def list_files(self, user_id: str) -> List[UploadedFileInfo]:
        """Every uploaded file of the user: name, content type, size, upload time. Metadata only, never the bytes.
        Tenancy: only `{user_id}/files/` objects. Errors: nothing uploaded → []; a storage failure propagates."""
