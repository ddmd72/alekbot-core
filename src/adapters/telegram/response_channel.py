"""
Telegram-specific implementation of ResponseChannel protocol.
"""
import re
import random
import tempfile
import aiohttp
from typing import Any, Dict, Optional, List
from telegram import Bot, LinkPreviewOptions
from ...domain.messaging import MessageRef, ResponseChannel, RichContent
from ...domain.owner_inbox_digest import DIGEST_CONTENT_TYPE, InboxDigest
from ...domain.ui_messages import StatusType, UIMessage
from ...domain.language import LanguageCode
from ...domain.link_previews import link_previews_allowed
from ...ports.localization_port import LocalizationPort
from ...utils.file_conversion import safe_temp_suffix
from ...utils.message_chunker import MessageChunker
from ...utils.logger import logger


# Telegram-specific constraints
TELEGRAM_MAX_MESSAGE_LENGTH = 4096
# Chunk size must stay under send_message's raw safe_length (0.7×max = 2867),
# otherwise each chunk would be re-truncated on send (MarkdownV2 escaping headroom).
TELEGRAM_CHUNK_SIZE = 2800


class TelegramResponseChannel(ResponseChannel):
    """
    Telegram-specific implementation of ResponseChannel.
    
    Uses plain text (not MarkdownV2) for MVP to avoid escaping complexity.
    """

    def __init__(
        self,
        bot: Bot,
        chat_id: int,
        language: LanguageCode = LanguageCode.UK,
        localization: Optional[LocalizationPort] = None,
    ):
        """
        Initialize Telegram response channel.

        Args:
            bot: Telegram Bot instance (python-telegram-bot)
            chat_id: Telegram chat ID
            language: Effective UI language for this request
            localization: Localization adapter for UI phrases
        """
        self.bot = bot
        self.chat_id = chat_id
        self.channel_id = str(chat_id)
        self.platform = "telegram"
        self.language = language
        self._localization = localization
        self.chunker = MessageChunker(max_length=TELEGRAM_CHUNK_SIZE)
        logger.info(f"✅ TelegramResponseChannel initialized for chat {chat_id}")

    @property
    def max_message_length(self) -> int:
        """Telegram: 4096 chars."""
        return TELEGRAM_MAX_MESSAGE_LENGTH

    @property
    def supports_message_editing(self) -> bool:
        """Telegram: messages editable for 48h."""
        return True

    def _format_for_platform(self, text: str) -> str:
        """
        Format text for Telegram MarkdownV2.
        
        Converts generic Markdown to Telegram's MarkdownV2 format:
        - Escapes special characters
        - Converts ** to * (bold)
        - Preserves inline code with `
        
        https://core.telegram.org/bots/api#markdownv2-style
        """
        if not text:
            return text
        
        # Special characters that need escaping in MarkdownV2
        # BUT we preserve *, _, `, [ for markdown formatting
        chars_to_escape = ['_', '[', ']', '(', ')', '~', '>', '#', '+', '-', '=', '|', '{', '}', '.', '!']
        
        # Step 1: Temporarily protect markdown syntax
        # Replace ** with placeholder before escaping
        text = text.replace('**', '⚡BOLD⚡')
        text = text.replace('__', '⚡ITALIC⚡')
        
        # Step 2: Escape special chars (but not *, _, `)
        for char in chars_to_escape:
            text = text.replace(char, f'\\{char}')
        
        # Step 3: Restore markdown syntax
        text = text.replace('⚡BOLD⚡', '*')  # Bold: ** → *
        text = text.replace('⚡ITALIC⚡', '_')  # Italic: __ → _
        
        return text

    _TG_ESCAPE_CHARS = ['_', '[', ']', '(', ')', '~', '>', '#', '+', '-', '=', '|', '{', '}', '.', '!']

    def _escape_tg(self, text: str) -> str:
        """Escape special chars for Telegram MarkdownV2 plain text."""
        for char in self._TG_ESCAPE_CHARS:
            text = text.replace(char, f'\\{char}')
        return text

    def _resolve_links_telegram(self, formatted_text: str, link_list: Optional[List]) -> str:
        """
        Replace escaped anchors with Telegram MarkdownV2 links [title](url).

        Must be called AFTER _format_for_platform because _format_for_platform escapes
        '[' → '\\[' and ']' → '\\]', so after formatting:
          [display text][N]  becomes  \\[display text\\]\\[N\\]
          [N]                becomes  \\[N\\]

        Handles both patterns:
          \\[display text\\]\\[N\\]  → [display text](url)  (reference-style)
          \\[N\\]                    → [escaped title](url)  (bare anchor)

        In the URL part only ')' and '\\' need escaping per Telegram MarkdownV2 spec.
        """
        if not link_list or not formatted_text:
            return formatted_text
        index = {str(item["anchor"]): item for item in link_list if "anchor" in item}

        # Normalize "escaped_title \[N\]" → "\[escaped_title\]\[N\]".
        # _format_for_platform already escaped [ → \[ and ] → \], so bare anchor \[N\] follows
        # the already-escaped title. Convert to reference-style to avoid name duplication.
        for anchor_str, item in index.items():
            title = item.get("title", "")
            if title:
                escaped_title = self._escape_tg(title)
                repl: str = f"\\[{escaped_title}\\]\\[{anchor_str}\\]"
                formatted_text = re.sub(
                    rf'{re.escape(escaped_title)}\s*\\\[{anchor_str}\\\]',
                    repl.replace("\\", "\\\\"),  # literal replacement: no group/escape processing
                    formatted_text
                )

        def _url(raw: str) -> str:
            return raw.replace("\\", "\\\\").replace(")", "\\)")

        def _replace_ref(match: re.Match) -> str:
            """Handle \\[display text\\]\\[N\\] — display text already escaped."""
            display, anchor = match.group(1), match.group(2)
            item = index.get(anchor)
            if not item:
                return match.group(0)
            return f"[{display}]({_url(item['url'])})"

        def _replace_bare(match: re.Match) -> str:
            """Handle bare \\[N\\] — use title from link_list, escape it."""
            anchor = match.group(1)
            item = index.get(anchor)
            if not item:
                return match.group(0)
            title = self._escape_tg(item["title"])
            return f"[{title}]({_url(item['url'])})"

        # Reference-style first (more specific), then bare anchors
        text = re.sub(r"\\\[(.*?)\\\]\\\[(\d+)\\\]", _replace_ref, formatted_text)
        return re.sub(r"\\\[(\d+)\\\]", _replace_bare, text)

    def _validate_markdown_pairs(self, text: str) -> bool:
        """
        Validate that markdown formatting tags are properly paired.
        
        Telegram MarkdownV2 requires paired * and _ for bold/italic.
        Unpaired tags cause "can't parse entities" errors.
        
        Args:
            text: Formatted text with MarkdownV2 syntax
            
        Returns:
            True if all tags are properly paired
        """
        # Count asterisks (bold)
        asterisk_count = text.count('*')
        # Count underscores (italic) - but exclude escaped ones
        underscore_count = text.count('_') - text.count('\\_')
        
        return asterisk_count % 2 == 0 and underscore_count % 2 == 0

    def _sanitize_unpaired_tags(self, text: str) -> str:
        """
        Remove unpaired markdown tags to prevent Telegram parsing errors.
        
        This is a safety fallback when truncation breaks markdown syntax.
        
        Args:
            text: Formatted text that may have unpaired tags
            
        Returns:
            Text with unpaired tags removed
        """
        # Remove unpaired asterisks (bold)
        asterisk_count = text.count('*')
        if asterisk_count % 2 != 0:
            # Remove last unpaired asterisk
            last_idx = text.rfind('*')
            if last_idx != -1:
                text = text[:last_idx] + text[last_idx+1:]
                logger.debug("🔧 [Telegram] Removed unpaired asterisk at position %d", last_idx)
        
        # Remove unpaired underscores (italic) - but preserve escaped ones
        underscore_count = text.count('_') - text.count('\\_')
        if underscore_count % 2 != 0:
            # Find last non-escaped underscore
            for i in range(len(text) - 1, -1, -1):
                if text[i] == '_' and (i == 0 or text[i-1] != '\\'):
                    text = text[:i] + text[i+1:]
                    logger.debug("🔧 [Telegram] Removed unpaired underscore at position %d", i)
                    break
        
        return text

    _MD_ESCAPE_RE = re.compile(r"\\([_\[\]()~>#+\-=|{}.!\\])")

    def _previews_allowed(self, text: str, link_list: Optional[List]) -> bool:
        """Link-preview decision for an answer: counts the distinct links of its rendered form (anchors resolved to
        links), with the MarkdownV2 escapes removed so a raw `example\\.com` URL counts as `example.com`."""
        rendered = self._resolve_links_telegram(self._format_for_platform(text), link_list)
        return link_previews_allowed(self._MD_ESCAPE_RE.sub(r"\1", rendered))

    @staticmethod
    def _no_preview(previews_allowed: bool) -> Dict[str, Any]:
        """Extra send/edit kwargs: none when previews are allowed, so the call keeps its default shape."""
        return {} if previews_allowed else {"link_preview_options": LinkPreviewOptions(is_disabled=True)}

    async def send_message(self, text: str, thread_id: Optional[str] = None, link_list: Optional[List] = None) -> Any:
        """
        Send a text message to Telegram with graceful markdown fallback.

        Strategy:
        1. Try with MarkdownV2 formatting
        2. If parsing fails due to unpaired tags, sanitize and retry
        3. If still fails, fallback to plain text

        Args:
            text: Message content
            thread_id: Optional message_thread_id for topics
            link_list: Optional [{anchor, title, url}] — [N] anchors resolved to [title](url)

        Returns:
            Message ID (as string)
        """
        return await self._post_message(text, thread_id, link_list)

    async def _post_message(
        self,
        text: str,
        thread_id: Optional[str] = None,
        link_list: Optional[List] = None,
        previews_allowed: Optional[bool] = None,
    ) -> Any:
        """Post one message. `previews_allowed` is the whole answer's link-preview decision when the caller posts a
        part of a longer answer; None means this message is the whole answer and decides on its own text."""
        no_preview = self._no_preview(
            self._previews_allowed(text, link_list) if previews_allowed is None else previews_allowed
        )
        try:
            # Truncate BEFORE formatting to account for escaping overhead
            # MarkdownV2 escaping can add ~30% extra characters
            safe_length = int(TELEGRAM_MAX_MESSAGE_LENGTH * 0.7)  # 2867 chars safety margin

            if len(text) > safe_length:
                text = text[:safe_length] + self._ui_string(UIMessage.RESPONSE_TRUNCATED_SUFFIX)

            formatted = self._format_for_platform(text)
            # Resolve link anchors AFTER formatting: \[N\] → [title](url)
            formatted = self._resolve_links_telegram(formatted, link_list)

            # Validate markdown pairs
            if not self._validate_markdown_pairs(formatted):
                logger.warning("⚠️ [Telegram] Unpaired markdown tags detected, sanitizing...")
                formatted = self._sanitize_unpaired_tags(formatted)

            # Final safety check after formatting
            if len(formatted) > TELEGRAM_MAX_MESSAGE_LENGTH:
                # Fallback: aggressive truncation if escaping blew up the length
                formatted = formatted[:TELEGRAM_MAX_MESSAGE_LENGTH - 50] + "\n\n..."

            message = await self.bot.send_message(
                chat_id=self.chat_id,
                text=formatted,
                parse_mode="MarkdownV2",
                message_thread_id=int(thread_id) if thread_id else None,
                **no_preview,
            )
            return str(message.message_id)

        except Exception as e:
            error_msg = str(e)
            # Telegram API returns "can't parse entities" for markdown errors
            if "can't parse entities" in error_msg or "can't find end of" in error_msg:
                logger.warning(
                    f"⚠️ [Telegram] MarkdownV2 parsing failed: {error_msg}. "
                    f"Falling back to plain text."
                )
                try:
                    # Fallback: send as plain text without formatting
                    message = await self.bot.send_message(
                        chat_id=self.chat_id,
                        text=text,  # Original text, NO formatting
                        parse_mode=None,
                        message_thread_id=int(thread_id) if thread_id else None,
                        **no_preview,
                    )
                    logger.info("✅ [Telegram] Plain text fallback successful")
                    return str(message.message_id)
                except Exception as fallback_error:
                    logger.error(f"❌ [Telegram] Plain text fallback also failed: {fallback_error}")
                    raise
            
            logger.error(f"❌ [TelegramResponseChannel] Failed to send message: {e}")
            raise

    async def send_message_ref(self, text: str) -> MessageRef:
        """Send `text` literally (no parse mode, so `*`, `_` and backticks in it stay as written) and return where it
        landed. A failure is raised: the caller decides what it means."""
        try:
            message = await self.bot.send_message(chat_id=self.chat_id, text=text, parse_mode=None)
        except Exception as e:
            logger.error(f"❌ [TelegramResponseChannel] Failed to send message with ref: {e}")
            raise
        return MessageRef(platform=self.platform, channel_id=self.channel_id, message_id=str(message.message_id))

    async def send_reply(self, text: str, to_message_id: str) -> str:
        """Send `text` literally (no parse mode: it may be model-translated text, which must not meet MarkdownV2
        escaping) as a reply to the message `to_message_id` of this chat; returns the new message's id. A failure is
        logged and raised."""
        try:
            message = await self.bot.send_message(
                chat_id=self.chat_id, text=text, parse_mode=None, reply_to_message_id=int(to_message_id),
            )
        except Exception as e:
            logger.error(f"❌ [TelegramResponseChannel] Failed to send reply to message {to_message_id}: {e}")
            raise
        return str(message.message_id)

    async def send_literal(self, text: str, to_message_id: Optional[str] = None) -> str:
        """Send `text` exactly as written: no parse mode (so `*`, `_`, backticks and `<` stay as written), no link
        anchors. Text over `TELEGRAM_CHUNK_SIZE` is split into several messages; with `to_message_id` the first is a
        reply to that message of this chat. Returns the first message's id. A failure is logged and raised."""
        chunks = self.chunker.split(text) if text else []
        if not chunks:
            raise ValueError("a literal message needs text")
        first = None
        no_preview = self._no_preview(link_previews_allowed(text))
        try:
            for index, chunk in enumerate(chunks):
                extra: Dict[str, Any] = {"reply_to_message_id": int(to_message_id)} if to_message_id and index == 0 else {}
                extra.update(no_preview)
                message = await self.bot.send_message(chat_id=self.chat_id, text=chunk, parse_mode=None, **extra)
                if first is None:
                    first = str(message.message_id)
        except Exception as e:
            logger.error(f"❌ [TelegramResponseChannel] Failed to send literal message: {e}")
            raise
        return str(first)

    async def update_message(self, message_id: str, text: str, link_list: Optional[List] = None) -> None:
        """
        Update an existing Telegram message with graceful markdown fallback.

        Strategy:
        1. Try with MarkdownV2 formatting
        2. If parsing fails, sanitize and retry
        3. If still fails, fallback to plain text
        4. If message too old (>48h), send new message

        Args:
            message_id: Telegram message ID
            text: New message content
            link_list: Optional [{anchor, title, url}] — [N] anchors resolved to [title](url)
        """
        await self._edit_message(message_id, text, link_list)

    async def _edit_message(
        self,
        message_id: str,
        text: str,
        link_list: Optional[List] = None,
        previews_allowed: Optional[bool] = None,
    ) -> None:
        """Edit one message; `previews_allowed` as in `_post_message` (Telegram shows previews on edits too)."""
        if previews_allowed is None:
            previews_allowed = self._previews_allowed(text, link_list)
        no_preview = self._no_preview(previews_allowed)
        try:
            # Truncate BEFORE formatting to account for escaping overhead
            safe_length = int(TELEGRAM_MAX_MESSAGE_LENGTH * 0.7)

            if len(text) > safe_length:
                text = text[:safe_length] + "\n\n..."

            formatted = self._format_for_platform(text)
            formatted = self._resolve_links_telegram(formatted, link_list)

            # Validate markdown pairs
            if not self._validate_markdown_pairs(formatted):
                logger.warning("⚠️ [Telegram] Unpaired markdown tags detected, sanitizing...")
                formatted = self._sanitize_unpaired_tags(formatted)

            # Final safety check
            if len(formatted) > TELEGRAM_MAX_MESSAGE_LENGTH:
                formatted = formatted[:TELEGRAM_MAX_MESSAGE_LENGTH - 50] + "\n\n..."

            await self.bot.edit_message_text(
                chat_id=self.chat_id,
                message_id=int(message_id),
                text=formatted,
                parse_mode="MarkdownV2",
                **no_preview,
            )

        except Exception as e:
            error_msg = str(e)
            
            # Handle markdown parsing errors
            if "can't parse entities" in error_msg or "can't find end of" in error_msg:
                logger.warning(
                    f"⚠️ [Telegram] MarkdownV2 parsing failed on update: {error_msg}. "
                    f"Falling back to plain text."
                )
                try:
                    # Fallback: update with plain text
                    await self.bot.edit_message_text(
                        chat_id=self.chat_id,
                        message_id=int(message_id),
                        text=text,  # Original text, NO formatting
                        parse_mode=None,
                        **no_preview,
                    )
                    logger.info("✅ [Telegram] Plain text update successful")
                    return
                except Exception as fallback_error:
                    logger.error(f"❌ [Telegram] Plain text update also failed: {fallback_error}")
                    # Continue to final fallback (new message)
            
            # Telegram: messages older than 48h cannot be edited
            logger.warning(f"⚠️ [TelegramResponseChannel] Cannot edit message {message_id}: {e}")
            # Final fallback: send new message
            await self._post_message(text, thread_id=None, link_list=None, previews_allowed=previews_allowed)

    async def send_chunked_message(
        self,
        text: str,
        message_id: str,
        thread_id: Optional[str] = None,
        link_list: Optional[List] = None,
    ) -> None:
        """
        Send a long message across multiple Telegram messages.

        Telegram private chats have NO Slack-style threads, so chunks are sent
        as sequential messages: the first REPLACES the status/placeholder bubble
        with real content (never a contentless "ready" marker), the rest follow
        as new messages. ``thread_id`` is only meaningful for forum-topic
        supergroups (``message_thread_id``); it is NOT a per-message reply
        target, so the prior ``thread_id or message_id`` fallback was a bug —
        message_id is a plain message id and Telegram rejects it as a topic id
        in a DM ("message thread not found"), dropping every chunk.

        Args:
            text: Full message content
            message_id: Message to update with the first chunk
            thread_id: Optional forum-topic id (None in DMs)
            link_list: Optional [{anchor, title, url}] — [N] anchors resolved to [title](url)
        """
        chunks = self.chunker.split(text)
        if not chunks:
            return

        previews_allowed = self._previews_allowed(text, link_list)

        # First chunk replaces the status bubble with real content.
        await self._edit_message(message_id, chunks[0], link_list, previews_allowed)

        # Remaining chunks as follow-up messages (no fake thread_id).
        for chunk in chunks[1:]:
            await self._post_message(chunk, thread_id, link_list, previews_allowed)

    async def send_long_text(
        self, text: str, link_list: Optional[List] = None, thread_id: Optional[str] = None
    ) -> Any:
        """Deliver arbitrary-length text without truncation.

        Decides single-vs-multi on the same lengths send_message would truncate
        on: the RAW text at 0.7×max (MarkdownV2 escaping inflates length) and the
        rendered text at the hard max. On overflow it sends sequential messages —
        each chunk is a real message, no contentless placeholder, and no fake
        thread_id (Telegram DMs have no threads). Returns the first message id.
        """
        safe_length = int(TELEGRAM_MAX_MESSAGE_LENGTH * 0.7)
        rendered = self._resolve_links_telegram(self._format_for_platform(text), link_list)
        if len(text) <= safe_length and len(rendered) <= TELEGRAM_MAX_MESSAGE_LENGTH:
            return await self.send_message(text, thread_id=thread_id, link_list=link_list)

        chunks = self.chunker.split(text)
        previews_allowed = self._previews_allowed(text, link_list)
        first = await self._post_message(chunks[0], thread_id, link_list, previews_allowed)
        for chunk in chunks[1:]:
            await self._post_message(chunk, thread_id, link_list, previews_allowed)
        return first

    async def send_flat_response(self, text: str, status_message_id: str) -> None:
        """Send response as top-level messages. First chunk replaces status message."""
        chunks = self.chunker.split(text)
        if not chunks:
            return
        previews_allowed = self._previews_allowed(text, None)
        await self._edit_message(status_message_id, chunks[0], None, previews_allowed)
        for chunk in chunks[1:]:
            await self._post_message(chunk, None, None, previews_allowed)  # no thread_id → top-level

    async def send_rich_content(
        self,
        content: RichContent,
        thread_id: Optional[str] = None
    ) -> Any:
        """
        Send rich content to Telegram.

        For MVP: use fallback text only.
        TODO: Implement Inline Keyboards for tables.

        An `inbox_digest` is posted as its plain-text layout, literally (no parse mode), and its `MessageRef` is returned;
        `thread_id` is ignored for it (Telegram's is a forum topic, not a reply).
        """
        if content.content_type == DIGEST_CONTENT_TYPE:
            text = self._digest_text(content)
            return await self.send_message_ref(text)
        return await self.send_message(content.fallback_text, thread_id)

    def _digest_text(self, content: RichContent) -> str:
        digest = InboxDigest.from_data(content.data)
        digest = digest.with_cut(digest.cut_numbers(self.platform))     # an entry shown cut offers no accepting option
        return digest.plain_text(self.max_message_length)

    async def update_rich_content(self, message_id: str, content: RichContent) -> None:
        """Redraw an `inbox_digest` message: its plain-text layout, literally (no parse mode). A failure is raised."""
        if content.content_type != DIGEST_CONTENT_TYPE:
            raise NotImplementedError(f"telegram cannot update a '{content.content_type}' message")
        text = self._digest_text(content)
        try:
            await self.bot.edit_message_text(chat_id=self.chat_id, message_id=int(message_id), text=text,
                                             parse_mode=None)
        except Exception as e:
            logger.error(f"❌ [TelegramResponseChannel] Failed to update a digest: {type(e).__name__}")
            raise

    def _get_status_phrases(self, status_type: StatusType) -> list:
        if self._localization:
            return self._localization.get_status_phrases(self.language, status_type)
        from ...locales.uk import get_message as get_uk_message
        return get_uk_message(status_type)

    def _ui_string(self, message: UIMessage) -> str:
        if self._localization:
            return self._localization.get_ui_string(self.language, message)
        from ...locales.uk import UI_STRINGS
        return UI_STRINGS[message.value]

    async def send_status(
        self,
        status_type: StatusType,
        thread_id: Optional[str] = None
    ) -> str:
        """Send status message using localized phrases."""
        try:
            messages = self._get_status_phrases(status_type)
            phrase = random.choice(messages)

            status_text = f"⏳ {phrase}."
            message_id = await self.send_message(status_text, thread_id)
            return message_id

        except Exception as e:
            logger.error(f"❌ [TelegramResponseChannel] Failed to send status: {e}")
            raise

    async def send_status_with_phrase(
        self,
        status_type: StatusType,
        thread_id: Optional[str] = None
    ) -> tuple[str, str]:
        """Send status message and return (message_id, phrase)."""
        try:
            messages = self._get_status_phrases(status_type)
            phrase = random.choice(messages)

            status_text = f"⏳ {phrase}."
            message_id = await self.send_message(status_text, thread_id)
            return message_id, phrase

        except Exception as e:
            logger.error(f"❌ [TelegramResponseChannel] Failed to send status with phrase: {e}")
            raise

    async def get_status_phrase(self, status_type: StatusType) -> str:
        """Get localized phrase for status type."""
        return random.choice(self._get_status_phrases(status_type))

    async def get_entertainment_intro(self) -> str:
        """Get localized intro phrase for entertainment messages."""
        if self._localization:
            phrases = self._localization.get_entertainment_intros(self.language)
        else:
            from ...locales.uk import get_entertainment_intros
            phrases = get_entertainment_intros()
        return random.choice(phrases)

    async def send_entertainment_message(
        self,
        text: str,
        thread_id: Optional[str] = None
    ) -> Any:
        """Send entertainment message with emoji prefix."""
        return await self.send_message(f"💡 {text}", thread_id)

    async def update_status_with_phrase_and_dots(
        self,
        message_id: str,
        phrase: str,
        dots_count: int
    ) -> None:
        """Update status message with fixed phrase and animated dots."""
        try:
            dots = '.' * dots_count
            status_text = f"⏳ {phrase}{dots}"
            await self.update_message(message_id, status_text)
        except Exception:
            logger.debug("Status animation update failed (non-critical)")

    async def update_status(
        self,
        message_id: str,
        status_type: StatusType
    ) -> None:
        """Update existing status message with new status type."""
        try:
            messages = self._get_status_phrases(status_type)
            phrase = random.choice(messages)

            status_text = f"⏳ {phrase}."
            await self.update_message(message_id, status_text)

        except Exception as e:
            logger.error(f"❌ [TelegramResponseChannel] Failed to update status: {e}")
            raise

    async def update_status_with_dots(
        self,
        message_id: str,
        status_type: StatusType,
        dots_count: int
    ) -> None:
        """Update existing status message with animated dots."""
        try:
            messages = self._get_status_phrases(status_type)
            phrase = random.choice(messages)

            dots = '.' * dots_count
            status_text = f"⏳ {phrase}{dots}"
            await self.update_message(message_id, status_text)
        except Exception:
            logger.debug("Status animation update failed (non-critical)")

    async def send_document_link(self, url: str, label: str, thread_id: Optional[str] = None) -> None:
        """Send a named document link using Telegram Markdown format."""
        await self.send_message(f"[{label}]({url})", thread_id)

    async def send_file(
        self,
        content: bytes,
        filename: str,
        title: str,
        thread_id: Optional[str] = None,
    ) -> None:
        """Upload a binary file to the Telegram chat via sendDocument."""
        try:
            import io
            await self.bot.send_document(
                chat_id=self.chat_id,
                document=io.BytesIO(content),
                filename=filename,
                caption=title,
                message_thread_id=int(thread_id) if thread_id else None,
            )
        except Exception as e:
            logger.error("❌ [TelegramResponseChannel] send_file failed: %s", e)
            raise

    async def download_file(
        self,
        url: str,
        mime_type: str
    ) -> Optional[str]:
        """
        Download file from Telegram.
        
        Telegram files are accessible via public URL (no auth needed).
        """
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url) as response:
                    if response.status == 200:
                        # Bounded to NAME_MAX bytes — see the Slack twin. Cyrillic names hit
                        # this at ~120 characters, since each costs 2 bytes in UTF-8.
                        filename = url.split('/')[-1]

                        with tempfile.NamedTemporaryFile(
                            delete=False, suffix=safe_temp_suffix(filename)
                        ) as tmp:
                            while True:
                                chunk = await response.content.read(1024)
                                if not chunk:
                                    break
                                tmp.write(chunk)
                            return tmp.name
                    else:
                        logger.error(f"❌ [TelegramResponseChannel] File download failed with status {response.status}")
                        return None

        except Exception as e:
            logger.error(f"❌ [TelegramResponseChannel] Error downloading file: {e}")
            return None

    async def message_link(self, message_id: Optional[str]) -> Optional[str]:
        """Telegram private chats have no message links; the late answer replies instead."""
        return None

    async def send_late_answer(
        self,
        text: str,
        prefix: str,
        origin_message_id: Optional[str],
        link_list: Optional[list] = None,
        link: Optional[str] = None,
    ) -> None:
        """Post a long turn's answer as a new message, replying to the message it answers.

        `link` is accepted for the protocol and unused: the reply is the tie to the origin.
        """
        kwargs: Dict[str, Any] = {"chat_id": self.chat_id, "text": prefix}
        if origin_message_id and str(origin_message_id).isdigit():
            kwargs["reply_to_message_id"] = int(origin_message_id)
        posted = await self.bot.send_message(**kwargs)
        await self.send_chunked_message(
            f"{prefix}\n\n{text}", str(posted.message_id), link_list=link_list,
        )

    async def on_long_turn(self) -> None:
        """No-op: Telegram has no thread lock to release."""
        return None
