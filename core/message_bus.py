"""MessageBus — append-only JSONL mailboxes for inter-agent communication.

Each agent gets a .mailboxes/<name>.jsonl file. Messages are consumed
(destroyed on read) so the protocol is fire-and-forget per recipient.
"""

import json
import time
from pathlib import Path

from config.settings import MAILBOX_DIR
from utils.terminal import terminal_print


class MessageBus:
    """Append-only JSONL mailbox for agent-to-agent communication."""

    def send(self, from_agent: str, to_agent: str, content: str,
             msg_type: str = "message", metadata: dict | None = None):
        msg = {"from": from_agent, "to": to_agent,
               "content": content, "type": msg_type,
               "ts": time.time(), "metadata": metadata or {}}
        inbox = MAILBOX_DIR / f"{to_agent}.jsonl"
        with open(inbox, "a", encoding="utf-8") as f:
            f.write(json.dumps(msg) + "\n")
        terminal_print(f"  \033[33m[bus] {from_agent} → {to_agent}: "
                       f"({msg_type}) {content[:50]}\033[0m")

    def read_inbox(self, agent: str) -> list[dict]:
        """Read and clear an agent's inbox. Returns list of messages."""
        inbox = MAILBOX_DIR / f"{agent}.jsonl"
        if not inbox.exists():
            return []
        msgs = [json.loads(line) for line in inbox.read_text(encoding="utf-8").splitlines()
                if line.strip()]
        inbox.unlink()
        return msgs


# Singleton instance
BUS = MessageBus()
