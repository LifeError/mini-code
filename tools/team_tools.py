"""Team tools — spawn_teammate, send_message, check_inbox."""

from core.message_bus import BUS


def run_spawn_teammate(name: str, role: str, prompt: str) -> str:
    # Lazy import to break circular dependency with agents.teammate -> tools
    from agents.teammate import spawn_teammate_thread
    return spawn_teammate_thread(name, role, prompt)


def run_send_message(to: str, content: str) -> str:
    BUS.send("lead", to, content)
    return f"Sent to {to}"


def run_check_inbox() -> str:
    from tools.protocol_tools import consume_lead_inbox
    msgs = consume_lead_inbox(route_protocol=True)
    if not msgs:
        return "(inbox empty)"
    lines = []
    for m in msgs:
        meta = m.get("metadata", {})
        req_id = meta.get("request_id", "")
        tag = f" [{m['type']} req:{req_id}]" if req_id else f" [{m['type']}]"
        lines.append(f"  [{m['from']}]{tag} {m['content'][:200]}")
    return "\n".join(lines)
