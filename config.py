"""Runtime configuration. Everything comes from environment variables; no secrets in code."""
from __future__ import annotations

import os


def _flag(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


# LLM polish layer (Claude). Off unless explicitly enabled or an API key is present.
LLM_ENABLED: bool = _flag("VERA_USE_LLM", default=bool(os.environ.get("ANTHROPIC_API_KEY")))
LLM_MODEL: str = os.environ.get("VERA_MODEL", "claude-opus-5-5")
LLM_EFFORT: str = os.environ.get("VERA_LLM_EFFORT", "low")
LLM_TIMEOUT_S: float = float(os.environ.get("VERA_LLM_TIMEOUT_S", "12"))

# /v1/tick must answer well inside the judge's 30s budget (the local simulator waits only 15s).
TICK_BUDGET_S: float = float(os.environ.get("VERA_TICK_BUDGET_S", "10"))
MAX_ACTIONS_PER_TICK: int = 20

# WhatsApp session window.
SESSION_WINDOW_S: int = 24 * 3600

# Bot identity for /v1/metadata.
TEAM_NAME: str = os.environ.get("VERA_TEAM_NAME", "Vera Rebuild")
TEAM_MEMBERS: list[str] = [m.strip() for m in os.environ.get("VERA_TEAM_MEMBERS", "Participant").split(",") if m.strip()]
CONTACT_EMAIL: str = os.environ.get("VERA_CONTACT_EMAIL", "team@example.com")
BOT_VERSION: str = "1.0.0"
SUBMITTED_AT: str = os.environ.get("VERA_SUBMITTED_AT", "2026-12-10T00:00:00Z")
