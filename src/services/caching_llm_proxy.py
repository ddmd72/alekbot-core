"""Transparent LLM proxy that injects prompt cache configuration.

Agents receive this proxy instead of the raw LLM provider.
They call generate_content() as usual — the proxy enriches
the request with cache_config before forwarding to the real adapter.

See: docs/10_rfcs/HEXAGONAL_PROMPT_CACHING_RFC.md
"""

from typing import Any, Dict, List, Optional, Tuple

from ..domain.native_format import NativeFormat
from ..ports.llm_port import (
    CacheLifetime,
    LLMPort,
    LLMRequest,
    LLMResponse,
    PromptCacheConfig,
    ProviderCapabilities,
    Message,
    MessagePart,
)
from ..domain.user import PerformanceTier


class CachingLLMProxy(LLMPort):
    """Transparent proxy that injects prompt cache config into LLM requests.

    Agents receive this proxy instead of the raw provider via AgentExecutionContext.
    The proxy enriches each LLMRequest with the resolved cache_config,
    then forwards to the real adapter. If the request already has an explicit
    cache_config, the proxy respects it and does not override.
    """

    def __init__(self, inner: LLMPort, cache_config: PromptCacheConfig):
        self._inner = inner
        self._cache_config = cache_config

    async def generate_content(self, request: LLMRequest) -> LLMResponse:
        if not request.cache_config and self._cache_config:
            request = request.model_copy(
                update={"cache_config": self._cache_config}
            )
        return await self._inner.generate_content(request=request)

    def supports_caching(self) -> bool:
        return self._inner.supports_caching()

    async def upload_file(self, path: str, mime_type: str) -> MessagePart:
        return await self._inner.upload_file(path, mime_type)

    def get_capabilities(self) -> ProviderCapabilities:
        return self._inner.get_capabilities()

    def provider_name(self) -> str:
        return self._inner.provider_name()

    def native_formats(self, model_name: str) -> Tuple[NativeFormat, ...]:
        return self._inner.native_formats(model_name)

    def cache_keepalive_s(self, model_name: str, lifetime: CacheLifetime) -> Optional[int]:
        return self._inner.cache_keepalive_s(model_name, lifetime)

    async def native_items(self, run: List[Message], model_name: str) -> Optional[List[Dict[str, Any]]]:
        return await self._inner.native_items(run, model_name)

    def get_model_for_tier(self, tier: PerformanceTier) -> str:
        return self._inner.get_model_for_tier(tier)
