"""Subagent — synchronous, limited-scope agent spawned by the main loop."""

from providers import get_provider
from hooks import trigger_hooks
from utils.format import extract_text, has_tool_use

# Subagent tools are a minimal safe subset
SUB_SYSTEM_PROMPT = "You are a coding subagent. Complete the task, then return a concise final summary. Do not spawn more agents."

SUB_TOOL_DEFS = [
    {"name": "bash", "description": "Run a shell command.",
     "input_schema": {"type": "object",
                      "properties": {"command": {"type": "string"}},
                      "required": ["command"]}},
    {"name": "read_file", "description": "Read file contents.",
     "input_schema": {"type": "object",
                      "properties": {"path": {"type": "string"},
                                     "limit": {"type": "integer"},
                                     "offset": {"type": "integer"}},
                      "required": ["path"]}},
    {"name": "write_file", "description": "Write content to a file.",
     "input_schema": {"type": "object",
                      "properties": {"path": {"type": "string"},
                                     "content": {"type": "string"}},
                      "required": ["path", "content"]}},
    {"name": "edit_file", "description": "Replace exact text in a file once.",
     "input_schema": {"type": "object",
                      "properties": {"path": {"type": "string"},
                                     "old_text": {"type": "string"},
                                     "new_text": {"type": "string"}},
                      "required": ["path", "old_text", "new_text"]}},
    {"name": "glob", "description": "Find files matching a glob pattern.",
     "input_schema": {"type": "object",
                      "properties": {"pattern": {"type": "string"}},
                      "required": ["pattern"]}},
]

SUB_HANDLERS = {}

def _init_sub_handlers():
    """Lazy-init subagent handlers to avoid import cycles."""
    if SUB_HANDLERS:
        return
    from tools.bash_tools import run_bash
    from tools.file_tools import run_read, run_write, run_edit, run_glob
    SUB_HANDLERS["bash"] = run_bash
    SUB_HANDLERS["read_file"] = run_read
    SUB_HANDLERS["write_file"] = run_write
    SUB_HANDLERS["edit_file"] = run_edit
    SUB_HANDLERS["glob"] = run_glob


def call_tool_handler(handler, args: dict, name: str) -> str:
    if not handler:
        return f"Unknown: {name}"
    try:
        return handler(**(args or {}))
    except TypeError as e:
        return f"Error: {e}"


def spawn_subagent(description: str) -> str:
    """Launch a synchronous subagent. Returns its final text summary."""
    _init_sub_handlers()
    provider = get_provider()

    messages = [{"role": "user", "content": description}]
    for _ in range(30):
        response = provider.chat(
            model=provider.default_model,
            system=SUB_SYSTEM_PROMPT,
            messages=messages,
            tools=SUB_TOOL_DEFS,
            max_tokens=8000)
        messages.append({"role": "assistant", "content": response.content})
        if not has_tool_use(response.content):
            break
        results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            blocked = trigger_hooks("PreToolUse", block)
            if blocked:
                output = str(blocked)
            else:
                handler = SUB_HANDLERS.get(block.name)
                output = call_tool_handler(handler, block.input, block.name)
                trigger_hooks("PostToolUse", block, output)
            results.append({"type": "tool_result",
                            "tool_use_id": block.id,
                            "content": str(output)})
        messages.append({"role": "user", "content": results})

    for msg in reversed(messages):
        if msg["role"] == "assistant":
            text = extract_text(msg["content"])
            if text:
                return text
    return "Subagent finished without a text summary."
