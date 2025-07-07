"""context package — prompt assembly, memory, and context compaction."""
from .prompt import assemble_system_prompt
from .compaction import (
    estimate_size, prepare_context, compact_history, reactive_compact,
    tool_result_budget, snip_compact, micro_compact, write_transcript,
)
from .memory import update_context
