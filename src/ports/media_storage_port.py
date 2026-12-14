"""
MediaStoragePort — port for storing binary content in private object storage.

Objects are stored PRIVATELY (no public ACL). Two access paths:
  - Users open files via a capability link built by FileLinkService (token →
    /f/<token> route → short-lived signed URL). The adapter never returns a
    user-facing URL — it returns the storage key, and the service layer mints
    the link (the adapter must not depend on services/ per REQ-ARCH).
  - Agents re-read delivered files server-side via fetch(key) — no external HTTP,
    no dependency on the bucket being public.

Implementations:
  GcsMediaAdapter — uploads to a private GCS bucket; fetch() reads via the SDK.
"""
from abc import ABC, abstractmethod


class MediaStoragePort(ABC):
    """Store binary content privately, addressable by object key."""

    @abstractmethod
    async def store(self, data: bytes, key: str, content_type: str) -> str:
        """
        Upload content to private storage.

        Args:
            data:         Raw bytes to store.
            key:          Object key / path within the storage (e.g. "html/uuid-name.html").
            content_type: MIME type (e.g. "text/html; charset=utf-8").

        Returns:
            The stored object key (NOT a URL). The service layer turns this into a
            capability link via FileLinkService.

        Uploads privately under `key` and returns `key` (never a URL; a user-facing link is
        built by FileLinkService or DocumentDeliveryService). text/html gets a robots noindex
        meta right after the first case-insensitive `<head>` without attributes.
        Idempotency: an existing key is overwritten (last write wins); callers make keys unique.
        Tenancy: none here; the `<prefix>/<user_id>/` key segment is the caller's ownership mark.
        Errors: storage errors propagate.
        """

    @abstractmethod
    async def fetch(self, key: str) -> bytes:
        """
        Read a stored object's bytes server-side (service-account credentials).

        Used by agents to re-read a previously delivered file without going
        through an external URL fetch.

        Args:
            key: Object key as returned by store().

        Returns:
            Raw object bytes.

        Errors: FileNotFoundError when the key does not exist (delivered objects expire);
        other storage errors propagate.
        """

    @abstractmethod
    async def exists(self, key: str) -> bool:
        """
        Whether an object is stored under `key` now. Delivered objects expire (the bucket's lifecycle deletes them)
        while links to them live on; the /f/<token> route asks this before it signs a URL.

        Errors: storage errors other than not-found propagate.
        """

    @abstractmethod
    async def delete(self, key: str) -> None:
        """
        Remove the object stored under `key`. An absent key is success (a retry, or the bucket's lifecycle got there
        first): callers delete as cleanup and must be idempotent.

        Errors: storage errors other than not-found propagate.
        """

    @abstractmethod
    async def generate_signed_url(self, key: str, ttl_seconds: int) -> str:
        """
        Mint a short-lived GCS V4 signed URL for direct browser download.

        Used by the /f/<token> route AFTER token verification: the route mints a
        fresh signed URL on each click and 302-redirects to it, so the private
        object is reachable only through a freshly-signed, short-lived URL.

        On Cloud Run there is no SA key file — implementations sign via IAM
        (signBlob, requires roles/iam.serviceAccountTokenCreator).

        Args:
            key:         Object key as returned by store().
            ttl_seconds: Signed-URL lifetime (e.g. 300 = 5 min).

        Returns:
            Time-limited HTTPS URL to the object.

        A time-limited GET URL, valid `ttl_seconds`, signed as the runtime identity. Does not
        check that the object exists.
        Errors: RuntimeError when the signer's email is unknown.
        """
