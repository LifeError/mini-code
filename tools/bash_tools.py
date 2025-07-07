"""Bash tool — shell command execution."""

import subprocess
from pathlib import Path

from config.settings import WORKDIR


def run_bash(command: str, cwd: Path | None = None,
             run_in_background: bool = False) -> str:
    """Execute a shell command. run_in_background is consumed by the dispatcher."""
    try:
        r = subprocess.run(command, shell=True, cwd=cwd or WORKDIR,
                           capture_output=True, text=True, timeout=120)
        out = (r.stdout + r.stderr).strip()
        return out[:50000] if out else "(no output)"
    except subprocess.TimeoutExpired:
        return "Error: Timeout (120s)"


def is_slow_operation(tool_name: str, tool_input: dict) -> bool:
    """Heuristic: should this bash command run in the background?"""
    if tool_name != "bash":
        return False
    command = tool_input.get("command", "").lower()
    slow_keywords = ["install", "build", "test", "deploy", "compile",
                     "docker build", "pip install", "npm install",
                     "cargo build", "pytest", "make"]
    return any(keyword in command for keyword in slow_keywords)


def should_run_background(tool_name: str, tool_input: dict) -> bool:
    if tool_name != "bash":
        return False
    return bool(tool_input.get("run_in_background")) or is_slow_operation(tool_name, tool_input)
