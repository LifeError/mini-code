"""OpenAI-compatible provider — adapts DeepSeek, Qwen, Kimi, Zhipu etc.

Translates between:
  - Internal Anthropic-like message format ↔ OpenAI chat completions format
  - Internal content blocks ↔ OpenAI tool_calls / content
"""

import json
import logging
import uuid
from pathlib import Path
from typing import Any

from config.settings import is_debug
from .base import BaseProvider, LLMResponse

# Debug mode reads from config.yaml → .env → env var (see config/settings.py).
# Enable via:  debug: true   in config.yaml
#          or: MINICODE_DEBUG=1  in .env  (already supported by load_dotenv)
#          or: MINICODE_DEBUG=1  env var
# API error dumps always write to .transcripts/api_error_*.json (gitignored);
# is_debug() only controls whether a console log line is emitted.

logger = logging.getLogger("mini-code.provider")

def _dump_error_messages(oai_messages: list[dict], model: str, error: Exception):
    """Persist the failing API call payload for post-mortem debugging."""
    import time as _time

    out_dir = Path(__file__).parent.parent / ".transcripts"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"api_error_{int(_time.time())}.json"

    # Redact content over 500 chars to keep the dump manageable
    sanitized = []
    for m in oai_messages:
        item = dict(m)
        content = item.get("content")
        if isinstance(content, str) and len(content) > 500:
            item["content_preview"] = content[:200]
            del item["content"]
        sanitized.append(item)

    path.write_text(json.dumps({
        "error": str(error),
        "time": _time.time(),
        "model": model,
        "message_count": len(sanitized),
        "messages": sanitized,
    }, indent=2, ensure_ascii=False, default=str), encoding="utf-8")

    if is_debug():
        logger.debug("API error payload dumped to %s", path)

try:
    from openai import OpenAI
except ImportError:
    OpenAI = None


