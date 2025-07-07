"""Provider factory — creates the right provider from config."""

import os
from dotenv import load_dotenv

from .base import BaseProvider
from .anthropic import AnthropicProvider
from .openai_compatible import OpenAICompatibleProvider

load_dotenv(override=True)


def create_provider() -> BaseProvider:
    """Create a provider instance based on config.yaml or environment.

    Priority: config.yaml > environment variables (legacy fallback).

    Returns a BaseProvider ready for use.
    """
    from config.settings import load_provider_config

    cfg = load_provider_config()
    provider_type = cfg["provider_type"]

    if provider_type == "anthropic":
        return AnthropicProvider(
            api_key=cfg["api_key"],
            base_url=cfg["base_url"],
            default_model=cfg["default_model"],
            fallback_model=cfg.get("fallback_model", ""),
        )

    elif provider_type == "openai_compatible":
        return OpenAICompatibleProvider(
            api_key=cfg["api_key"],
            base_url=cfg["base_url"],
            default_model=cfg["default_model"],
            fallback_model=cfg.get("fallback_model", ""),
        )

    else:
        raise ValueError(f"Unknown provider type: {provider_type}")


# Singleton provider instance
_provider: BaseProvider | None = None


def get_provider() -> BaseProvider:
    """Get or create the singleton provider instance."""
    global _provider
    if _provider is None:
        _provider = create_provider()
    return _provider


def get_model() -> str:
    """Get the active default model name."""
    from config.settings import load_provider_config
    return load_provider_config()["default_model"]


def get_fallback_model() -> str:
    """Get the fallback model name."""
    from config.settings import load_provider_config
    return load_provider_config().get("fallback_model", "")
