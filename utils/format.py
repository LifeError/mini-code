"""Message / content-block format helpers.

These work with the internal Anthropic-like content-block format used
throughout the codebase. Provider adapters produce/consume this format
so the rest of the project stays unchanged.
"""


def block_type(block) -> str | None:
    """Return the type string of a content block (dict or object)."""
    if isinstance(block, dict):
        return block.get("type")
    return getattr(block, "type", None)


def extract_text(content) -> str:
    """Extract all text from a response content list."""
    if not isinstance(content, list):
        return str(content)
    return "\n".join(
        getattr(block, "text", "")
        for block in content
        if getattr(block, "type", None) == "text"
    ).strip()


def has_tool_use(content) -> bool:
    """Return True if any block in content is a tool_use block."""
    return any(getattr(block, "type", None) == "tool_use"
               for block in (content or []))


def message_has_tool_use(message: dict) -> bool:
    """Return True if an assistant message contains tool_use blocks."""
    if message.get("role") != "assistant":
        return False
    content = message.get("content")
    if not isinstance(content, list):
        return False
    return any(block_type(block) == "tool_use" for block in content)


def is_tool_result_message(message: dict) -> bool:
    """Return True if a user message contains tool_result blocks."""
    if message.get("role") != "user":
        return False
    content = message.get("content")
    if not isinstance(content, list):
        return False
    return any(isinstance(block, dict) and block.get("type") == "tool_result"
               for block in content)


def collect_tool_results(messages: list) -> list[tuple[int, int, dict]]:
    """Return list of (msg_index, block_index, block) for all tool_result blocks."""
    found = []
    for mi, msg in enumerate(messages):
        content = msg.get("content")
        if msg.get("role") != "user" or not isinstance(content, list):
            continue
        for bi, block in enumerate(content):
            if isinstance(block, dict) and block.get("type") == "tool_result":
                found.append((mi, bi, block))
    return found