class OpenAICompatibleProvider(BaseProvider):
    """Provider for any OpenAI-compatible API (DeepSeek, Qwen, Kimi, Zhipu, etc.).

    Handles bidirectional format translation:
      Request:  internal (Anthropic-like) → OpenAI
      Response: OpenAI → internal (Anthropic-like)
    """

    def __init__(self, api_key: str, base_url: str,
                 default_model: str, fallback_model: str = ""):
        super().__init__(api_key, base_url, default_model, fallback_model)
        if OpenAI is None:
            raise ImportError("openai package is required for OpenAI-compatible providers")
        self._client = OpenAI(base_url=base_url, api_key=api_key)

    # ── Internal → OpenAI (request) ──

    def _convert_messages(self, internal_msgs: list) -> list[dict]:
        """Convert internal Anthropic-like messages to OpenAI format.

        Key rule: ONE internal message → ONE OpenAI assistant message with
        all tool_calls merged, or multiple "tool" messages (one per result).
        This avoids the OpenAI error: "assistant message with tool_calls must
        be followed by tool messages responding to each tool_call_id."
        """
        oai_msgs: list[dict] = []

        for msg in internal_msgs:
            role = msg.get("role", "user")
            content = msg.get("content", "")

            if not isinstance(content, list):
                oai_msgs.append({"role": role, "content": str(content)})
                continue

            # Collect blocks by type from this ONE message
            text_parts: list[str] = []
            tool_calls: list[dict] = []
            tool_results: list[dict] = []

            for block in content:
                bt = block.get("type", "") if isinstance(block, dict) else getattr(block, "type", None)

                if bt == "text":
                    t = block.get("text", "") if isinstance(block, dict) else getattr(block, "text", "")
                    text_parts.append(t)

                elif bt == "tool_use":
                    args = (block.get("input", {}) if isinstance(block, dict)
                            else getattr(block, "input", {}))
                    bid = (block.get("id", f"call_{uuid.uuid4().hex[:12]}") if isinstance(block, dict)
                           else getattr(block, "id", f"call_{uuid.uuid4().hex[:12]}"))
                    bname = (block.get("name", "") if isinstance(block, dict)
                             else getattr(block, "name", ""))
                    tool_calls.append({
                        "id": bid,
                        "type": "function",
                        "function": {
                            "name": bname,
                            "arguments": json.dumps(args, ensure_ascii=False),
                        },
                    })

                elif bt == "tool_result":
                    tid = (block.get("tool_use_id", "") if isinstance(block, dict)
                           else getattr(block, "tool_use_id", ""))
                    tc = (str(block.get("content", "")) if isinstance(block, dict)
                          else str(getattr(block, "content", "")))
                    tool_results.append({"role": "tool", "tool_call_id": tid, "content": tc})

            # Emit ONE assistant message (with text + all tool_calls merged)
            if role == "assistant":
                oai_msg: dict = {"role": "assistant"}
                if tool_calls:
                    oai_msg["content"] = "\n".join(text_parts) if text_parts else None
                    oai_msg["tool_calls"] = tool_calls
                else:
                    oai_msg["content"] = "\n".join(text_parts) if text_parts else ""
                oai_msgs.append(oai_msg)

            # Emit tool messages + user text
            elif role == "user":
                for tr in tool_results:
                    oai_msgs.append(tr)
                if text_parts:
                    oai_msgs.append({"role": "user", "content": "\n".join(text_parts)})

        return oai_msgs

    # ── Internal tools → OpenAI tools ──

    def _convert_tools(self, internal_tools: list) -> list[dict]:
        """Convert internal tool definitions to OpenAI function format."""
        oai_tools = []
        for t in internal_tools:
            oai_tools.append({
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t.get("description", ""),
                    "parameters": t.get("input_schema", {}),
                },
            })
        return oai_tools

    # ── OpenAI → Internal (response) ──

    @staticmethod
    def _make_block(**kwargs):
        """Convert key-value pairs to an object with attribute access.

        All the code (main.py, agents/*, hooks/*) accesses blocks via
        `block.type`, `block.name`, `block.input`, `block.id` — this tiny
        wrapper makes dict blocks compatible with that pattern so we don't
        have to change 37 call sites across the codebase.
        """
        b = type('_Block', (), {})()
        for k, v in kwargs.items():
            object.__setattr__(b, k, v)
        return b

    def _convert_response(self, openai_response) -> LLMResponse:
        """Convert an OpenAI chat completion response to internal format."""
        choice = openai_response.choices[0]
        finish_reason = choice.finish_reason or "stop"
        message = choice.message

        content_blocks: list = []

        # Text content
        if message.content:
            content_blocks.append(self._make_block(
                type="text", text=message.content))

        # Tool calls → internal tool_use blocks
        if message.tool_calls:
            for tc in message.tool_calls:
                func = tc.function
                try:
                    args = json.loads(func.arguments)
                except (json.JSONDecodeError, TypeError):
                    args = {}
                content_blocks.append(self._make_block(
                    type="tool_use",
                    id=tc.id,
                    name=func.name,
                    input=args,
                ))

        # Map finish_reason
        stop_map = {
            "stop": "end_turn",
            "tool_calls": "tool_use",
            "length": "max_tokens",
            "content_filter": "end_turn",
        }
        stop_reason = stop_map.get(finish_reason, "end_turn")

        return LLMResponse(
            content=content_blocks,
            stop_reason=stop_reason,
        )

    # ── Public API ──

    def chat(self, *, model: str, system: str, messages: list,
             tools: list, max_tokens: int) -> LLMResponse:
        oai_messages: list[dict] = []

        # System prompt
        if system:
            oai_messages.append({"role": "system", "content": system})

        oai_messages.extend(self._convert_messages(messages))
        oai_tools = self._convert_tools(tools)

        try:
            response = self._client.chat.completions.create(
                model=model,
                messages=oai_messages,
                tools=oai_tools or None,
                max_tokens=max_tokens,
            )
        except Exception as e:
            _dump_error_messages(oai_messages, model, e)
            if is_debug():
                logger.exception("API call failed — see .transcripts/api_error_*.json")
            raise

        return self._convert_response(response)
