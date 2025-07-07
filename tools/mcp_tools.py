"""MCP tool — connect to MCP servers."""

from mcp import connect_mcp


def run_connect_mcp(name: str) -> str:
    return connect_mcp(name)
