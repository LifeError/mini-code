"""Anthropic provider — thin wrapper that keeps the internal format as-is."""

from .base import BaseProvider, LLMResponse

try:
    from anthropic import Anthropic
except ImportError:
    Anthropic = None


class AnthropicProvider(BaseProvider):
    """Provider for Anthropic Claude models.

    Since the internal format IS the Anthropic format, this is a thin shim.
    """

    def __init__(self, api_key: str, base_url: str,
                 default_model: str, fallback_model: str = ""):
        super().__init__(api_key, base_url, default_model, fallback_model)
        if Anthropic is None:
            raise ImportError("anthropic package is required for Anthropic provider")
        # Remove AUTH_TOKEN if custom base_url is set
        import os
        if base_url:
            os.environ.pop("ANTHROPIC_AUTH_TOKEN", None)
        self._client = Anthropic(base_url=base_url, api_key=api_key)

    def chat(self, *, model: str, system: str, messages: list,
             tools: list, max_tokens: int) -> LLMResponse:
        # Convert internal tools format to Anthropic SDK format
        anthropic_tools = []
        for t in tools:
            anthropic_tools.append({
                "name": t["name"],
                "description": t.get("description", ""),
                "input_schema": t.get("input_schema", {}),
            })

        response = self._client.messages.create(
            model=model,
            system=system,
            messages=messages,
            tools=anthropic_tools,
            max_tokens=max_tokens,
        )

        # Build canonical content blocks from Anthropic response
        stop_reason = response.stop_reason
        if stop_reason == "tool_use":
            stop_reason = "tool_use"
        elif stop_reason == "max_tokens":
            stop_reason = "max_tokens"
        elif stop_reason == "end_turn":
            stop_reason = "end_turn"

        return LLMResponse(
            content=list(response.content),
            stop_reason=stop_reason,
        )
