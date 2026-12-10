"""Run the provided judge_simulator.py WITHOUT editing it.

It only sets the simulator's documented CONFIGURATION variables from environment variables, then calls
its own main(). Scoring logic is untouched.

    export JUDGE_PROVIDER=gemini   (openai|anthropic|gemini|deepseek|groq|ollama|openrouter)
    export JUDGE_API_KEY=...      (falls back to GEMINI_API_KEY / OPENAI_API_KEY / ANTHROPIC_API_KEY)
    export JUDGE_MODEL=gemini-flash-lite-latest
    python scripts/run_simulator.py [scenario]      # all | warmup | phase2_short | auto_reply_hell | ...
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import judge_simulator as js  # noqa: E402

provider = os.environ.get("JUDGE_PROVIDER", "gemini")
key_env = {"gemini": "GEMINI_API_KEY", "openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}.get(provider, "")
js.BOT_URL = os.environ.get("BOT_URL", "http://127.0.0.1:8080")  # 127.0.0.1 avoids the Windows IPv6 localhost delay
js.LLM_PROVIDER = provider
js.LLM_API_KEY = os.environ.get("JUDGE_API_KEY") or os.environ.get(key_env, "")
js.LLM_MODEL = os.environ.get("JUDGE_MODEL", "")
js.TEST_SCENARIO = sys.argv[1] if len(sys.argv) > 1 else "all"

if __name__ == "__main__":
    js.main()
