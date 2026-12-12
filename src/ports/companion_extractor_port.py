"""
CompanionExtractorPort — boundary between its callers (services/, domain+ports imports only) and the concrete
per-companion-type extractor agent (agents/), which only composition/ may import directly.

Raises on failure (any Exception) rather than returning a status object — a caller treats any exception the way it
would treat an AgentResponse.failure().
"""
from abc import ABC, abstractmethod
from typing import Any, Dict, List


class CompanionExtractorPort(ABC):

    @abstractmethod
    async def extract(
        self,
        companion_type: str,
        account_id: str,
        created_by_user_id: str,
        messages: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Run the companion_type's extractor over a batch of messages.

        Returns {"records": [{"text": str, "domain": str, "tags": [str]}], "summary": str}
        (the voice summarizer's types — "voice" and each CALL_FILE_SUMMARIZER_TYPES value — add "title": str and
        always return no records; "voice" adds "keep": bool, false when the call leaves no note).
        Raises on failure (unknown companion_type, missing user, LLM/parse error)."""
