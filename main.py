#!/usr/bin/env python3
"""
mini-code — A compact AI coding agent inspired by Claude Code.

Architecture:
  main.py          CLI REPL + agent orchestration loop (thin layer)
  config/          Constants, paths, provider config loading
  providers/       LLM provider abstraction (Anthropic, OpenAI-compatible)
  core/            Task CRUD, worktrees, message bus
  tools/           Tool definitions + handlers (bash, files, skills, cron, team, …)
  hooks/           Event hooks: permission, logging, output monitoring
  context/         Prompt assembly, memory, context compaction
  agents/          Subagent, teammate threads, autonomous polling
  cron/            5-field cron expression parser and scheduler
  mcp/             MCP client framework + mock servers
  recovery/        Retry logic, model fallback, error recovery

Run:      python main.py
Setup:    pip install -r requirements.txt
          cp config.yaml.example config.yaml   # edit active_provider
"""

import os
import sys
import threading
import time
from pathlib import Path

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from dotenv import load_dotenv
load_dotenv(override=True)

# ── Provider (model factory) ──
from providers import get_provider, get_model, get_fallback_model

# ── Config ──
from config.settings import (
    DEFAULT_MAX_TOKENS, ESCALATED_MAX_TOKENS,
    MAX_RETRIES, MAX_CONSECUTIVE_529, MAX_RECOVERY_RETRIES,
    CONTEXT_LIMIT, CONTINUATION_PROMPT, WORKDIR,
)

# ── Tools ──
from tools import (
    BUILTIN_HANDLERS, assemble_tool_pool,
    call_tool_handler, should_run_background,
    start_background_task, collect_background_results,
    run_todo_write,
)
from tools.skill_tools import scan_skills

# ── Context ──
from context.prompt import assemble_system_prompt
from context.memory import update_context
from context.compaction import (
    prepare_context, compact_history, reactive_compact, estimate_size,
)

# ── Agents ──
from agents.subagent import spawn_subagent

# ── Hooks ──
from hooks import register_hook, trigger_hooks
from hooks.builtins import (
    permission_hook, log_hook, large_output_hook,
    user_prompt_hook, stop_hook,
)

# ── Cron ──
from cron.scheduler import consume_cron_queue

# ── Recovery ──
from recovery.retry import RecoveryState, with_retry, is_prompt_too_long_error

# ── Protocol ──
from tools.protocol_tools import consume_lead_inbox

# ── Terminal ──
from utils.terminal import terminal_print, CLI_ACTIVE

# ── Constants ──
PROMPT = "\033[36m >> \033[0m"

# ── Register built-in hooks ──
register_hook("UserPromptSubmit", user_prompt_hook)
register_hook("PreToolUse", permission_hook)
register_hook("PreToolUse", log_hook)
register_hook("PostToolUse", large_output_hook)
register_hook("Stop", stop_hook)

# Re-scan skills (skills may have been added since import)
scan_skills()

# ── Global state ──
rounds_since_todo = 0
agent_lock = threading.Lock()


# ── Helpers ──

def build_user_content(results: list[dict]) -> list[dict]:
    """Merge tool results and background task notifications into user content."""
    content = list(results)
    for note in collect_background_results():
        content.append({"type": "text", "text": note})
    return content


def inject_background_notifications(messages: list):
    """Append any ready background task notifications to messages."""
    notes = collect_background_results()
    if notes:
        messages.append({"role": "user", "content": [
            {"type": "text", "text": note} for note in notes]})


def call_llm(messages: list, context: dict, tools: list,
             state: RecoveryState, max_tokens: int):
    """Wrapper around provider.chat with retry logic."""
    system = assemble_system_prompt(context)
    provider = get_provider()
    return with_retry(
        lambda: provider.chat(
            model=state.current_model,
            system=system,
            messages=messages,
            tools=tools,
            max_tokens=max_tokens),
        state,
        max_retries=MAX_RETRIES,
        max_consecutive_529=MAX_CONSECUTIVE_529)


# ── Agent Loop ──

