"""Context memory — injects persistent memory into the conversation context."""

from config.settings import MEMORY_INDEX, WORKDIR


def update_context(context: dict, messages: list) -> dict:
    """Refresh context dict with current memory and active state info."""
    memories = ""
    if MEMORY_INDEX.exists():
        memories = MEMORY_INDEX.read_text(encoding="utf-8")[:2000]
    from mcp import mcp_clients
    from agents.teammate import active_teammates  # deferred import to avoid cycle
    return {
        "memories": memories,
        "connected_mcp": list(mcp_clients.keys()),
        "active_teammates": list(active_teammates.keys()),
    }
