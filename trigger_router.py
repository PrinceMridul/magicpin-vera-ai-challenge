"""/v1/tick: decide which available triggers deserve a message right now, and compose them.

Eligibility (each rejection is logged with a reason):
  * trigger, merchant, category (and customer for customer-scope) resolve strictly by id
  * not expired relative to the judge's simulated `now`
  * suppression_key not already used
  * recipient not opted out; merchant not inside a wait/back-off window
  * customer consent covers the trigger kind (otherwise the merchant gets a consent note instead)
Priority: urgency desc, then the judge's listed order. At most one merchant-facing send per merchant and
one send per customer per tick; at most 20 actions.
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timedelta
from typing import Optional

import config
from bot import compose_full
from composer import Ctx, draft_for, stable_hash, suppression_key
from context_store import ContextStore, ConversationState
from validators import is_expired, parse_ts, resolve

log = logging.getLogger("vera.tick")

_POOL = ThreadPoolExecutor(max_workers=8)


def _conversation_id(store: ContextStore, trigger: dict, merchant_id: str, customer_id: Optional[str]) -> str:
    who = customer_id or merchant_id
    base = f"conv_{who}_{trigger.get('kind', 'msg')}_{stable_hash(trigger.get('id', ''), suppression_key(trigger))}"
    cid, n = base, 2
    while store.conversation(cid) is not None:
        cid, n = f"{base}_{n}", n + 1
    return cid


def plan_tick(store: ContextStore, now_raw: Optional[str], available: list[str]) -> list[dict]:
    now = parse_ts(now_raw)
    candidates = []
    for order, tid in enumerate(dict.fromkeys(available or [])):
        trig = store.get("trigger", tid)
        res = resolve(trig, store.get)
        if not res.ok:
            log.info("skip %s: %s", tid, res.reason)
            continue
        if is_expired(trig, now):
            log.info("skip %s: expired at %s (now %s)", tid, trig.get("expires_at"), now_raw)
            continue
        sk = suppression_key(trig)
        if sk in store.sent_suppression_keys:
            log.info("skip %s: suppression key already used (%s)", tid, sk)
            continue
        mid = res.merchant.get("merchant_id") or trig.get("merchant_id")
        mstate = store.merchant(mid)
        if mstate.opted_out:
            log.info("skip %s: merchant %s opted out", tid, mid)
            continue
        cust_id = res.customer.get("customer_id") if res.customer else None
        if cust_id and cust_id in store.customer_opt_out:
            log.info("skip %s: customer %s opted out", tid, cust_id)
            continue
        if cust_id is None and mstate.wait_until and now and now < mstate.wait_until:
            log.info("skip %s: merchant %s backing off until %s", tid, mid, mstate.wait_until)
            continue
        urgency = trig.get("urgency") if isinstance(trig.get("urgency"), int) else 1
        candidates.append((-urgency, order, tid, trig, res, mid, cust_id))
    candidates.sort(key=lambda c: (c[0], c[1]))

    chosen, merchants_used, customers_used = [], set(), set()
    for _, _, tid, trig, res, mid, cust_id in candidates:
        # Consent-blocked customer triggers become merchant-facing notes -> count against the merchant.
        recipient_is_customer = False
        if cust_id:
            draft, _ = draft_for(Ctx(res.category, res.merchant, trig, res.customer, now))
            recipient_is_customer = draft.send_as == "merchant_on_behalf"
        if recipient_is_customer:
            if cust_id in customers_used:
                continue
            customers_used.add(cust_id)
        else:
            if mid in merchants_used:
                continue
            merchants_used.add(mid)
        chosen.append((tid, trig, res, mid, cust_id))
        if len(chosen) >= config.MAX_ACTIONS_PER_TICK:
            break
    return [{"tid": t, "trigger": tr, "res": r, "mid": m, "cid": c, "now": now} for t, tr, r, m, c in chosen]


def _compose_one(job: dict, use_llm: bool) -> dict:
    r = job["res"]
    return compose_full(r.category, r.merchant, job["trigger"], r.customer, now=job["now"], use_llm=use_llm)


def run_tick(store: ContextStore, now_raw: Optional[str], available: list[str]) -> list[dict]:
    started = time.monotonic()
    jobs = plan_tick(store, now_raw, available)
    if not jobs:
        return []
    use_llm = config.LLM_ENABLED
    futures = {_POOL.submit(_compose_one, j, use_llm): j for j in jobs}
    done, pending = wait(futures, timeout=max(1.0, config.TICK_BUDGET_S - (time.monotonic() - started)))
    actions = []
    for fut, job in futures.items():
        try:
            full = fut.result() if fut in done else _compose_one(job, use_llm=False)  # deterministic fallback
        except Exception:  # composition must never take the endpoint down
            log.exception("compose failed for %s; using deterministic path", job["tid"])
            try:
                full = _compose_one(job, use_llm=False)
            except Exception:
                log.exception("deterministic compose failed for %s; skipping", job["tid"])
                continue
        if full["_meta"]["problems"]:
            log.warning("dropping %s: output validation failed %s", job["tid"], full["_meta"]["problems"])
            continue
        trig, mid = job["trigger"], job["mid"]
        cust_id = job["cid"] if full["send_as"] == "merchant_on_behalf" else None
        conv_id = _conversation_id(store, trig, mid, cust_id)
        mstate = store.merchant(mid)
        now = job["now"]
        session_open = bool(now and mstate.last_inbound_at and now - mstate.last_inbound_at < timedelta(seconds=config.SESSION_WINDOW_S))
        rationale = full["rationale"] + (" Session window open (merchant replied <24h ago)." if session_open
                                         else " First outbound in window -> sent as approved template.")
        action = {
            "conversation_id": conv_id,
            "merchant_id": mid,
            "customer_id": cust_id,
            "send_as": full["send_as"],
            "trigger_id": job["tid"],
            "template_name": full["template_name"],
            "template_params": full["template_params"],
            "body": full["body"],
            "cta": full["cta"],
            "suppression_key": full["suppression_key"],
            "rationale": rationale,
        }
        store.add_conversation(ConversationState(
            conversation_id=conv_id, merchant_id=mid, customer_id=cust_id, trigger_id=job["tid"],
            kind=trig.get("kind"), send_as=full["send_as"], sent_bodies=[full["body"]], started_at=now,
            turns=[{"from": "bot", "body": full["body"], "ts": now_raw}]))
        store.sent_suppression_keys[full["suppression_key"]] = conv_id
        actions.append(action)
    log.info("tick now=%s available=%d sent=%d in %.2fs", now_raw, len(available or []), len(actions),
             time.monotonic() - started)
    return actions
