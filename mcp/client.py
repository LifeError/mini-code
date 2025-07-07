"""MCP Client — discovers and calls tools on an MCP server.

For teaching purposes these are mock implementations. Real MCP would use
the MCP protocol over stdio/SSE, but the tool-discovery and namespacing
pattern is faithful to the real thing.
"""

from config.settings import normalize_mcp_name


class MCPClient:
    """Discover and call tools on a single MCP server."""

    def __init__(self, name: str):
        self.name = name
        self.tools: list[dict] = []
        self._handlers: dict[str, callable] = {}

    def register(self, tool_defs: list[dict],
                 handlers: dict[str, callable]):
        self.tools = tool_defs
        self._handlers = handlers

    def call_tool(self, tool_name: str, args: dict) -> str:
        handler = self._handlers.get(tool_name)
        if not handler:
            return f"MCP error: unknown tool '{tool_name}'"
        try:
            return handler(**args)
        except Exception as e:
            return f"MCP error: {e}"


# Global registry of connected MCP clients
mcp_clients: dict[str, MCPClient] = {}


def connect_mcp(name: str) -> str:
    """Connect to an MCP server by name and discover its tools."""
    from mcp.mock_servers import MOCK_SERVERS

    if name in mcp_clients:
        return f"MCP server '{name}' already connected"

    factory = MOCK_SERVERS.get(name)
    if not factory:
        available = ", ".join(MOCK_SERVERS.keys())
        return f"Unknown server '{name}'. Available: {available}"

    mcp_client = factory()
    mcp_clients[name] = mcp_client
    tool_names = [t["name"] for t in mcp_client.tools]
    print(f"  \033[31m[mcp] connected: {name} → {tool_names}\033[0m")
    return (f"Connected to MCP server '{name}'. "
            f"Discovered {len(mcp_client.tools)} tools: {', '.join(tool_names)}")


def get_mcp_tools_and_handlers() -> tuple[list[dict], dict[str, callable]]:
    """Return (tool_definitions, handler_map) for all connected MCP servers."""
    tools: list[dict] = []
    handlers: dict[str, callable] = {}

    for server_name, mcp_client in mcp_clients.items():
        safe_server = normalize_mcp_name(server_name)
        for tool_def in mcp_client.tools:
            safe_tool = normalize_mcp_name(tool_def["name"])
            prefixed = f"mcp__{safe_server}__{safe_tool}"
            tools.append({
                "name": prefixed,
                "description": tool_def.get("description", ""),
                "input_schema": tool_def.get("inputSchema", {}),
            })
            # Capture by closure to avoid late-binding issues
            handlers[prefixed] = (
                lambda *, c=mcp_client, t=tool_def["name"], **kw: c.call_tool(t, kw))

    return tools, handlers
