"""Deterministic multi-turn reply handling for /v1/reply.

respond(state, message, ...) -> {"action": "send"|"wait"|"end", ...}

Order of checks (first match wins):
  1. explicit opt-out / stop            -> end (merchant or customer suppressed)
  2. WhatsApp Business auto-reply        -> 1st: one owner-directed nudge, 2nd: wait 24h, 3rd+: end
  3. customer replies (booking flows)    -> slot pick / confirm / reschedule
  4. clear commitment ("yes", "let's do it", "haan kar do") -> ACTION mode: deliver the artifact, ask CONFIRM
  5. confirmation after an artifact      -> close the loop, no new pitch
  6. "later / busy / tomorrow"            -> wait
  7. soft no ("no thanks")               -> end politely
  8. off-topic ask (GST, loans, ...)     -> decline + one-line redirect to the thread
  9. abuse without an explicit stop      -> short apology, offer to stop
 10. on-topic question                   -> answer from context, keep one CTA
 11. anything else                       -> one clarifying binary
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Optional

from composer import Ctx, fmt_inr, humanize, looks_hindi

# ------------------------------------------------------------------ patterns
OPT_OUT = re.compile(
    r"\b(stop|unsubscribe|opt[\s-]?out|don'?t (message|text|contact|send)|do not (message|text|contact|send)|"
    r"not interested|no interest|leave me alone|remove me|block(ing)? you|spam|band karo|mat bhejo|"
    r"message mat|nahi chahiye|mujhe mat)\b", re.I)
AUTO_REPLY = re.compile(
    r"(thank you for (contacting|reaching|your message|messaging)|thanks for (contacting|reaching)|"
    r"our team will (respond|get back|contact|reply)|we will (get back|respond|reply)|we'll get back|"
    r"will respond (shortly|soon)|automated (assistant|message|reply|response)|auto[- ]?reply|"
    r"currently (unavailable|away|closed)|outside (our )?(business|working) hours|"
    r"aapki jaankari ke liye|team tak pahuncha|main ek automated|this is an automated)", re.I)
COMMIT = re.compile(
    r"^\s*(yes|yes please|yeah|yep|yup|sure|ok(ay)?|ok sure|go ahead|proceed|do it|let'?s do it|lets do it|"
    r"let'?s go|sounds good|interested|i'?m interested|please do|please proceed|send( it)?|share( it)?|"
    r"haan|haa|ha|ji haan|ji|theek hai|thik hai|kar do|kardo|karo|chalo|bilkul|zaroor|done|confirm(ed)?)\b"
    r"|\b(let'?s do it|lets do it|go ahead|please proceed|i want to (join|start|do)|want to join|judna hai|"
    r"judrna hai|kar do|send me|please send|draft (it|the)|yes please|ok let'?s|okay let'?s|what'?s next|whats next)\b",
    re.I)
CONFIRM_WORD = re.compile(r"\b(confirm(ed)?|yes|haan|ok(ay)?|go ahead|publish|send it|done|theek hai)\b", re.I)
LATER = re.compile(
    r"\b(later|busy|not now|abhi nahi|baad mein|tomorrow|kal|next week|in a meeting|call me|after \d+|"
    r"give me (some )?time|remind me)\b", re.I)
SOFT_NO = re.compile(r"^\s*(no|nope|nah|no thanks|no thank you|nahi|nahin|na|not really|maybe later)\b", re.I)
OFF_TOPIC = re.compile(
    r"\b(gst|income tax|itr|tax filing|loan|insurance|electricity|bank account|aadhaar|pan card|visa|passport|"
    r"stock market|crypto|lawyer|legal notice|ca\b|chartered accountant|recipe|cricket score|weather)\b", re.I)
ABUSE = re.compile(r"\b(useless|rubbish|nonsense|bakwas|idiot|stupid|fraud|scam|waste of time|bothering|irritat\w*|"
                   r"pathetic|shut up)\b", re.I)
QUESTION = re.compile(r"\?|\b(how|what|why|when|which|kitna|kitne|kaise|kya|kab|price|cost|charges?|fee)\b", re.I)
SLOT_PICK = re.compile(r"^\s*(1|2|3|one|two|first|second|pehla|doosra)\b", re.I)


TOPIC_LABEL = {
    "research_digest": "research summary", "regulation_change": "compliance checklist",
    "cde_opportunity": "CDE webinar details", "competitor_opened": "competitor response post",
    "curious_ask_due": "Google post", "active_planning_intent": "package draft", "perf_dip": "listing fix",
    "perf_spike": "follow-up post", "milestone_reached": "review drive", "dormant_with_vera": "customer WhatsApp",
    "festival_upcoming": "festive offer", "gbp_unverified": "Google verification", "ipl_match_today": "match-night post",
    "review_theme_emerged": "review replies", "renewal_due": "renewal plan", "winback_eligible": "restart plan",
    "seasonal_perf_dip": "member retention plan", "supply_alert": "recall customer list",
    "category_seasonal": "seasonal WhatsApp",
}


def topic_label(kind: str) -> str:
    return TOPIC_LABEL.get(kind or "", "draft")


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9ऀ-ॿ ]+", "", (text or "").lower()).strip()


def _pick(state, candidates: list[str]) -> str:
    """First candidate not already sent in this conversation (anti-repetition)."""
    for c in candidates:
        if c not in state.sent_bodies:
            return c
    base = candidates[-1]
    n = sum(1 for b in state.sent_bodies if b.startswith(base[:40])) + 1
    return f"{base} (#{n})"


def _send(state, bodies: list[str], cta: str, rationale: str) -> dict:
    body = _pick(state, bodies)
    return {"action": "send", "body": body, "cta": cta, "rationale": rationale}


# ------------------------------------------------------------------ artifacts
def _artifact(ctx: Optional[Ctx], kind: str, hindi: bool) -> tuple[str, str]:
    """Concrete deliverable for action mode: (artifact text, confirm line). Built only from context."""
    if ctx is None:
        return ("Here's the plan: I'll start with your Google profile — a fresh post plus a review-reply set, "
                "drafted for your approval before anything goes live.",
                "Reply CONFIRM and I'll send the first draft here.")
    name, loc = ctx.name, ctx.locality
    offers = ctx.active_offers()
    offer = offers[0]["title"] if offers else None
    cat_offer = ctx.catalog_offer("Cleaning", "Haircut", "Thali", "Trial", "Check", "Delivery")
    item = ctx.digest_item((ctx.P or {}).get("top_item_id") or (ctx.P or {}).get("digest_item_id"))
    if kind in ("research_digest", "regulation_change") and item:
        if kind == "regulation_change":
            text = (f"Draft SOP note — “{item.get('title')}”: (1) {item.get('summary', '').split('.')[0]}. "
                    f"(2) Action: {item.get('actionable', 'audit current setup')}. (3) Owner sign-off + date on file.")
        else:
            text = (f"Patient WhatsApp draft: “New research ({item.get('source')}): {item.get('title')}. "
                    f"If you've had cavities recently, ask us whether a shorter recall interval suits you. — {name}”")
        return text, "Reply CONFIRM to use it as-is, or send your edits."
    if kind == "active_planning_intent":
        return (f"Office-admin WhatsApp draft: “Hi! {name}{', ' + loc if loc else ''} now does bulk weekday lunches for teams"
                f"{' — built on our ' + offer if offer else ''}. Order by 5pm for next-day delivery. Want the menu?”",
                "Reply CONFIRM and I'll also publish the matching GBP post.")
    if kind in ("customer_lapsed_soft", "customer_lapsed_hard", "dormant_with_vera", "winback_eligible"):
        return (f"‘We miss you’ WhatsApp draft: “Hi! It's been a while since your last visit to {name}. "
                + (f"{offer} is on for returning customers this month. " if offer else "")
                + "Reply to book — we'll keep a slot for you.”",
                "Reply CONFIRM and I'll queue it for your lapsed customers, with you approving the list first.")
    if kind == "curious_ask_due":
        return (f"Google post draft: “Most-asked at {name} this week{' in ' + loc if loc else ''}" +
                (f": {offer}" if offer else "") + ". Walk in or WhatsApp us to book.”",
                "Reply CONFIRM to publish, or tell me what to change.")
    post_offer = offer or (cat_offer or {}).get("title")
    text = (f"Google post draft: “{name}{' — ' + loc if loc else ''}. " +
            (f"{post_offer}. " if post_offer else "") + "Call or WhatsApp us to book.”")
    if not offer and post_offer:
        text += f" (‘{post_offer}’ would also go live as your active offer.)"
    return text, ("CONFIRM likhiye to publish kar dungi, ya edits bhej dijiye." if hindi
                  else "Reply CONFIRM to publish, or send edits.")


# ------------------------------------------------------------------ main entry
def respond(state, message: str, *, ctx: Optional[Ctx] = None, merchant_state=None,
            received_at: Optional[datetime] = None, from_role: str = "merchant") -> dict:
    msg = (message or "").strip()
    hindi = looks_hindi(msg)
    who = ""
    if ctx and ctx.owner:
        who = ctx.salutation.replace("Hi ", "") if not ctx.salutation.endswith(" team") else ""
    kind = (state.kind or "")
    topic = topic_label(kind)

    if not msg:
        return {"action": "wait", "wait_seconds": 3600, "rationale": "Empty inbound message; nothing to act on."}

    # 1. explicit opt-out ---------------------------------------------------
    if OPT_OUT.search(msg):
        state.status, state.stage = "ended", "closed"
        if merchant_state is not None and from_role == "merchant":
            merchant_state.opted_out = True
        return {"action": "end",
                "rationale": "Explicit opt-out / stop request. Closing immediately and suppressing future sends to "
                             "this recipient; no further pitch."}

    # 2. auto-reply ------------------------------------------------------------
    norm = _norm(msg)
    repeated = False
    if merchant_state is not None:
        seen = merchant_state.inbound_texts.get(norm, 0)
        merchant_state.inbound_texts[norm] = seen + 1
        repeated = seen >= 1 and len(norm) > 15
    if AUTO_REPLY.search(msg) or repeated:
        count = 1
        if merchant_state is not None:
            merchant_state.auto_reply_count += 1
            count = merchant_state.auto_reply_count
        state.auto_reply_seen += 1
        count = max(count, state.auto_reply_seen)
        if count == 1:
            body_en = (f"Looks like an auto-reply 🙂 For whoever reads this — when {who or 'the owner'} has a minute, "
                       f"a simple YES is all I need to go ahead on the {topic}.")
            body_hi = (f"Lagta hai yeh auto-reply hai 🙂 Jab {who or 'owner'} ji dekhein, bas YES likh dein — "
                       f"{topic} par main aage badh jaungi.")
            return _send(state, [body_hi if hindi else body_en], "binary_yes_no",
                         "Detected WhatsApp Business auto-reply (canned phrasing). One explicit, owner-directed nudge; "
                         "will not burn more turns.")
        if count == 2:
            state.status = "waiting"
            if merchant_state is not None and received_at is not None:
                from datetime import timedelta
                merchant_state.wait_until = received_at + timedelta(seconds=86400)
            return {"action": "wait", "wait_seconds": 86400,
                    "rationale": "Same auto-reply again — owner isn't at the phone. Backing off 24h instead of "
                                 "sending into the void."}
        state.status, state.stage = "ended", "closed"
        return {"action": "end",
                "rationale": f"Auto-reply {count}x with no human response; zero engagement signal. Closing the "
                             "conversation gracefully."}

    # genuine human message from here on
    if merchant_state is not None:
        merchant_state.auto_reply_count = 0
    state.status = "active"

    # 3. customer-side booking flows -------------------------------------------
    if from_role == "customer":
        return _customer_reply(state, msg, ctx, hindi)

    # 4/5. commitment -> action ----------------------------------------------
    if state.stage == "action_offered" and CONFIRM_WORD.search(msg) and not QUESTION.search(msg):
        state.stage = "confirmed"
        bodies = (["Ho gaya — maine ise aapke approval ke saath queue kar diya hai. Live hone par yahin update dungi. 👍"]
                  if hindi else
                  ["Confirmed — it's queued with your approval. I'll update you here once it's live. 👍",
                   "Noted and queued. I'll report back here once it's live."])
        return _send(state, bodies, "none",
                     "Merchant confirmed the delivered draft; closing the loop with a status update, no new pitch.")
    if state.stage == "confirmed" and (COMMIT.search(msg) or re.search(r"\b(thanks|thank you|shukriya|great|nice)\b", msg, re.I)):
        state.status, state.stage = "ended", "closed"
        return {"action": "end", "rationale": "Task confirmed and acknowledged; nothing further to ask. Ending cleanly."}
    if COMMIT.search(msg) and not SOFT_NO.match(msg):
        artifact, confirm = _artifact(ctx, kind, hindi)
        state.stage = "action_offered"
        lead = "Badhiya — kaam shuru. " if hindi else "Great — starting now. "
        bodies = [f"{lead}{artifact} {confirm}",
                  f"{'Yeh raha draft: ' if hindi else 'Here is the draft: '}{artifact} {confirm}"]
        return _send(state, bodies, "binary_confirm_cancel",
                     "Merchant committed — switched from pitch to action immediately (no further qualifying "
                     "questions): delivered a concrete draft built from context and asked for one CONFIRM.")

    # 6. later ----------------------------------------------------------------
    if LATER.search(msg):
        secs = 86400 if re.search(r"\b(tomorrow|kal)\b", msg, re.I) else 7 * 86400 if re.search(r"next week", msg, re.I) else 14400
        state.status = "waiting"
        if merchant_state is not None and received_at is not None:
            from datetime import timedelta
            merchant_state.wait_until = received_at + timedelta(seconds=secs)
        return {"action": "wait", "wait_seconds": secs,
                "rationale": f"Merchant asked for time; backing off {secs // 3600}h before any follow-up."}

    # 7. soft no ------------------------------------------------------------------
    if SOFT_NO.match(msg) and not QUESTION.search(msg):
        state.status, state.stage = "ended", "closed"
        return {"action": "end", "rationale": "Merchant declined. Respecting the no without re-pitching."}

    # 8. off-topic ------------------------------------------------------------------
    if OFF_TOPIC.search(msg):
        subject = OFF_TOPIC.search(msg).group(0)
        if state.hostile_seen:
            bodies = [f"{subject.upper() if len(subject) <= 3 else subject.capitalize()} is outside what I can help with — "
                      f"your CA or the relevant office is the right person for that. I'll stay out of your way."]
            return _send(state, bodies, "none",
                         "Off-topic ask after earlier frustration: polite decline, no pitch.")
        label = subject.upper() if len(subject) <= 3 else subject
        bodies_en = [f"{label} is outside what I can help with — your CA is the right person for that. "
                     f"Coming back to the {topic}: shall I go ahead with it? Reply YES.",
                     f"I can't help with {label}, sorry. Still happy to finish the {topic} whenever you are — just reply YES."]
        bodies_hi = [f"{label} mein main madad nahi kar paungi — uske liye aapke CA sahi rahenge. "
                     f"{topic.capitalize()} par wapas aayein: draft bhej doon? Reply YES."]
        return _send(state, bodies_hi if hindi else bodies_en, "binary_yes_no",
                     "Out-of-scope request declined honestly (no invented capability); one-line redirect to the "
                     "original trigger.")

    # 9. abuse without explicit stop -------------------------------------------------
    if ABUSE.search(msg):
        state.hostile_seen = True
        bodies = (["Maaf kijiye agar yeh pareshani wala laga. Aap STOP likhenge to main message nahi karungi; "
                   "warna sirf kaam ki baat hone par hi likhungi. 🙏"] if hindi else
                  ["Sorry — I didn't mean to bother you. Reply STOP and I won't message again; otherwise I'll only "
                   "write when there's something specific to your business. 🙏"])
        return _send(state, bodies, "none",
                     "Frustration without an explicit stop: short apology and a clear opt-out path, no pitch.")

    # 10. on-topic question ------------------------------------------------------
    if QUESTION.search(msg):
        answer = _answer(ctx, kind, msg)
        tail = " Draft bhej doon? Reply YES." if hindi else " Want me to send the draft? Reply YES."
        return _send(state, [answer + tail, answer + (" Bas YES likhiye." if hindi else " Just reply YES to proceed.")],
                     "binary_yes_no", "Answered the merchant's question from available context, then one binary CTA.")

    # 11. fallback ---------------------------------------------------------------------
    bodies = (["Samajh gayi. Seedha kaam shuru karoon — pehla draft yahin bhej doon? Reply YES."] if hindi else
              ["Got it. Shall I go straight to the first draft and send it here? Reply YES.",
               "Understood. One YES and I'll send the draft here for your review."])
    return _send(state, bodies, "binary_yes_no", "Ambiguous reply; one low-friction binary to move forward.")


def _answer(ctx: Optional[Ctx], kind: str, msg: str) -> str:
    if ctx is None:
        return "Good question — it's a short draft I prepare for you; nothing goes live without your approval."
    P = ctx.P or {}
    if re.search(r"\b(price|cost|charges?|fee|kitna|kitne|how much)\b", msg, re.I):
        if P.get("renewal_amount"):
            return f"The renewal is {fmt_inr(P['renewal_amount'])} for the {P.get('plan') or ''} plan.".replace("  ", " ")
        offers = ctx.active_offers()
        if offers:
            return f"Your live offer is {offers[0]['title']}; drafting the post itself costs you nothing extra."
        return "Drafting it costs you nothing extra — you review everything before it goes live."
    item = ctx.digest_item(P.get("top_item_id") or P.get("digest_item_id"))
    if item:
        return f"Quick summary: {item.get('summary', item.get('title'))}" + (f" ({item.get('source')})." if item.get("source") else "")
    return (f"It's a short draft for {ctx.name}, built only from your own listing data; "
            f"nothing goes live without your approval.")


def _customer_reply(state, msg: str, ctx: Optional[Ctx], hindi: bool) -> dict:
    slots = ((ctx.P if ctx else {}) or {}).get("available_slots") or ((ctx.P if ctx else {}) or {}).get("next_session_options") or []
    m = SLOT_PICK.match(msg)
    if slots and m:
        idx = 0 if m.group(1).lower() in ("1", "one", "first", "pehla") else 1
        idx = min(idx, len(slots) - 1)
        label = slots[idx].get("label")
        state.stage = "confirmed"
        bodies = ([f"Done ✅ {label} aapke liye book hai. Ek din pehle reminder bhejenge. Plan badle to bas reply kar dijiye."]
                  if hindi else
                  [f"Done ✅ You're booked for {label}. We'll send a reminder the day before — just reply here if plans change."])
        return _send(state, bodies, "none", f"Customer picked slot {idx + 1}; confirmed the booking.")
    if COMMIT.search(msg) or CONFIRM_WORD.search(msg):
        state.stage = "confirmed"
        bodies = (["Shukriya! Confirm ho gaya ✅ Kuch badlav ho to bas yahin reply kar dijiye."] if hindi else
                  ["Thank you — that's confirmed ✅ Just reply here if anything changes."])
        return _send(state, bodies, "none", "Customer confirmed; closing the booking loop.")
    if LATER.search(msg) or re.search(r"\b(reschedule|another time|different time|time change)\b", msg, re.I):
        bodies = (["Koi baat nahi — aapke liye kaunsa din aur time theek rahega?"] if hindi else
                  ["No problem — which day and time would suit you better?"])
        return _send(state, bodies, "open_ended", "Customer wants a different time; asking for their preference.")
    if SOFT_NO.match(msg):
        state.status, state.stage = "ended", "closed"
        return {"action": "end", "rationale": "Customer declined; no further messages on this thread."}
    bodies = (["Zaroor — main clinic/team ko bata deti hoon, woh aapko jaldi reply karenge."] if hindi else
              ["Thanks — I'll pass this to the team and they'll get back to you shortly."])
    return _send(state, bodies, "none", "Customer question routed to the merchant's team rather than guessed.")
