"""Error recovery — retry logic, model fallback, prompt-too-long handling."""

import random
import time
from dataclasses import dataclass, field

from providers import get_provider, get_model, get_fallback_model


@dataclass
class RecoveryState:
    """Per-turn state for error recovery during LLM calls."""
    has_escalated: bool = False
    recovery_count: int = 0
    consecutive_529: int = 0
    has_attempted_reactive_compact: bool = False
    current_model: str = field(default_factory=get_model)


def retry_delay(attempt: int, base_delay_ms: int = 500) -> float:
    base = min(base_delay_ms * (2 ** attempt), 32000) / 1000
    return base + random.uniform(0, base * 0.25)


def with_retry(fn, state: RecoveryState, max_retries: int = 3, max_consecutive_529: int = 2):
    """Retry wrapper with exponential backoff and model fallback on 529."""
    fallback_model = get_fallback_model()

    for attempt in range(max_retries):
        try:
            result = fn()
            state.consecutive_529 = 0
            return result
        except Exception as e:
            name = type(e).__name__.lower()
            msg = str(e).lower()
            if "ratelimit" in name or "429" in msg:
                delay = retry_delay(attempt)
                print(f"  \033[33m[429] retry {attempt + 1}/{max_retries} "
                      f"after {delay:.1f}s\033[0m")
                time.sleep(delay)
                continue
            if "overloaded" in name or "529" in msg or "overloaded" in msg:
                state.consecutive_529 += 1
                if state.consecutive_529 >= max_consecutive_529 and fallback_model:
                    state.current_model = fallback_model
                    state.consecutive_529 = 0
                    print(f"  \033[31m[529] switching to {fallback_model}\033[0m")
                delay = retry_delay(attempt)
                print(f"  \033[33m[529] retry {attempt + 1}/{max_retries} "
                      f"after {delay:.1f}s\033[0m")
                time.sleep(delay)
                continue
            raise
    raise RuntimeError(f"Max retries ({max_retries}) exceeded")


def is_prompt_too_long_error(e: Exception) -> bool:
    msg = str(e).lower()
    return (("prompt" in msg and "long" in msg)
            or "context_length_exceeded" in msg
            or "max_context_window" in msg)
