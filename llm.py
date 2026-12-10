"""Optional Claude polish layer.

Claude only rewrites wording. It receives the deterministic draft plus the facts it may use, and its
output is accepted only if it passes validation (no new numbers, no taboo words, no URLs, CTA kept,
salutation kept). Any failure -> the deterministic draft is used. Results are cached per input hash so
identical inputs give identical output within a process (current Claude models reject `temperature`,
so determinism comes from the cache + fallback rather than sampling settings).
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
from typing import Optional

import config
from validators import URL_RE, numbers_in

log = logging.getLogger("vera.llm")

_cache: dict[str, Optional[str]] = {}
_cache_lock = threading.Lock()
_client = None

SYSTEM = """You polish WhatsApp messages written by Vera, magicpin's merchant assistant.
Rewrite the DRAFT so it reads like a sharp, warm human colleague wrote it. Hard rules:
- Keep every fact, number, name, date and price exactly as in the DRAFT. Add NO new numbers, names, offers, research or claims.
- Keep the opening salutation/greeting and keep the final call-to-action (same reply keyword: YES / CONFIRM / 1 / 2).
- One call-to-action only, and it stays the last sentence.
- Keep the language mix of the DRAFT (English, Hindi or Hindi-English code-mix).
- No URLs. No hype words. Never use these taboo phrases: {taboos}.
- Voice for this category: {tone}.
- Same length or shorter. Single paragraph, no line breaks.
Return ONLY the rewritten message text."""


def _get_client():
    global _client
    if _client is None:
        import anthropic  # imported lazily so the bot runs without the SDK installed
        _client = anthropic.Anthropic(timeout=config.LLM_TIMEOUT_S, max_retries=1)
    return _client


def _call_claude(system: str, user: str) -> str:
    client = _get_client()
    resp = client.messages.create(
        model=config.LLM_MODEL,
        max_tokens=1024,
        system=system,
        output_config={"effort": config.LLM_EFFORT},
        messages=[{"role": "user", "content": user}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("refusal")
    return "".join(b.text for b in resp.content if b.type == "text").strip()


def accept(polished: str, draft: str, allowed_numbers: set, taboos: list, opener: str) -> list[str]:
    """Validation of the LLM rewrite. Returns problems; empty list means accept."""
    problems = []
    if not polished or len(polished) < 20:
        return ["empty"]
    if "\n" in polished.strip():
        problems.append("newline")
    if URL_RE.search(polished):
        problems.append("url")
    if len(polished) > len(draft) * 1.15 + 40:
        problems.append("too_long")
    new_nums = {n for n in numbers_in(polished) if n not in allowed_numbers and n not in numbers_in(draft)}
    if new_nums:
        problems.append(f"new_numbers:{sorted(new_nums)}")
    low = polished.lower()
    for t in taboos:
        t = (t or "").split("(")[0].strip().lower()
        if t and t in low:
            problems.append(f"taboo:{t}")
    key = opener.split(",")[0].split()[-1] if opener else ""
    if key and key.lower() not in low:
        problems.append("salutation_lost")
    for kw in ("YES", "CONFIRM"):
        if kw in draft and kw not in polished:
            problems.append(f"cta_keyword_lost:{kw}")
    return problems


def polish(draft_body: str, opener: str, category: dict, allowed_numbers: set, caller=None) -> tuple[str, str]:
    """Return (body, source) where source is 'llm' or 'deterministic:<reason>'."""
    if not config.LLM_ENABLED and caller is None:
        return draft_body, "deterministic:llm_disabled"
    voice = (category or {}).get("voice") or {}
    taboos = list(voice.get("vocab_taboo") or voice.get("taboos") or [])
    system = SYSTEM.format(taboos=", ".join(taboos) or "none", tone=voice.get("tone", "peer, practical"))
    user = json.dumps({"DRAFT": draft_body}, ensure_ascii=False)
    key = hashlib.sha256((config.LLM_MODEL + system + user).encode("utf-8")).hexdigest()
    with _cache_lock:
        if key in _cache:
            cached = _cache[key]
            return (cached, "llm:cached") if cached else (draft_body, "deterministic:cached_reject")
    try:
        out = (caller or _call_claude)(system, user)
    except Exception as exc:  # network, timeout, auth, refusal, missing SDK ...
        log.warning("llm polish failed: %s", exc)
        return draft_body, f"deterministic:llm_error:{type(exc).__name__}"
    out = (out or "").strip().strip('"').strip()
    problems = accept(out, draft_body, allowed_numbers, taboos, opener)
    with _cache_lock:
        _cache[key] = None if problems else out
    if problems:
        log.info("llm output rejected: %s", problems)
        return draft_body, "deterministic:rejected:" + ";".join(problems)
    return out, "llm"