def agent_loop(messages: list, context: dict):
    """Main orchestration loop: inject work, call LLM, execute tools, repeat."""
    global rounds_since_todo
    tools, handlers = assemble_tool_pool()
    state = RecoveryState()
    max_tokens = DEFAULT_MAX_TOKENS

    while True:
        # Inject scheduled cron prompts
        fired = consume_cron_queue()
        for job in fired:
            messages.append({"role": "user",
                             "content": f"[Scheduled] {job.prompt}"})
            print(f"  \033[35m[cron inject] {job.prompt[:60]}\033[0m")

        # Inject background task results
        inject_background_notifications(messages)

        # Periodic todo reminder
        if rounds_since_todo >= 3:
            messages.append({"role": "user",
                             "content": "<reminder>Update your todos.</reminder>"})
            rounds_since_todo = 0

        # Context budget management
        prepare_context(messages)
        context = update_context(context, messages)
        tools, handlers = assemble_tool_pool()

        # ── LLM call with error recovery ──
        try:
            response = call_llm(messages, context, tools, state, max_tokens)
        except Exception as e:
            if is_prompt_too_long_error(e) and not state.has_attempted_reactive_compact:
                messages[:] = reactive_compact(messages)
                state.has_attempted_reactive_compact = True
                continue
            messages.append({"role": "assistant", "content": [
                {"type": "text", "text": f"[Error] {type(e).__name__}: {e}"}]})
            return

        # Handle max_tokens escalation
        if response.stop_reason == "max_tokens":
            if not state.has_escalated:
                max_tokens = ESCALATED_MAX_TOKENS
                state.has_escalated = True
                print(f"  \033[33m[max_tokens] retry with {max_tokens}\033[0m")
                continue
            messages.append({"role": "assistant", "content": response.content})
            if state.recovery_count < MAX_RECOVERY_RETRIES:
                messages.append({"role": "user", "content": CONTINUATION_PROMPT})
                state.recovery_count += 1
                continue
            return

        # Reset state after successful call
        max_tokens = DEFAULT_MAX_TOKENS
        state.has_escalated = False
        messages.append({"role": "assistant", "content": response.content})

        # No tool calls → done
        from utils.format import has_tool_use
        if not has_tool_use(response.content):
            trigger_hooks("Stop", messages)
            return

        # ── Execute tool calls ──
        results = []
        compacted_now = False
        for block in response.content:
            if block.type != "tool_use":
                continue
            print(f"\033[36m> {block.name}\033[0m")

            # Special: compact tool
            if block.name == "compact":
                messages[:] = compact_history(messages)
                messages.append({"role": "user",
                                 "content": "[Compacted. Continue with summarized context.]"})
                compacted_now = True
                break

            # Permission check
            blocked = trigger_hooks("PreToolUse", block)
            if blocked:
                results.append({"type": "tool_result",
                                "tool_use_id": block.id,
                                "content": str(blocked)})
                continue

            # Background execution for slow ops
            if should_run_background(block.name, block.input):
                bg_id = start_background_task(block, handlers)
                output = (f"[Background task {bg_id} started] "
                          "Result will arrive as a task_notification.")
                results.append({"type": "tool_result",
                                "tool_use_id": block.id,
                                "content": output})
                continue

            # Normal tool execution
            handler = handlers.get(block.name)
            output = call_tool_handler(handler, block.input, block.name)
            trigger_hooks("PostToolUse", block, output)
            print(str(output)[:300])

            if block.name == "todo_write":
                rounds_since_todo = 0
            else:
                rounds_since_todo += 1

            results.append({"type": "tool_result",
                            "tool_use_id": block.id, "content": output})

        if compacted_now:
            continue

        messages.append({"role": "user", "content": build_user_content(results)})


# ── Helpers ──

def print_turn_assistants(messages: list, turn_start: int):
    """Print assistant text from messages since turn_start."""
    from utils.format import block_type
    for msg in messages[turn_start:]:
        if msg.get("role") != "assistant":
            continue
        for block in msg.get("content", []):
            if block_type(block) == "text":
                terminal_print(block["text"] if isinstance(block, dict) else block.text)


def cron_autorun_loop(history: list, context: dict):
    """Background thread: check for fired cron jobs and run agent_loop."""
    while True:
        time.sleep(1)
        fired = consume_cron_queue()
        if not fired:
            continue
        with agent_lock:
            turn_start = len(history)
            for job in fired:
                history.append({"role": "user",
                                "content": f"[Scheduled] {job.prompt}"})
                terminal_print(f"  \033[35m[cron auto] {job.prompt[:60]}\033[0m")
            agent_loop(history, context)
            context.update(update_context(context, history))
            print_turn_assistants(history, turn_start)


# ── CLI Entry Point ──

if __name__ == "__main__":
    CLI_ACTIVE = True
    print("mini-code: lightweight AI coding agent")
    provider = get_provider()
    print(f"  provider: {provider.__class__.__name__}")
    print(f"  model:    {provider.default_model}")
    print("Enter a question, press Enter to send. Type q to quit.\n")

    history = []
    context = update_context({}, [])

    # Start cron autorun in background
    threading.Thread(target=cron_autorun_loop,
                     args=(history, context), daemon=True).start()

    while True:
        try:
            query = input(PROMPT)
        except (EOFError, KeyboardInterrupt):
            break
        if query.strip().lower() in ("q", "exit", ""):
            break
        trigger_hooks("UserPromptSubmit", query)
        turn_start = len(history)
        history.append({"role": "user", "content": query})
        with agent_lock:
            agent_loop(history, context)
            context = update_context(context, history)
            print_turn_assistants(history, turn_start)

        # Process any protocol messages (plan approvals, shutdowns, etc.)
        inbox = consume_lead_inbox(route_protocol=True)
        if inbox:
            def inbox_label(msg):
                req_id = msg.get("metadata", {}).get("request_id", "")
                suffix = f" req:{req_id}" if req_id else ""
                return f"{msg.get('type', 'message')}{suffix}"

            inbox_text = "\n".join(
                f"From {m['from']} [{inbox_label(m)}]: "
                f"{m['content'][:200]}" for m in inbox)
            history.append({"role": "user",
                            "content": f"[Inbox]\n{inbox_text}"})
        print()
