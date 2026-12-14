"""
Platform-agnostic messaging domain entities.
These DTOs allow adapters to translate platform-specific events into a common format.
"""
from dataclasses import dataclass, field
from typing import List, Optional, Any, Protocol, Dict
from abc import abstractmethod
from .ui_messages import StatusType


def session_id_for(user_id: str, channel_id: str) -> str:
    """The chat session of a user in one channel (Slack C.../D..., Telegram chat id): deterministic, one per channel."""
    return f"{user_id}:{channel_id}"


@dataclass
class FileAttachment:
    """Platform-agnostic file attachment representation."""
    url: str
    mime_type: str
    filename: str
    size_bytes: Optional[int] = None
    # Speech, not a document: the platform recorded it as a voice message. Its transcript
    # becomes the user's message text instead of file content, so it reaches history.
    is_voice_message: bool = False


@dataclass(frozen=True)
class MessageRef:
    """Where a posted message lives, as the platform names it: enough to find it again (to edit it, or to match a reply to it)."""
    platform: str
    channel_id: str
    message_id: str


@dataclass
class MessageContext:
    """
    Platform-agnostic message context.
    Driving adapters (Slack, Telegram, Web) translate their events into this DTO.

    SESSION_26: Added account_id for multi-tenant billing and prompt hierarchy.
    """
    text: str
    session_id: str
    user_id: str
    account_id: str  # SESSION_26: Required for 4-level prompt resolution
    attachments: List[FileAttachment] = field(default_factory=list)
    thread_id: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)  # Platform-specific extras
    language: str = "uk"  # Effective UI language (RFC: MULTILINGUAL_SUPPORT_RFC.md §13.3)
    # The rendered geo mark a queued `$geo` turn carries (GEO_MARKS_RFC §4.5): a user-message part before the owner's text.
    geo_mark_note: Optional[str] = None


# Rich-content types delivered as a real file/image (fetch + platform upload), not by the channel's Block Kit renderer.
MEDIA_CONTENT_TYPES = frozenset({"weather_image", "map_image", "file", "widget"})


@dataclass
class RichContent:
    """
    Platform-agnostic container for structured (rich) responses.

    Adapters decide how to render specific content types.
    Always include a fallback_text for platforms without rich support.
    """
    content_type: str
    data: Dict[str, Any]
    fallback_text: str


@dataclass
class SmartResponse:
    """
    Smart Pass response payload.

    If structured_data is present, ConversationHandler may route via
    ResponseChannel.send_rich_content().
    """
    text: str
    structured_data: Optional[RichContent] = None
    link_list: List[Any] = field(default_factory=list)  # [{anchor, title, url}] — inline link anchors


