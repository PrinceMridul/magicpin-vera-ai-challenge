"""Input validation, context-relationship resolution, consent eligibility and output checks."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

ALLOWED_CTAS = {"open_ended", "binary_yes_no", "binary_confirm_cancel", "multi_choice_slot", "none"}
ALLOWED_SEND_AS = {"vera", "merchant_on_behalf"}
URL_RE = re.compile(r"(https?://|www\.)\S+", re.I)


# --------------------------------------------------------------------------- time
def parse_ts(value: Any) -> Optional[datetime]:
    """Parse an ISO-8601 timestamp (with 'Z', offset, or naive=UTC). Returns aware UTC datetime."""
    if not value or not isinstance(value, str):
        return None
    s = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        try:
            dt = datetime.strptime(s[:10], "%Y-%m-%d")
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def is_expired(trigger: dict, now: Optional[datetime]) -> bool:
    """Expiry is judged against the judge's simulated `now`, never the host clock."""
    if now is None:
        return False
    exp = parse_ts(trigger.get("expires_at"))
    return exp is not None and now >= exp


# ------------------------------------------------------------ push validation
def validate_push(body: Any) -> tuple[Optional[str], str]:
    """Return (reason, details) when the /v1/context body is malformed, else (None, '')."""
    if not isinstance(body, dict):
        return "invalid_body", "body must be a JSON object"
    scope = body.get("scope")
    if scope not in ("category", "merchant", "customer", "trigger"):
        return "invalid_scope", f"scope must be one of category|merchant|customer|trigger, got {scope!r}"
    cid = body.get("context_id")
    if not isinstance(cid, str) or not cid.strip():
        return "invalid_context_id", "context_id must be a non-empty string"
    version = body.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        return "invalid_version", "version must be an integer"
    if not isinstance(body.get("payload"), dict):
        return "invalid_payload", "payload must be a JSON object"
    return None, ""


# ----------------------------------------------------- relationship resolution
@dataclass
class Resolution:
    ok: bool
    reason: str = ""
    category: Optional[dict] = None
    merchant: Optional[dict] = None
    trigger: Optional[dict] = None
    customer: Optional[dict] = None
    notes: list = field(default_factory=list)


def resolve(trigger: Optional[dict], get) -> Resolution:
    """Resolve trigger -> merchant -> category (-> customer) strictly by ids.

    `get(scope, id)` returns the stored payload or None. Never guesses by name or category.
    """
    if not trigger:
        return Resolution(False, "trigger_missing")
    mid = trigger.get("merchant_id") or (trigger.get("payload") or {}).get("merchant_id")
    merchant = get("merchant", mid)
    if not merchant:
        return Resolution(False, f"merchant_missing:{mid}", trigger=trigger)
    slug = merchant.get("category_slug")
    category = get("category", slug)
    if not category:
        return Resolution(False, f"category_missing:{slug}", trigger=trigger, merchant=merchant)
    # A trigger that names a category must agree with the merchant's category.
    trig_cat = (trigger.get("payload") or {}).get("category")
    if trig_cat and trig_cat != slug:
        return Resolution(False, f"category_mismatch:{trig_cat}!={slug}", trigger=trigger, merchant=merchant)
    res = Resolution(True, category=category, merchant=merchant, trigger=trigger)
    cid = trigger.get("customer_id")
    if trigger.get("scope") == "customer" or cid:
        customer = get("customer", cid)
        if not customer:
            return Resolution(False, f"customer_missing:{cid}", category=category, merchant=merchant, trigger=trigger)
        owner = customer.get("merchant_id")
        if owner and owner != merchant.get("merchant_id") and owner != mid:
            return Resolution(False, f"customer_merchant_mismatch:{owner}!={mid}", category=category,
                              merchant=merchant, trigger=trigger)
        res.customer = customer
    return res


