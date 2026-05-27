"""Tests for the AI enrichment service — OpenRouter client wrapper,
prompt builder, response parser, and error handling.

These tests use mocked HTTP responses to avoid real API calls.
"""

from __future__ import annotations

from unittest.mock import ANY, MagicMock, patch

import httpx
import pytest

from services.ai.enrichment import (
    AIEnrichmentInput,
    AIEnrichmentOutput,
    _AI_DISCLAIMER,
    _AI_LABEL,
    _AI_SYSTEM_PROMPT,
    _build_user_prompt,
    _call_openrouter,
    _parse_openrouter_response,
    generate_ai_summary,
)


# ── _build_user_prompt tests ───────────────────────────────────────────


class TestBuildUserPrompt:
    def test_minimal_input(self):
        """A prompt from minimal input should not crash and include basic fields."""
        inputs = AIEnrichmentInput(title="Test alert", source="wazuh", severity="high")
        prompt = _build_user_prompt(inputs)
        assert "Test alert" in prompt
        assert "wazuh" in prompt
        assert "high" in prompt
        assert "MITRE" in prompt  # instructions are appended

    def test_entities_formatted(self):
        """Entities should appear as a formatted list."""
        inputs = AIEnrichmentInput(
            title="Alert",
            entities=[
                {"entity_type": "ip", "value": "10.0.0.5"},
                {"entity_type": "domain", "value": "evil.example.com"},
            ],
        )
        prompt = _build_user_prompt(inputs)
        assert "ip: 10.0.0.5" in prompt
        assert "domain: evil.example.com" in prompt

    def test_ioc_details_formatted(self):
        """IOC details should appear with verdict and confidence."""
        inputs = AIEnrichmentInput(
            title="Alert",
            ioc_verdict="suspicious",
            ioc_details=[
                {"ioc_value": "10.0.0.5", "consensus_verdict": "malicious", "consensus_confidence": 100.0},
            ],
        )
        prompt = _build_user_prompt(inputs)
        assert "suspicious" in prompt
        assert "10.0.0.5" in prompt
        assert "malicious" in prompt
        assert "100.0" in prompt

    def test_empty_input_non_crashing(self):
        """Empty input should still produce a valid prompt with no placeholder data."""
        inputs = AIEnrichmentInput()
        prompt = _build_user_prompt(inputs)
        assert len(prompt) > 50  # instructions alone are substantial
        assert "## Event Title" not in prompt  # no title = no section


# ── _call_openrouter tests ──────────────────────────────────────────────


class TestCallOpenRouter:
    @patch("services.ai.enrichment.settings")
    @patch("services.ai.enrichment.httpx.AsyncClient")
    async def test_successful_call(self, mock_client_class, mock_settings):
        """A successful OpenRouter call should return the parsed JSON."""
        mock_settings.openrouter_api_key = "sk-test-key"
        mock_settings.openrouter_base_url = "https://openrouter.ai/api/v1"
        mock_settings.openrouter_model = "openai/gpt-4o-mini"
        mock_settings.openrouter_max_tokens = 512
        mock_settings.openrouter_timeout_seconds = 30

        mock_client = mock_client_class.return_value.__aenter__.return_value

        mock_response = MagicMock()
        mock_response.raise_for_status.return_value = None
        mock_response.json.return_value = {
            "choices": [{"message": {"content": "Test summary"}}],
            "usage": {"total_tokens": 42},
        }

        async def _mock_post_impl(*args, **kwargs):
            return mock_response

        mock_client.post = MagicMock(side_effect=_mock_post_impl)

        result = await _call_openrouter("system prompt", "user prompt")

        assert result["choices"][0]["message"]["content"] == "Test summary"
        assert result["usage"]["total_tokens"] == 42

        # Verify the client was called with correct headers
        mock_client.post.assert_called_once_with(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": "Bearer sk-test-key",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://soc-intel-platform.local",
                "X-Title": "SOC Intel Platform",
            },
            json={
                "model": "openai/gpt-4o-mini",
                "messages": [
                    {"role": "system", "content": "system prompt"},
                    {"role": "user", "content": "user prompt"},
                ],
                "max_tokens": 512,
                "temperature": 0.3,
                "top_p": 0.9,
            },
        )

    @patch("services.ai.enrichment.settings")
    async def test_missing_api_key_returns_error(self, mock_settings):
        """If no API key is configured, return an error dict without making HTTP calls."""
        mock_settings.openrouter_api_key = ""

        result = await _call_openrouter("system", "user")

        assert result == {"error": "API key not configured"}

    @patch("services.ai.enrichment.settings")
    @patch("services.ai.enrichment.httpx.AsyncClient")
    async def test_timeout_returns_error_dict(self, mock_client_class, mock_settings):
        """An httpx.TimeoutException should propagate to the caller."""
        mock_settings.openrouter_api_key = "sk-test-key"
        mock_settings.openrouter_base_url = "https://openrouter.ai/api/v1"

        mock_client = mock_client_class.return_value.__aenter__.return_value

        async def _mock_post_impl(*args, **kwargs):
            raise httpx.TimeoutException("timed out")

        mock_client.post = MagicMock(side_effect=_mock_post_impl)

        with pytest.raises(httpx.TimeoutException):
            await _call_openrouter("system", "user")

    @patch("services.ai.enrichment.settings")
    @patch("services.ai.enrichment.httpx.AsyncClient")
    async def test_http_error_raises(self, mock_client_class, mock_settings):
        """An HTTP error should raise HTTPStatusError."""
        mock_settings.openrouter_api_key = "sk-test-key"
        mock_settings.openrouter_base_url = "https://openrouter.ai/api/v1"

        mock_client = mock_client_class.return_value.__aenter__.return_value

        mock_response = MagicMock()
        mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
            "403 Forbidden",
            request=httpx.Request("POST", "https://openrouter.ai/"),
            response=httpx.Response(403),
        )

        async def _mock_post_impl(*args, **kwargs):
            return mock_response

        mock_client.post = MagicMock(side_effect=_mock_post_impl)

        with pytest.raises(httpx.HTTPStatusError):
            await _call_openrouter("system", "user")


