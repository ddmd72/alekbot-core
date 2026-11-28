"""
Unit tests for WebSearchAgent.
"""

import pytest
from unittest.mock import AsyncMock, MagicMock
from src.agents.web_search_agent import WebSearchAgent
from src.domain.agent import AgentConfig, AgentMessage, AgentIntent, AgentStatus
from src.ports.llm_port import AgentExecutionContext, ProviderCapabilities, LLMPort, LLMResponse, LLMRequest
from src.domain.user import PerformanceTier
from src.adapters.in_memory_provider_resilience import InMemoryProviderResilience


class TestWebSearchAgent:
    """Test suite for WebSearchAgent."""

    @pytest.fixture
    def mock_llm(self):
        llm = MagicMock(spec=LLMPort)
        llm.generate_content = AsyncMock(return_value=LLMResponse(text=""))
        # fetch_url resolves its own (cheaper) tier through the port — see
        # WebSearchAgentConfig.fetch_url_tier. Port contract returns a model name.
        llm.get_model_for_tier = MagicMock(return_value="gpt-5.4-nano")
        return llm

    @pytest.fixture
    def mock_prompt_builder(self):
        pb = MagicMock()
        pb.build_for_agent = AsyncMock(return_value="cognitive_process {}")
        return pb

    @pytest.fixture
    def agent(self, mock_llm, mock_prompt_builder):
        config = AgentConfig(
            agent_id="web_agent",
            agent_type="web_search",
            llm_model="gemini-3-flash-preview"
        )
        ec = AgentExecutionContext(
            agent_type="websearch",
            provider=mock_llm,
            model_name="gemini-3-flash-preview",
            tier=PerformanceTier.ECO,
            capabilities=ProviderCapabilities(),
            resilience_port=InMemoryProviderResilience(),
        )
        return WebSearchAgent(
            config=config,
            execution_context=ec,
            prompt_builder=mock_prompt_builder,
        )

    # ------------------------------------------------------------------ #
    # can_handle
    # ------------------------------------------------------------------ #

    @pytest.mark.asyncio
    async def test_can_handle_query(self, agent):
        message = AgentMessage.create(
            sender="test", recipient="web_agent",
            intent=AgentIntent.QUERY,
            payload={"query": "What is the weather?"}
        )
        assert await agent.can_handle(message) is True

    @pytest.mark.asyncio
    async def test_can_handle_url(self, agent):
        message = AgentMessage.create(
            sender="test", recipient="web_agent",
            intent=AgentIntent.QUERY,
            payload={"url": "https://example.com"}
        )
        assert await agent.can_handle(message) is True

    @pytest.mark.asyncio
    async def test_can_handle_wrong_intent(self, agent):
        message = AgentMessage.create(
            sender="test", recipient="web_agent",
            intent=AgentIntent.DELEGATE,
            payload={"query": "weather"}
        )
        assert await agent.can_handle(message) is False

    @pytest.mark.asyncio
    async def test_can_handle_empty_payload(self, agent):
        message = AgentMessage.create(
            sender="test", recipient="web_agent",
            intent=AgentIntent.QUERY,
            payload={}
        )
        assert await agent.can_handle(message) is False

    # ------------------------------------------------------------------ #
    # search_web path
    # ------------------------------------------------------------------ #

    @pytest.mark.asyncio
    async def test_execute_search_web_success(self, agent):
        agent._llm.generate_content = AsyncMock(
            return_value=LLMResponse(text="The weather is sunny.")
        )
        message = AgentMessage.create(
            sender="test", recipient="web_agent",
            intent=AgentIntent.QUERY,
            payload={"query": "weather in Springfield"}
        )

        response = await agent.execute(message)

        assert response.status == AgentStatus.SUCCESS
        assert response.result == "The weather is sunny."
        assert response.confidence > 0.0
        agent._llm.generate_content.assert_called_once()
        # Verify use_grounding=True; system_instruction = cognitive process + datetime; user message = raw query
        sent_request: LLMRequest = agent._llm.generate_content.call_args.kwargs["request"]
        assert sent_request.use_grounding is True
        assert sent_request.tools is None
        assert sent_request.system_instruction is not None
        assert "current_date_time" in sent_request.system_instruction
        assert sent_request.messages[0].parts[0].text == "weather in Springfield"

    @pytest.mark.asyncio
    async def test_build_for_agent_excludes_biographical(self, agent, mock_prompt_builder):
        """Web search omits biographical facts — PII irrelevant to a grounded-search agent."""
        agent._llm.generate_content = AsyncMock(return_value=LLMResponse(text="ok"))
        message = AgentMessage.create(
            sender="test", recipient="web_agent",
            intent=AgentIntent.QUERY,
            payload={"query": "weather in Springfield"},
        )

        await agent.execute(message)

        kwargs = mock_prompt_builder.build_for_agent.await_args.kwargs
        assert kwargs["include_biographical"] is False
        assert kwargs["agent_type"] == "websearch"

    @pytest.mark.asyncio
    async def test_execute_search_web_no_results(self, agent):
        agent._llm.generate_content = AsyncMock(
            return_value=LLMResponse(text=None)
        )
        message = AgentMessage.create(
            sender="test", recipient="web_agent",
            intent=AgentIntent.QUERY,
            payload={"query": "unknown thing"}
        )

        response = await agent.execute(message)

        assert response.status == "partial"
        assert "No relevant information" in response.result
        assert response.confidence == 0.0

    @pytest.mark.asyncio
    async def test_execute_search_web_llm_error(self, agent):
        agent._llm.generate_content = AsyncMock(side_effect=Exception("API Error"))
        message = AgentMessage.create(
            sender="test", recipient="web_agent",
            intent=AgentIntent.QUERY,
            payload={"query": "weather"}
        )

        response = await agent.execute(message)

        assert response.status == AgentStatus.FAILED
        assert "Web search failed" in response.error

    # ------------------------------------------------------------------ #
    # fetch_url path
    # ------------------------------------------------------------------ #

    @pytest.mark.asyncio
    async def test_execute_fetch_url_success(self, agent):
        agent._llm.generate_content = AsyncMock(
            return_value=LLMResponse(text="Page content here.")
        )
        message = AgentMessage.create(
            sender="test", recipient="web_agent",
            intent=AgentIntent.QUERY,
            payload={"url": "https://example.com/article"}
        )

        response = await agent.execute(message)

        assert response.status == AgentStatus.SUCCESS
        assert response.result == "Page content here."
        agent._llm.generate_content.assert_called_once()
        sent_request: LLMRequest = agent._llm.generate_content.call_args.kwargs["request"]
        assert sent_request.use_grounding is True
        assert "https://example.com/article" in sent_request.messages[0].parts[0].text

    @pytest.mark.asyncio
    async def test_execute_fetch_url_error(self, agent):
        agent._llm.generate_content = AsyncMock(side_effect=Exception("Fetch failed"))
        message = AgentMessage.create(
            sender="test", recipient="web_agent",
            intent=AgentIntent.QUERY,
            payload={"url": "https://example.com"}
        )

        response = await agent.execute(message)

        assert response.status == AgentStatus.FAILED
        assert "URL fetch failed" in response.error

    # ------------------------------------------------------------------ #
    # edge cases
    # ------------------------------------------------------------------ #

    @pytest.mark.asyncio
    async def test_execute_missing_query_and_url(self, agent):
        message = AgentMessage.create(
            sender="test", recipient="web_agent",
            intent=AgentIntent.QUERY,
            payload={}
        )

        response = await agent.execute(message)

        assert response.status == AgentStatus.FAILED
        assert "No query or url" in response.error

    @pytest.mark.asyncio
    async def test_url_takes_priority_over_query(self, agent):
        """When both url and query present, url path is taken."""
        agent._llm.generate_content = AsyncMock(
            return_value=LLMResponse(text="Fetched content.")
        )
        message = AgentMessage.create(
            sender="test", recipient="web_agent",
            intent=AgentIntent.QUERY,
            payload={"url": "https://example.com", "query": "ignored"}
        )

        response = await agent.execute(message)

        assert response.status == AgentStatus.SUCCESS
        sent_request: LLMRequest = agent._llm.generate_content.call_args.kwargs["request"]
        assert "https://example.com" in sent_request.messages[0].parts[0].text

    @pytest.mark.asyncio
    async def test_fetch_url_intent_without_a_url_is_refused_not_searched(self, agent):
        message = AgentMessage.create(
            sender="test", recipient="web_agent",
            intent=AgentIntent.QUERY,
            payload={"intent": "fetch_url", "query": "the price on the page"}
        )

        response = await agent.execute(message)

        assert response.status == AgentStatus.FAILED
        assert response.error == "fetch_url needs the page address in context.url"
        agent._llm.generate_content.assert_not_called()

    @pytest.mark.asyncio
    async def test_fetch_url_intent_with_a_url_fetches(self, agent):
        agent._llm.generate_content = AsyncMock(return_value=LLMResponse(text="Page content here."))
        message = AgentMessage.create(
            sender="test", recipient="web_agent",
            intent=AgentIntent.QUERY,
            payload={"intent": "fetch_url", "query": "the price", "url": "https://example.com/a"}
        )

        response = await agent.execute(message)

        assert response.status == AgentStatus.SUCCESS
        sent_request: LLMRequest = agent._llm.generate_content.call_args.kwargs["request"]
        assert "https://example.com/a" in sent_request.messages[0].parts[0].text

    @pytest.mark.asyncio
    async def test_search_web_intent_with_only_a_query_still_searches(self, agent):
        agent._llm.generate_content = AsyncMock(return_value=LLMResponse(text="Sunny."))
        message = AgentMessage.create(
            sender="test", recipient="web_agent",
            intent=AgentIntent.QUERY,
            payload={"intent": "search_web", "query": "weather in Springfield"}
        )

        response = await agent.execute(message)

        assert response.status == AgentStatus.SUCCESS
        assert response.result == "Sunny."
