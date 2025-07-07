"""Project-wide constants, paths, and config loading."""

import os
import re
import yaml
from pathlib import Path

# ── Paths ──
WORKDIR = Path.cwd()
SKILLS_DIR = WORKDIR / ".skills"
TRANSCRIPT_DIR = WORKDIR / ".transcripts"
TOOL_RESULTS_DIR = WORKDIR / ".task_outputs" / "tool-results"
TASKS_DIR = WORKDIR / ".tasks"
MEMORY_DIR = WORKDIR / ".memory"
MEMORY_INDEX = MEMORY_DIR / "MEMORY.md"
WORKTREES_DIR = WORKDIR / ".worktrees"
MAILBOX_DIR = WORKDIR / ".mailboxes"
DURABLE_PATH = WORKDIR / ".scheduled_tasks.json"

# Ensure base directories exist
TASKS_DIR.mkdir(exist_ok=True)
WORKTREES_DIR.mkdir(exist_ok=True)
MAILBOX_DIR.mkdir(exist_ok=True)

# ── LLM defaults ──
DEFAULT_MAX_TOKENS = 8000
ESCALATED_MAX_TOKENS = 16000
MAX_RETRIES = 3
MAX_CONSECUTIVE_529 = 2
MAX_RECOVERY_RETRIES = 2
BASE_DELAY_MS = 500

# ── Context ──
CONTEXT_LIMIT = 50000
KEEP_RECENT_TOOL_RESULTS = 3
PERSIST_THRESHOLD = 30000
CONTINUATION_PROMPT = "Continue from the previous response. Do not repeat completed work."

# ── Autonomous agents ──
IDLE_POLL_INTERVAL = 5
IDLE_TIMEOUT = 60

# ── Permission / safety ──
DENY_LIST = ["rm -rf /", "sudo", "shutdown", "reboot", "mkfs", "dd if="]
DESTRUCTIVE = ["rm ", "> /etc/", "chmod 777"]

# ── Worktree name validation ──
VALID_WT_NAME = re.compile(r'^[A-Za-z0-9._-]{1,64}$')

# ── MCP name normalization ──
_DISALLOWED_CHARS = re.compile(r'[^a-zA-Z0-9_-]')


def normalize_mcp_name(name: str) -> str:
    """Replace non [a-zA-Z0-9_-] with underscore."""
    return _DISALLOWED_CHARS.sub('_', name)


# ── Provider config ──

_PROVIDER_CONFIG = None


def load_provider_config() -> dict:
    """Load provider configuration from config.yaml with env fallback.

    Returns a dict with keys:
      - provider_type: "anthropic" or "openai_compatible"
      - base_url: str
      - api_key: str
      - default_model: str
      - fallback_model: str | None
    """
    global _PROVIDER_CONFIG
    if _PROVIDER_CONFIG is not None:
        return _PROVIDER_CONFIG

    config_path = WORKDIR / "config.yaml"

    if not config_path.exists():
        # Fallback to legacy env-variable mode (Anthropic)
        api_key = os.getenv("ANTHROPIC_API_KEY", "")
        base_url = os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com")
        model = os.getenv("MODEL_ID", "claude-sonnet-4-5")
        fallback = os.getenv("FALLBACK_MODEL_ID")
        _PROVIDER_CONFIG = {
            "provider_type": "anthropic",
            "base_url": base_url,
            "api_key": api_key,
            "default_model": model,
            "fallback_model": fallback,
        }
        return _PROVIDER_CONFIG

    with open(config_path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}

    active = cfg.get("active_provider", "anthropic")
    providers = cfg.get("providers", {})

    if active not in providers:
        raise ValueError(
            f"Active provider '{active}' not found in config.yaml providers. "
            f"Available: {', '.join(providers.keys())}")

    prov = providers[active]
    # api_key 优先级: 直接写 api_key > 环境变量 api_key_env > 空
    api_key = prov.get("api_key", "")
    if not api_key:
        api_key_env = prov.get("api_key_env", "")
        if api_key_env:
            api_key = os.getenv(api_key_env, "")

    default_model = cfg.get("default_model") or prov.get("default_model", "")
    fallback = cfg.get("fallback_model") or prov.get("fallback_model")

    _PROVIDER_CONFIG = {
        "provider_type": prov.get("type", "openai_compatible"),
        "base_url": prov.get("base_url", ""),
        "api_key": api_key,
        "default_model": default_model,
        "fallback_model": fallback or default_model,
    }
    return _PROVIDER_CONFIG


# ── Debug mode ──
# Priority: config.yaml debug field > MINICODE_DEBUG env var > default False
# Usage:
#   import os; os.environ["MINICODE_DEBUG"] = "1"  (hard)
#   echo MINICODE_DEBUG=1 >> .env                  (persistent, already supported)
#   config.yaml: debug: true                       (persistent, single config file)

_DEBUG_CACHED: bool | None = None


def is_debug() -> bool:
    """Return True if debug mode is enabled via config.yaml or MINICODE_DEBUG env."""
    global _DEBUG_CACHED
    if _DEBUG_CACHED is not None:
        return _DEBUG_CACHED

    # 1.  config.yaml
    config_path = WORKDIR / "config.yaml"
    if config_path.exists():
        try:
            with open(config_path, encoding="utf-8") as f:
                from_config = yaml.safe_load(f) or {}
            if from_config.get("debug"):
                _DEBUG_CACHED = True
                return True
        except Exception:
            pass

    # 2.  .env / env var (dotenv already loaded in main.py)
    if os.getenv("MINICODE_DEBUG", "").strip().lower() in ("1", "true", "yes"):
        _DEBUG_CACHED = True
        return True

    _DEBUG_CACHED = False
    return False