# ── _parse_openrouter_response tests ────────────────────────────────────


class TestParseOpenRouterResponse:
    def test_parses_valid_response(self):
        """A valid OpenRouter response should return content and token count."""
        raw = {
            "choices": [{"message": {"content": "This is a summary."}}],
            "usage": {"total_tokens": 25},
        }
        content, tokens = _parse_openrouter_response(raw)
        assert content == "This is a summary."
        assert tokens == 25

    def test_empty_choices(self):
        """Empty choices list should return a fallback message."""
        raw = {"choices": [], "usage": {}}
        content, tokens = _parse_openrouter_response(raw)
        assert "returned no choices" in content
        assert tokens == 0

    def test_empty_content(self):
        """Empty message content should return a fallback message."""
        raw = {"choices": [{"message": {"content": ""}}], "usage": {}}
        content, tokens = _parse_openrouter_response(raw)
        assert "empty response" in content
        assert tokens == 0

    def test_no_usage(self):
        """Missing usage field should still return content with 0 tokens."""
        raw = {"choices": [{"message": {"content": "Summary."}}]}
        content, tokens = _parse_openrouter_response(raw)
        assert content == "Summary."
        assert tokens == 0

    def test_malformed_response(self):
        """A malformed response should return an error message."""
        raw = {"not": "valid"}
        content, tokens = _parse_openrouter_response(raw)
        assert "Failed to parse" in content
        assert tokens == 0


# ── generate_ai_summary integration tests ────────────────────────────────