# ------------------------------------------------------------------- consent
# Which consent scopes cover which customer-facing trigger kinds. "reminder_opt_in" means the
# customer's preferences.reminder_opt_in flag (an explicit opt-in to reminders) also suffices.
KIND_CONSENT: dict[str, set[str]] = {
    "recall_due": {"recall_reminders", "appointment_reminders", "reminder_opt_in"},
    "appointment_tomorrow": {"appointment_reminders", "reminder_opt_in"},
    "chronic_refill_due": {"refill_reminders", "reminder_opt_in"},
    "customer_lapsed_soft": {"winback_offers", "promotional_offers", "renewal_reminders"},
    "customer_lapsed_hard": {"winback_offers", "promotional_offers", "renewal_reminders"},
    "trial_followup": {"program_updates", "kids_program_updates", "appointment_reminders", "promotional_offers"},
    "wedding_package_followup": {"bridal_package_followup", "appointment_reminders", "promotional_offers"},
}
DEFAULT_CONSENT = {"promotional_offers"}


def consent_ok(customer: dict, kind: str) -> tuple[bool, str]:
    consent = customer.get("consent") or {}
    if not consent.get("opted_in_at"):
        return False, "no_opt_in_recorded"
    scopes = set(consent.get("scope") or [])
    allowed = KIND_CONSENT.get(kind, DEFAULT_CONSENT)
    if scopes & allowed:
        return True, "scope:" + ",".join(sorted(scopes & allowed))
    prefs = customer.get("preferences") or {}
    if "reminder_opt_in" in allowed and prefs.get("reminder_opt_in") is True:
        return True, "reminder_opt_in"
    return False, f"scope_missing_for_{kind}"


# ------------------------------------------------------------ output checks
_NUM_RE = re.compile(r"(?<![A-Za-z])(\d[\d,]*(?:\.\d+)?)")


def numbers_in(text: str) -> set[float]:
    out: set[float] = set()
    for m in _NUM_RE.finditer(text or ""):
        raw = m.group(1).replace(",", "")
        try:
            out.add(round(float(raw), 3))
        except ValueError:
            pass
    return out


def context_numbers(*objs: Any, extra: Iterable[float] = ()) -> set[float]:
    """All numbers that appear anywhere in the given context objects, plus percentage forms."""
    nums: set[float] = set()
    for obj in objs:
        if obj is None:
            continue
        text = json.dumps(obj, ensure_ascii=False)
        for n in numbers_in(text):
            nums.add(n)
            if abs(n) < 1:  # 0.38 -> 38 (percent), 0.021 -> 2.1
                nums.add(round(abs(n) * 100, 3))
                nums.add(round(abs(n) * 100, 1))
                nums.add(round(abs(n) * 100))
    for n in extra:
        nums.add(round(float(n), 3))
    return nums


# Small numbers are structural ("2 slots", "1 for Wed", "24h") and not fact claims.
_STRUCTURAL = {0, 1, 2, 3, 4, 5, 10, 24, 30, 48, 60, 90}


def ungrounded_numbers(body: str, allowed: set[float]) -> list[float]:
    bad = []
    for n in numbers_in(body):
        if n in _STRUCTURAL or n in allowed:
            continue
        # Years / days of month appearing as part of a date are covered when the date is in context.
        bad.append(n)
    return sorted(bad)


def validate_output(msg: dict, taboos: Iterable[str] = ()) -> list[str]:
    """Structural + safety checks on a composed message. Returns a list of problems (empty = ok)."""
    problems = []
    body = msg.get("body") or ""
    if not body.strip():
        problems.append("empty_body")
    if msg.get("cta") not in ALLOWED_CTAS:
        problems.append(f"bad_cta:{msg.get('cta')}")
    if msg.get("send_as") not in ALLOWED_SEND_AS:
        problems.append(f"bad_send_as:{msg.get('send_as')}")
    if not msg.get("suppression_key"):
        problems.append("missing_suppression_key")
    if not msg.get("rationale"):
        problems.append("missing_rationale")
    if URL_RE.search(body):
        problems.append("url_in_body")
    low = body.lower()
    for t in taboos:
        t = (t or "").split("(")[0].strip().lower()
        if t and t in low:
            problems.append(f"taboo:{t}")
    return problems
