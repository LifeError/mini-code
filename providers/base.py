"""Provider abstraction — adapts different LLM APIs to a single internal interface.

Internal canonical format (Anthropic-like):
  Messages: [{"role": "user"|"assistant", "content": [content_blocks]}]
  Content blocks: {"type": "text", "text": "..."}
                  {"type": "tool_use", "id": "...", "name": "...", "input": {...}}
                  {"type": "tool_result", "tool_use_id": "...", "content": "..."}
  Response: {"type": "text", "text": "..."}
            {"type": "tool_use", "id": "...", "name": "...", "input": {...}}
  stop_reason: "end_turn" | "max_tokens" | "tool_use"
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class LLMResponse:
    """Normalised response from any provider."""
    content: list[dict]      # Canonical content blocks
    stop_reason: str         # "end_turn" | "max_tokens" | "tool_use" | "stop"


class BaseProvider(ABC):
    """Abstract LLM provider. Subclasses adapt specific APIs."""

    def __init__(self, api_key: str, base_url: str,
                 default_model: str, fallback_model: str = ""):
        self.api_key = api_key
        self.base_url = base_url
        self.default_model = default_model
        self.fallback_model = fallback_model or default_model

    @abstractmethod
    def chat(self, *, model: str, system: str, messages: list,
             tools: list, max_tokens: int) -> LLMResponse:
        """Send a chat completion request. Returns normalised LLMResponse."""
        ...