class TestGenerateAISummary:
    @patch("services.ai.enrichment._call_openrouter")
    async def test_successful_summary(self, mock_call):
        """A successful API call should return structured output with label and disclaimer."""
        mock_call.return_value = {
            "choices": [{"message": {"content": "### Summary\nThe alert shows suspicious activity."}}],
            "usage": {"total_tokens": 45},
        }

        inputs = AIEnrichmentInput(
            alert_id="abc-123",
            source="wazuh",
            severity="high",
            title="Suspicious PowerShell",
            entities=[{"entity_type": "process", "value": "powershell.exe"}],
        )
        result = await generate_ai_summary(inputs)

        assert isinstance(result, AIEnrichmentOutput)
        assert "suspicious activity" in result.summary
        assert result.label == _AI_LABEL
        assert result.disclaimer == _AI_DISCLAIMER
        assert result.model_used != ""
        assert result.tokens_used == 45
        assert result.latency_ms >= 0
        assert result.error is None

    @patch("services.ai.enrichment._call_openrouter")
    async def test_output_contains_non_authoritative_disclaimer(self, mock_call):
        """Every output must have the non-authoritative label and disclaimer."""
        mock_call.return_value = {
            "choices": [{"message": {"content": "Summary text."}}],
            "usage": {"total_tokens": 10},
        }

        result = await generate_ai_summary(AIEnrichmentInput(title="Test"))
        assert "non-authoritative" in result.label.lower()
        assert "NOT authoritative" in result.disclaimer

    @patch("services.ai.enrichment._call_openrouter")
    async def test_timeout_returns_graceful_error(self, mock_call):
        """A timeout should return an AIEnrichmentOutput with an error message, not crash."""
        mock_call.side_effect = httpx.TimeoutException("timed out")

        result = await generate_ai_summary(AIEnrichmentInput(title="Test"))

        assert isinstance(result, AIEnrichmentOutput)
        assert "timed out" in result.summary.lower() or "timeout" in result.summary.lower()
        assert result.error is not None
        assert result.label == _AI_LABEL
        assert result.disclaimer == _AI_DISCLAIMER

    @patch("services.ai.enrichment._call_openrouter")
    async def test_http_error_returns_graceful_error(self, mock_call):
        """An HTTP error should return an AIEnrichmentOutput with an error message."""
        mock_response = httpx.Response(403, request=httpx.Request("POST", "https://openrouter.ai/"))
        mock_call.side_effect = httpx.HTTPStatusError(
            "403 Forbidden", request=httpx.Request("POST", "https://openrouter.ai/"), response=mock_response
        )

        result = await generate_ai_summary(AIEnrichmentInput(title="Test"))

        assert isinstance(result, AIEnrichmentOutput)
        assert "HTTP 403" in result.summary or "unavailable" in result.summary
        assert result.error is not None
        assert result.label == _AI_LABEL

    @patch("services.ai.enrichment._call_openrouter")
    async def test_network_error_returns_graceful_error(self, mock_call):
        """A network error should return an AIEnrichmentOutput, not crash."""
        mock_call.side_effect = httpx.RequestError("connection refused")

        result = await generate_ai_summary(AIEnrichmentInput(title="Test"))

        assert isinstance(result, AIEnrichmentOutput)
        assert "connection refused" in result.summary or "network error" in result.summary
        assert result.error is not None

    @patch("services.ai.enrichment._call_openrouter")
    async def test_empty_input_produces_valid_output(self, mock_call):
        """Even with minimal input, the service should return a valid output."""
        mock_call.return_value = {
            "choices": [{"message": {"content": "Insufficient context to generate a meaningful summary."}}],
            "usage": {"total_tokens": 12},
        }

        result = await generate_ai_summary(AIEnrichmentInput())

        assert isinstance(result, AIEnrichmentOutput)
        assert result.summary != ""
        assert result.label == _AI_LABEL
        assert result.disclaimer == _AI_DISCLAIMER

    @patch("services.ai.enrichment._call_openrouter")
    async def test_missing_api_key_produces_clear_message(self, mock_call):
        """When _call_openrouter returns an error (missing API key), the output should
        reflect the API key issue, not a generic 'no choices' message."""
        mock_call.return_value = {"error": "API key not configured"}

        result = await generate_ai_summary(AIEnrichmentInput(title="Test"))

        assert isinstance(result, AIEnrichmentOutput)
        assert "API key" in result.summary or "not configured" in result.summary
        assert result.error == "API key not configured"
        assert result.label == _AI_LABEL
        assert result.disclaimer == _AI_DISCLAIMER


# ── System prompt integrity ──────────────────────────────────────────────


class TestSystemPromptIntegrity:
    def test_system_prompt_restricts_authoritative_actions(self):
        """The system prompt must forbid scoring, verdicts, and overrides."""
        prompt_lower = _AI_SYSTEM_PROMPT.lower()
        forbidden = [
            "assign",  # "you may NOT assign or suggest severity levels"
            "determine",  # "determine IOC verdicts"
            "override",  # second-person: "override"
            "fabricate",
        ]
        for phrase in forbidden:
            assert phrase in prompt_lower, (
                f"System prompt must forbid '{phrase}' but it was not found"
            )

    def test_system_prompt_allows_non_authoritative_actions(self):
        """The system prompt must allow summarizing, explaining, and suggesting."""
        prompt_lower = _AI_SYSTEM_PROMPT.lower()
        allowed = [
            "summarize",
            "explain",
            "suggest",
            "mitre",
        ]
        for phrase in allowed:
            assert phrase in prompt_lower, (
                f"System prompt must allow '{phrase}' but it was not found"
            )
