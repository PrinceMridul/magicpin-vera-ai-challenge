"""FastAPI server implementing the judge's HTTP contract (challenge-testing-brief.md §2)."""
from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

import config
from composer import Ctx
from context_store import STORE, ConversationState
from conversation_handlers import respond
from trigger_router import run_tick
from validators import parse_ts, validate_push

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("vera.app")

app = FastAPI(title="Vera", version=config.BOT_VERSION)
START = time.time()


async def _json(request: Request) -> Any:
    try:
        return await request.json()
    except Exception:
        return None


@app.get("/")
async def root():
    return {"service": "Vera — magicpin AI Challenge bot (unofficial submission)",
            "endpoints": ["POST /v1/context", "POST /v1/tick", "POST /v1/reply", "GET /v1/healthz",
                          "GET /v1/metadata", "POST /v1/teardown"]}


@app.get("/v1/healthz")
async def healthz():
    return {"status": "ok", "uptime_seconds": int(time.time() - START), "contexts_loaded": STORE.counts()}


@app.get("/v1/metadata")
async def metadata():
    return {
        "team_name": config.TEAM_NAME,
        "team_members": config.TEAM_MEMBERS,
        "model": config.LLM_MODEL if config.LLM_ENABLED else "deterministic-composer (Claude polish optional)",
        "approach": ("Deterministic context resolution + trigger router; per-trigger-kind evidence-grounded composer "
                     "(numbers provenance-checked); optional Claude wording polish with validation and fallback; "
                     "rule-based multi-turn state machine (auto-reply, intent->action, opt-out)."),
        "contact_email": config.CONTACT_EMAIL,
        "version": config.BOT_VERSION,
        "submitted_at": config.SUBMITTED_AT,
    }


@app.post("/v1/context")
async def push_context(request: Request):
    body = await _json(request)
    reason, details = validate_push(body)
    if reason:
        return JSONResponse(status_code=400, content={"accepted": False, "reason": reason, "details": details})
    res = STORE.push(body["scope"], body["context_id"].strip(), body["version"], body["payload"])
    return JSONResponse(status_code=res.status, content=res.body)


@app.post("/v1/tick")
async def tick(request: Request):
    body = await _json(request) or {}
    available = body.get("available_triggers") or []
    if not isinstance(available, list):
        available = []
    try:
        actions = run_tick(STORE, body.get("now"), [str(a) for a in available])
    except Exception:
        log.exception("tick failed; returning no actions")
        actions = []
    return {"actions": actions}


@app.post("/v1/reply")
async def reply(request: Request):
    body = await _json(request) or {}
    conv_id = str(body.get("conversation_id") or "conv_unknown")
    merchant_id = body.get("merchant_id")
    customer_id = body.get("customer_id")
    from_role = (body.get("from_role") or "merchant").lower()
    received_at = parse_ts(body.get("received_at"))
    message = body.get("message") or ""

    conv = STORE.conversation(conv_id)
    if conv is None:
        # Conversation we didn't start (or after a restart): attach to this merchant's latest thread for context.
        prev = STORE.latest_conversation_for(merchant_id) if merchant_id else None
        conv = ConversationState(conversation_id=conv_id, merchant_id=merchant_id, customer_id=customer_id,
                                 trigger_id=prev.trigger_id if prev else None, kind=prev.kind if prev else None,
                                 send_as="merchant_on_behalf" if customer_id else "vera", started_at=received_at)
        STORE.add_conversation(conv)
    merchant_id = merchant_id or conv.merchant_id
    customer_id = customer_id or conv.customer_id

    if conv.status == "ended" and not message.strip():
        return {"action": "end", "rationale": "Conversation already closed."}

    merchant = STORE.get("merchant", merchant_id) if merchant_id else None
    category = STORE.get("category", (merchant or {}).get("category_slug")) if merchant else None
    trigger = STORE.get("trigger", conv.trigger_id) if conv.trigger_id else None
    customer = STORE.get("customer", customer_id) if customer_id else None
    ctx = Ctx(category or {}, merchant, trigger or {}, customer, received_at) if merchant else None

    mstate = STORE.merchant(merchant_id) if merchant_id else None
    if mstate is not None and from_role == "merchant":
        mstate.last_inbound_at = received_at or mstate.last_inbound_at
    conv.last_inbound_at = received_at
    conv.turns.append({"from": from_role, "body": message, "ts": body.get("received_at")})

    try:
        out = respond(conv, message, ctx=ctx, merchant_state=mstate if from_role == "merchant" else None,
                      received_at=received_at, from_role=from_role)
    except Exception:
        log.exception("reply handler failed for %s", conv_id)
        out = {"action": "wait", "wait_seconds": 1800, "rationale": "Internal error; backing off rather than guessing."}

    if out.get("action") == "end" and from_role == "customer" and customer_id and "opt-out" in out.get("rationale", ""):
        STORE.customer_opt_out.add(customer_id)
    if out.get("action") == "send":
        if not (out.get("body") or "").strip():
            out = {"action": "wait", "wait_seconds": 1800, "rationale": "Nothing useful to add right now."}
        else:
            conv.sent_bodies.append(out["body"])
            conv.turns.append({"from": "bot", "body": out["body"], "ts": body.get("received_at")})
    return out


@app.post("/v1/teardown")
async def teardown():
    STORE.reset()
    return {"status": "ok", "wiped": True}
