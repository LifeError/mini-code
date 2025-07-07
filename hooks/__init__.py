"""Hooks system — event-driven plugin architecture.

Events: UserPromptSubmit, PreToolUse, PostToolUse, Stop.
Hooks return a non-None value to block/filter a tool call, or None to pass through.
"""

HOOKS = {"UserPromptSubmit": [], "PreToolUse": [],
         "PostToolUse": [], "Stop": []}


def register_hook(event: str, callback):
    """Register a hook callback for a specific event."""
    if event not in HOOKS:
        raise ValueError(f"Unknown hook event: {event}. Valid: {list(HOOKS.keys())}")
    HOOKS[event].append(callback)


def trigger_hooks(event: str, *args):
    """Trigger all hooks for an event. First non-None return blocks execution."""
    for callback in HOOKS[event]:
        result = callback(*args)
        if result is not None:
            return result
    return None
