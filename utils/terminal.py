"""Thread-safe terminal output that preserves the CLI input line."""

import threading
import os

CLI_ACTIVE = False


def _get_readline():
    """Try to import readline, return module or None."""
    try:
        import readline
        readline.parse_and_bind('set bind-tty-special-chars off')
        return readline
    except ImportError:
        return None


_READLINE = _get_readline()


def terminal_print(text: str):
    """Print to terminal, preserving any in-progress readline input line."""
    if threading.current_thread() is threading.main_thread() or not CLI_ACTIVE:
        print(text)
        return
    line = ""
    if _READLINE:
        try:
            line = _READLINE.get_line_buffer()
        except Exception:
            line = ""
    PROMPT = "\033[36ms20 >> \033[0m"
    print(f"\r\033[K{text}")
    print(PROMPT + line, end="", flush=True)
