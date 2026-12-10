"""Vera — magicpin merchant engagement bot.

Two entry points:
  * `compose(category, merchant, trigger, customer=None)` — the challenge's composition contract
    (challenge-brief.md §7.1). Pure, deterministic for identical inputs, returns the 5 required keys.
  * `app` — the FastAPI server implementing the HTTP contract (challenge-testing-brief.md §2):
        uvicorn bot:app --host 0.0.0.0 --port 8080
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

import llm
from composer import Ctx, draft_for, suppression_key
from validators import context_numbers, validate_output


def compose_full(category: dict, merchant: dict, trigger: dict, customer: Optional[dict] = None,
                 now: Optional[datetime] = None, use_llm: Optional[bool] = None) -> dict:
    """Compose a message and return the contract fields plus template + diagnostics."""
    ctx = Ctx(category, merchant, trigger, customer, now)
    draft, meta = draft_for(ctx)
    body = draft.body()
    allowed = context_numbers(category, merchant, trigger, customer, extra=ctx.derived)
    source = "deterministic"
    if use_llm is not False:
        body, source = llm.polish(body, draft.opener, category, allowed)
    rationale = draft.rationale
    if meta.get("consent"):
        rationale += f" [consent: {meta['consent']}]"
    msg = {
        "body": body,
        "cta": draft.cta,
        "send_as": draft.send_as,
        "suppression_key": suppression_key(trigger),
        "rationale": rationale,
    }
    taboos = ((category or {}).get("voice") or {}).get("vocab_taboo") or []
    problems = validate_output(msg, taboos)
    if problems and source.startswith("llm"):
        # Never ship a failing LLM rewrite; fall back to the deterministic draft.
        msg["body"] = draft.body()
        source = "deterministic:post_validation"
        problems = validate_output(msg, taboos)
    return {**msg, "template_name": draft.template, "template_params": draft.params(),
            "_meta": {**meta, "source": source, "problems": problems, "levers": draft.levers,
                      "derived_numbers": sorted(ctx.derived)}}


def compose(category: dict, merchant: dict, trigger: dict, customer: Optional[dict] = None) -> dict:
    """Challenge contract: returns {body, cta, send_as, suppression_key, rationale}."""
    full = compose_full(category, merchant, trigger, customer)
    return {k: full[k] for k in ("body", "cta", "send_as", "suppression_key", "rationale")}


def __getattr__(name: str):
    # Lazy import so `import bot; bot.compose(...)` works without FastAPI installed.
    if name == "app":
        from app import app as _app
        return _app
    raise AttributeError(name)