class ResponseChannel(Protocol):
    """
    Interface for sending responses back to the user.
    Each adapter implements this protocol for their specific platform.

    This abstraction allows ConversationHandler to be completely platform-agnostic.
    """

    platform: str       # "slack" | "telegram" — used by UserNotificationService
    channel_id: str     # platform channel identifier — used by UserNotificationService

    @property
    @abstractmethod
    def max_message_length(self) -> int:
        """Return platform's max message length."""
        ...
    
    @property
    @abstractmethod
    def supports_message_editing(self) -> bool:
        """Return whether platform supports editing messages."""
        ...
    
    @abstractmethod
    async def send_message(self, text: str, thread_id: Optional[str] = None, link_list: Optional[List[Any]] = None) -> Any:
        """
        Send a text message to the user.

        Args:
            text: Message content
            thread_id: Optional thread/conversation identifier
            link_list: Optional [{anchor, title, url}] — numeric anchors [N] in text resolved platform-specifically

        Returns:
            Platform-specific message object
        """
        ...

    async def send_message_ref(self, text: str) -> MessageRef:
        """
        Send a text message and return where it landed (platform, channel, message id).

        Not abstract: only a channel whose platform can later match a reply to the message implements it.
        """
        raise NotImplementedError(f"{self.platform} cannot return a message reference")

    async def send_reply(self, text: str, to_message_id: str) -> Any:
        """
        Post `text` tied to the message `to_message_id` of this channel, the way the platform ties a reply to a message
        (a thread reply on Slack, a reply on Telegram). The text is literal, as in `send_literal`. A failure is raised:
        the caller decides what it means.

        Not abstract: only a platform whose messages can be matched by a reply implements it.
        """
        raise NotImplementedError(f"{self.platform} cannot reply to a message")

    async def send_literal(self, text: str, to_message_id: Optional[str] = None) -> Any:
        """
        Deliver `text` exactly as written: nothing in it is formatted, linked, mentioned or obeyed by the platform. For
        text whose author is not the bot (a stored fact, a model-translated label): `<!channel>`, `<@U1>`, `&amp;`, `*`
        and backticks are shown, not interpreted. No link anchors are resolved. Text over the platform's length is split
        into several messages. With `to_message_id` the (first) message is a reply to that message, as `send_reply`.
        A failure is raised: the caller decides what it means.

        Not abstract: a channel that cannot do it refuses, and the caller must not fall back to `send_message`, whose
        formatting is what this method exists to avoid.
        """
        raise NotImplementedError(f"{self.platform} cannot send literal text")

    @abstractmethod
    async def update_message(self, message_id: str, text: str, link_list: Optional[List[Any]] = None) -> None:
        """
        Update an existing message (for streaming/status updates).

        Args:
            message_id: Platform-specific message identifier
            text: New message content
            link_list: Optional [{anchor, title, url}] — numeric anchors [N] in text resolved platform-specifically
        """
        ...

    @abstractmethod
    async def send_chunked_message(self, text: str, message_id: str, thread_id: Optional[str] = None, link_list: Optional[List[Any]] = None) -> None:
        """
        Send a long message by updating the first message and posting the rest as thread replies.

        Args:
            text: Full message content
            message_id: Message to update with the first chunk
            thread_id: Optional thread identifier
            link_list: Optional [{anchor, title, url}] — numeric anchors [N] in text resolved platform-specifically
        """
        ...

    @abstractmethod
    async def send_long_text(
        self, text: str, link_list: Optional[List[Any]] = None, thread_id: Optional[str] = None
    ) -> Any:
        """
        Deliver arbitrary-length text without truncation, threading any overflow.

        The adapter owns the single-vs-thread decision because only it knows the
        rendered length after platform link resolution and formatting. It resolves
        link anchors and formats FIRST, then:
          - rendered length fits → one message (no placeholder).
          - rendered length overflows → a placeholder message + the body split into
            threaded chunks (via send_chunked_message).

        Callers must NOT pre-estimate length from the raw text — the raw length is
        smaller than the rendered length once [N] anchors expand into full links.

        Args:
            text: Full message content (may contain [N] link anchors).
            link_list: Optional [{anchor, title, url}] — anchors resolved platform-specifically.
            thread_id: Optional thread/conversation identifier.

        Returns:
            Platform-specific object for the first (or only) message sent.
        """
        ...

    @abstractmethod
    async def send_flat_response(self, text: str, status_message_id: str) -> None:
        """
        Send a response as top-level messages (no threads).

        Replaces status_message_id with the first chunk. If text exceeds platform
        limits, sends remaining chunks as separate top-level messages. All messages
        stay in channel history (visible to conversations.history API).

        Used by bound channel sessions where history is fetched from platform API.
        """
        ...

    @abstractmethod
    async def send_rich_content(self, content: RichContent, thread_id: Optional[str] = None) -> Any:
        """
        Send structured rich content to the user.

        Adapters must render if supported, otherwise fallback to content.fallback_text.

        Args:
            content: Structured payload + fallback text
            thread_id: Optional thread/conversation identifier

        Returns:
            Platform-specific message object; for an `inbox_digest` the posted message's `MessageRef` (no other
            caller reads the value)
        """
        ...

    async def update_rich_content(self, message_id: str, content: RichContent) -> None:
        """
        Replace the message `message_id` of this channel, posted by `send_rich_content`, with `content` (the owner inbox's
        digest after a decision). A failure is raised: the caller decides what it means.

        Not abstract: only a channel that returns a `MessageRef` for rich content implements it.
        """
        raise NotImplementedError(f"{self.platform} cannot update a rich-content message")

    @abstractmethod
    async def send_status(self, status_type: StatusType, thread_id: Optional[str] = None) -> str:
        """
        Send a status/thinking message using semantic status type.
        
        Args:
            status_type: Semantic status type (THINKING, SEARCHING_MEMORY, etc.)
            thread_id: Optional thread identifier
            
        Returns:
            Message ID for future updates
        """
        ...
    
    @abstractmethod
    async def send_status_with_phrase(self, status_type: StatusType, thread_id: Optional[str] = None) -> tuple[str, str]:
        """
        Send a status message and return both message ID and the chosen phrase.
        
        Args:
            status_type: Semantic status type
            thread_id: Optional thread identifier
            
        Returns:
            Tuple of (message_id, phrase)
        """
        ...
    
    @abstractmethod
    async def get_status_phrase(self, status_type: StatusType) -> str:
        """
        Get a localized phrase for a status type.
        
        Args:
            status_type: Semantic status type
            
        Returns:
            Localized phrase (without emoji or dots)
        """
        ...

    @abstractmethod
    async def get_entertainment_intro(self) -> str:
        """
        Get a localized intro phrase for entertainment messages.

        Returns:
            Localized intro phrase
        """
        ...

    @abstractmethod
    async def send_entertainment_message(self, text: str, thread_id: Optional[str] = None) -> Any:
        """
        Send a dedicated entertainment message (for web search).

        Args:
            text: Entertainment message body
            thread_id: Optional thread identifier

        Returns:
            Platform-specific message object
        """
        ...
    
    @abstractmethod
    async def update_status_with_phrase_and_dots(self, message_id: str, phrase: str, dots_count: int) -> None:
        """
        Update status message with fixed phrase and animated dots.
        
        Args:
            message_id: Platform-specific message identifier
            phrase: Fixed phrase (without dots)
            dots_count: Number of dots to display (1-5)
        """
        ...
    
    @abstractmethod
    async def update_status(self, message_id: str, status_type: StatusType) -> None:
        """
        Update an existing status message with new status type.
        
        Args:
            message_id: Platform-specific message identifier
            status_type: New semantic status type
        """
        ...
    
    @abstractmethod
    async def update_status_with_dots(self, message_id: str, status_type: StatusType, dots_count: int) -> None:
        """
        Update an existing status message with animated dots.
        
        Args:
            message_id: Platform-specific message identifier
            status_type: Semantic status type
            dots_count: Number of dots to display (1-5)
        """
        ...
    
    @abstractmethod
    async def send_document_link(self, url: str, label: str, thread_id: Optional[str] = None) -> None:
        """
        Send a named document link. Format is platform-specific.

        Args:
            url:       Public document URL (e.g. GCS).
            label:     Human-readable display name shown as link text.
            thread_id: Optional thread identifier.
        """
        ...

    @abstractmethod
    async def send_file(
        self,
        content: bytes,
        filename: str,
        title: str,
        thread_id: Optional[str] = None,
    ) -> None:
        """
        Upload a binary file to the platform. Format is platform-specific.

        Args:
            content:   Raw file bytes.
            filename:  Filename with extension (e.g. "report.pdf").
            title:     Human-readable title shown in the platform UI.
            thread_id: Optional thread identifier.

        Raises:
            ChannelFileUploadTransient: the upload failed in a way worth retrying (adapters that can tell raise it;
                every other error is permanent for the caller).
        """
        ...

    @abstractmethod
    async def download_file(self, url: str, mime_type: str) -> Optional[str]:
        """
        Download a file attachment.

        Args:
            url: File URL
            mime_type: File MIME type

        Returns:
            Local file path or None if download failed
        """
        ...

    @abstractmethod
    async def message_link(self, message_id: Optional[str]) -> Optional[str]:
        """A link to one of this channel's messages, or None where the platform has none."""
        ...

    @abstractmethod
    async def send_late_answer(
        self, text: str, prefix: str, origin_message_id: Optional[str],
        link_list: Optional[List[Any]] = None, link: Optional[str] = None,
    ) -> None:
        """Post a long turn's answer in the main feed, marked and tied to the message it answers.

        `link`: the origin's link (from `message_link`) when the caller already has it, so
        the channel does not fetch it a second time.
        """
        ...

    @abstractmethod
    async def on_long_turn(self) -> None:
        """Called once when the turn passes the 90 s mark (Slack: release the thread lock)."""
        ...
