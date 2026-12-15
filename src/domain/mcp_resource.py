"""
The protected resources of the remote MCP server and the rule that binds a scope to its resource.

One authorization server fronts the resource servers: the facts connector (`/mcp`), the drive connector (`/drive-mcp`),
the external task queue's worker resource (`/tasks-mcp`, EXTERNAL_TASK_QUEUE_RFC §5.4), the memory inbox
(`/memory-inbox-mcp`, MCP_MEMORY_SUBMISSIONS_RFC §5.1) and the owner inbox's intake (`/inbox-mcp`: a write-only door into
the one owner-inbox box a grant is bound to). Each has one OAuth scope;
the scope strings live in the composition layer (one of them is also a Firestore collection name, which core layers must
not spell) and are injected as a `scope_of` mapping. A token must never carry an audience its scope does not belong to
(DRIVE_MCP_CONNECTOR_RFC §3.3, E1). A resource missing from the served `uris` is never bound: its scope is refused
(fail closed). Pure: stdlib only.
"""

from enum import Enum
from typing import List, Mapping, Optional, Sequence, Tuple
from urllib.parse import urlsplit, urlunsplit


class MCPResource(str, Enum):
    FACTS = "facts"
    DRIVE = "drive"
    TASKS = "tasks"
    MEMORY_INBOX = "memory_inbox"
    INBOX = "inbox"             # the owner inbox's intake: put records into the one box the grant is bound to


DRIVE_PATH = "/drive-mcp"
TASKS_PATH = "/tasks-mcp"     # not under `/mcp/`: the facts app owns that prefix (EXTERNAL_TASK_QUEUE_RFC §5.4)
MEMORY_INBOX_PATH = "/memory-inbox-mcp"   # not under `/mcp/` either (MCP_MEMORY_SUBMISSIONS_RFC §5.1)
INBOX_PATH = "/inbox-mcp"     # the owner inbox's intake; not under `/mcp/` either


class ResourceRefused(ValueError):
    """The `resource` indicator is not one of the server's resources."""


class ScopeRefused(ValueError):
    """A requested scope does not belong to the resource, or the scopes mix resources."""


def canonical_resource(uri: str) -> str:
    """Lowercase scheme and host, path without a trailing slash (but "/" stays), no query or fragment."""
    parts = urlsplit(uri.strip())
    path = parts.path
    if len(path) > 1:
        path = path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, "", ""))


def drive_resource_uri(facts_resource_uri: str) -> str:
    """Same scheme and host as the facts URI, path DRIVE_PATH (E4: no new deploy key)."""
    parts = urlsplit(facts_resource_uri.strip())
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), DRIVE_PATH, "", ""))


def tasks_resource_uri(facts_resource_uri: str) -> str:
    """Same scheme and host as the facts URI, path TASKS_PATH (no new deploy key, as the drive URI)."""
    parts = urlsplit(facts_resource_uri.strip())
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), TASKS_PATH, "", ""))


def memory_inbox_resource_uri(facts_resource_uri: str) -> str:
    """Same scheme and host as the facts URI, path MEMORY_INBOX_PATH (no new deploy key, as the drive URI)."""
    parts = urlsplit(facts_resource_uri.strip())
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), MEMORY_INBOX_PATH, "", ""))


def inbox_resource_uri(facts_resource_uri: str) -> str:
    """Same scheme and host as the facts URI, path INBOX_PATH (no new deploy key, as the drive URI)."""
    parts = urlsplit(facts_resource_uri.strip())
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), INBOX_PATH, "", ""))


def bind_resource(
    resource: Optional[str],
    scopes: Sequence[str],
    uris: Mapping[MCPResource, str],
    scope_of: Mapping[MCPResource, str],
) -> Tuple[MCPResource, str, List[str]]:
    """Return (kind, canonical uri, bound scopes).

    `scope_of` maps each resource to its one scope.
    `resource` given: it must canonicalise to one of `uris` (else ResourceRefused); every requested scope must be
    that resource's own (else ScopeRefused); none requested -> the resource's own scope.
    `resource` absent: DRIVE when the scopes are exactly its scope; TASKS, MEMORY_INBOX, INBOX when they are exactly that
    resource's scope (a `scope_of` without the resource knows no such scope); FACTS when they are empty or exactly its
    scope; anything else (a mix, an unknown scope) -> ScopeRefused. A kind selected so that is not in `uris` (not served) -> ScopeRefused.
    """
    requested = list(scopes)
    if resource is not None:
        canon = canonical_resource(resource)
        kind = next((k for k, u in uris.items() if canonical_resource(u) == canon), None)
        if kind is None:
            raise ResourceRefused("unknown resource")
        own = scope_of[kind]
        if any(s != own for s in requested):
            raise ScopeRefused(f"scope not for resource {kind.value}")
        return kind, canonical_resource(uris[kind]), [own]

    unique = set(requested)
    if unique == {scope_of[MCPResource.DRIVE]}:
        kind = MCPResource.DRIVE
    elif unique == {scope_of.get(MCPResource.TASKS)}:
        kind = MCPResource.TASKS
    elif unique == {scope_of.get(MCPResource.MEMORY_INBOX)}:
        kind = MCPResource.MEMORY_INBOX
    elif unique == {scope_of.get(MCPResource.INBOX)}:
        kind = MCPResource.INBOX
    elif not unique or unique == {scope_of[MCPResource.FACTS]}:
        kind = MCPResource.FACTS
    else:
        raise ScopeRefused("scope not for resource: unknown or mixed scopes")
    if kind not in uris:
        raise ScopeRefused(f"scope not for resource: {kind.value} is not served")
    return kind, canonical_resource(uris[kind]), [scope_of[kind]]


def is_drive_grant(resource: Optional[str]) -> bool:
    """The consent page's text choice: the resource bound at authorize is the drive connector's."""
    return resource is not None and urlsplit(resource).path.rstrip("/") == DRIVE_PATH


def is_tasks_grant(resource: Optional[str]) -> bool:
    """The resource bound at authorize is the task queue's worker resource: the consent page asks for a worker."""
    return resource is not None and urlsplit(resource).path.rstrip("/") == TASKS_PATH


def is_memory_inbox_grant(resource: Optional[str]) -> bool:
    """The resource bound at authorize is the memory inbox: the consent page says it only sends records for review."""
    return resource is not None and urlsplit(resource).path.rstrip("/") == MEMORY_INBOX_PATH


def is_inbox_grant(resource: Optional[str]) -> bool:
    """The resource bound at authorize is the owner inbox's intake: the consent page asks for the one box it puts into."""
    return resource is not None and urlsplit(resource).path.rstrip("/") == INBOX_PATH
