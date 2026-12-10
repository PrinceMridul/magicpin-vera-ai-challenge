"""Deterministic, evidence-grounded message composer.

Every sentence is assembled from fields that exist in the four contexts. When a field is
missing (e.g. generated triggers whose payload is only a placeholder) the composer says less
rather than inventing: no fake competitor names, prices, dates or research.

Numbers that the composer derives (e.g. 10% off ₹149 = ₹134) are registered in `Ctx.derived`
so the provenance check can tell derived arithmetic apart from fabrication.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional

from validators import consent_ok

# ============================================================== formatting
def fmt_int(n) -> str:
    try:
        return f"{int(round(float(n))):,}"
    except (TypeError, ValueError):
        return str(n)


def fmt_inr(n) -> str:
    return "₹" + fmt_int(n)


def fmt_pct(x, signed: bool = False) -> str:
    """0.18 -> '18%'; -0.5 -> '50%' (sign dropped unless signed)."""
    try:
        v = float(x) * 100
    except (TypeError, ValueError):
        return str(x)
    s = f"{abs(v):.0f}" if abs(v - round(v)) < 0.05 else f"{abs(v):.1f}"
    if signed:
        return ("+" if v >= 0 else "-") + s + "%"
    return s + "%"


def _parse_local(iso: Optional[str]) -> Optional[datetime]:
    if not iso or not isinstance(iso, str):
        return None
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        try:
            return datetime.strptime(iso[:10], "%Y-%m-%d")
        except ValueError:
            return None


def fmt_date(iso, with_year: bool = False, with_dow: bool = False) -> str:
    dt = _parse_local(iso)
    if not dt:
        return str(iso)
    s = f"{dt.day} {dt:%b}"
    if with_year:
        s += f" {dt.year}"
    if with_dow:
        s = f"{dt:%a} " + s
    return s


def fmt_time(iso) -> str:
    dt = _parse_local(iso)
    if not dt:
        return ""
    h = dt.hour % 12 or 12
    ampm = "am" if dt.hour < 12 else "pm"
    return f"{h}{':%02d' % dt.minute if dt.minute else ''}{ampm}"


def humanize(slug) -> str:
    if not slug:
        return ""
    s = str(slug)
    s = re.sub(r"(\d+)_(month|week|day|year)", r"\1-\2", s)
    s = s.replace("_", " ").strip()
    s = s.replace("cold cough", "cold & cough").replace("antifungal", "anti-fungal")
    return s


def possessive(name: str) -> str:
    return name + ("'" if name.endswith("s") else "'s")


def cite(sentence: str, source: str | None) -> str:
    """'X happened.' + 'Src' -> 'X happened (Src).'"""
    sentence = (sentence or "").strip().rstrip(".")
    return f"{sentence} ({source})." if source else f"{sentence}."


def first_sentence(text: str) -> str:
    if not text:
        return ""
    m = re.match(r"(.+?[.!?])(\s|$)", text.strip())
    return (m.group(1) if m else text.strip()).strip()


def clean(s: str) -> str:
    """Single line, single spaces (WhatsApp template params may not contain newlines)."""
    s = re.sub(r"\s+", " ", s or "").strip()
    s = s.replace(" .", ".").replace(" ,", ",")
    return s


_HI_MARKERS = re.compile(
    r"\b(hai|hain|kya|nahi|nahin|haan|haa|karo|kar do|kardo|mujhe|aap|aapka|aapki|theek|thik|chahiye|bhai|ji|"
    r"accha|acha|bolo|batao|kab|kaise|kitna|kitne|hoga|karna|kariye|dijiye|mat|band|abhi|baad|kal|"
    r"shukriya|dhanyavad|namaste|zaroor|bilkul|chalega|samjha|samajh)\b", re.I)
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")


def looks_hindi(text: str) -> bool:
    if not text:
        return False
    if _DEVANAGARI.search(text):
        return True
    return len(_HI_MARKERS.findall(text)) >= 1


# ============================================================== context view
@dataclass
class Draft:
    opener: str
    core: str
    cta_line: str
    cta: str
    rationale: str
    template: str
    send_as: str = "vera"
    levers: list = field(default_factory=list)

    def _core(self) -> str:
        core = self.core.strip()
        op = self.opener.strip()
        if core and op and not op.endswith(","):
            core = core[0].upper() + core[1:]
        return core

    def body(self) -> str:
        return clean(" ".join(p for p in (self.opener, self._core(), self.cta_line) if p))

    def params(self) -> list[str]:
        return [clean(self.opener), clean(self._core()), clean(self.cta_line)]


class Ctx:
    def __init__(self, category: dict, merchant: dict, trigger: dict, customer: Optional[dict] = None,
                 now: Optional[datetime] = None):
        self.C = category or {}
        self.M = merchant or {}
        self.T = trigger or {}
        self.K = customer
        self.P = self.T.get("payload") or {}
        self.now = now
        self.derived: set[float] = set()
        self.slug = self.C.get("slug") or self.M.get("category_slug") or ""
        self.ident = self.M.get("identity") or {}
        self.perf = self.M.get("performance") or {}
        self.delta = self.perf.get("delta_7d") or {}
        self._peer = self.C.get("peer_stats") or {}
        self.agg = self.M.get("customer_aggregate") or {}
        self.signals = [str(s) for s in (self.M.get("signals") or [])]
        self.history = self.M.get("conversation_history") or []
        self.sub = self.M.get("subscription") or {}

    # ---- derived numbers (registered for provenance checking)
    def d(self, x) -> float:
        try:
            self.derived.add(round(float(x), 3))
        except (TypeError, ValueError):
            pass
        return x

    # ---- identity
    @property
    def name(self) -> str:
        return self.ident.get("name") or "your business"

    @property
    def locality(self) -> str:
        return self.ident.get("locality") or ""

    @property
    def city(self) -> str:
        return self.ident.get("city") or ""

    @property
    def owner(self) -> str:
        return (self.ident.get("owner_first_name") or "").strip()

    @property
    def salutation(self) -> str:
        owner = self.owner
        if not owner:
            return f"Hi {self.name} team"
        if self.slug == "dentists" and not owner.lower().startswith("dr"):
            return f"Dr. {owner}"
        return owner if owner.lower().startswith("dr") else f"Hi {owner}"

    @property
    def sender(self) -> str:
        """How a customer-facing message signs itself: 'Studio11 Family Salon, Kapra'."""
        return f"{self.name}, {self.locality}" if self.locality else self.name

    # ---- language
    def last_merchant_text(self) -> str:
        for turn in reversed(self.history):
            if (turn.get("from") or "").lower() == "merchant" and turn.get("body"):
                return turn["body"]
        return ""

    @property
    def mx_hinglish(self) -> bool:
        """Light Hindi-English code-mix for merchants with Hindi, unless they've been writing English."""
        langs = [str(l).lower() for l in (self.ident.get("languages") or [])]
        if "hi" not in langs:
            return False
        last = self.last_merchant_text()
        if last:
            return looks_hindi(last)
        return True

    @property
    def cx_lang(self) -> str:
        """'hi' | 'mix' | 'en' for customer-facing copy."""
        pref = str(((self.K or {}).get("identity") or {}).get("language_pref") or "en").lower()
        if pref in ("hi", "hindi"):
            return "hi"
        if pref.startswith("hi") and "mix" in pref:
            return "mix"
        return "en"

    # ---- offers / catalog / digest
    def active_offers(self) -> list[dict]:
        return [o for o in (self.M.get("offers") or []) if (o.get("status") or "").lower() == "active"]

    def catalog(self) -> list[dict]:
        return self.C.get("offer_catalog") or []

    def catalog_offer(self, *keywords: str, avoid_discount: bool = True) -> Optional[dict]:
        cat = self.catalog()
        for kw in keywords:
            for o in cat:
                if kw.lower() in (o.get("title") or "").lower():
                    return o
        for o in cat:
            t = (o.get("title") or "")
            if avoid_discount and ("%" in t or "OFF" in t):
                continue
            return o
        return cat[0] if cat else None

    def digest_item(self, item_id: Optional[str]) -> Optional[dict]:
        if not item_id:
            return None
        for d in self.C.get("digest") or []:
            if d.get("id") == item_id:
                return d
        return None

    def digest_by_kind(self, *kinds: str) -> Optional[dict]:
        for d in self.C.get("digest") or []:
            if d.get("kind") in kinds:
                return d
        return None

    def review_theme(self, sentiment: Optional[str] = None) -> Optional[dict]:
        themes = self.M.get("review_themes") or []
        if sentiment:
            themes = [t for t in themes if t.get("sentiment") == sentiment]
        themes = sorted(themes, key=lambda t: -(t.get("occurrences_30d") or 0))
        return themes[0] if themes else None

    def signal(self, prefix: str) -> Optional[str]:
        for s in self.signals:
            if s.startswith(prefix):
                return s
        return None

    # ---- performance helpers
    @property
    def peer(self_) -> dict:  # noqa: N805 (property alias kept for readability)
        return self_._peer

    @property
    def peer_label(self) -> str:
        """'metro casual dining' from peer_stats.scope='metro_casual_dining_2026' (falls back to 'peer')."""
        scope = str(self._peer.get("scope") or "")
        scope = re.sub(r"_?\d{4}$", "", scope).replace("_", " ").strip()
        return scope or "peer"

    def peer_ratio_line(self, metric: str) -> str:
        """e.g. '12,400 views in 30 days — 2.6x the metro casual-dining average of 4,800'."""
        val = self.perf.get(metric)
        avg = self.peer.get(f"avg_{metric}_30d")
        if not isinstance(val, (int, float)) or not isinstance(avg, (int, float)) or not avg:
            return ""
        ratio = val / avg
        if ratio >= 1.3:
            self.d(round(ratio, 1))
            return f"{fmt_int(val)} {metric} in 30 days, {ratio:.1f}x the {self.peer_label} average of {fmt_int(avg)}"
        if ratio <= 0.8:
            return f"{fmt_int(val)} {metric} in 30 days vs the {self.peer_label} average of {fmt_int(avg)}"
        return f"{fmt_int(val)} {metric} in 30 days, right around the {self.peer_label} average of {fmt_int(avg)}"

    def biggest_delta(self, positive: bool) -> Optional[tuple[str, float]]:
        items = [(k.replace("_pct", ""), v) for k, v in self.delta.items()
                 if isinstance(v, (int, float)) and k in ("views_pct", "calls_pct")]
        items = [i for i in items if (i[1] > 0) == positive and i[1] != 0]
        if not items:
            return None
        return max(items, key=lambda i: abs(i[1]))

    def merchant_interest(self) -> Optional[str]:
        """A topic the merchant themselves raised in conversation history, if any."""
        last = self.last_merchant_text().lower()
        if not last:
            return None
        vocab = [v.lower() for v in ((self.C.get("voice") or {}).get("vocab_allowed") or [])]
        vocab += ["whitening", "aligner", "thali", "balayage", "bridal", "delivery", "kids", "yoga"]
        for v in vocab:
            if v and v in last:
                return v
        return None


# ============================================================== CTA helpers
def ask_yes(ctx: Ctx, en: str, hi: Optional[str] = None) -> str:
    if hi and ctx.mx_hinglish:
        return f"{hi} Reply YES."
    return f"{en} Reply YES."


# ============================================================== merchant-facing kinds
def k_research_digest(ctx: Ctx) -> Draft:
    item = ctx.digest_item(ctx.P.get("top_item_id") or ctx.P.get("digest_item_id"))
    if not item:
        return k_generic(ctx)
    n = item.get("trial_n")
    head = f"{item.get('source', 'this week’s digest')} has one item worth your time: {item.get('title')}"
    parts = [head + (f" ({fmt_int(n)}-patient trial)." if n else ".")]
    summ = first_sentence(item.get("summary", ""))
    if summ:
        parts.append(summ)
    hr = ctx.agg.get("high_risk_adult_count")
    if hr and "high_risk" in str(item.get("patient_segment", "")):
        parts.append(f"That maps straight onto your {fmt_int(hr)} high-risk adult patients.")
    elif item.get("actionable"):
        parts.append(item["actionable"] + ".")
    cta = ask_yes(ctx, "Want me to pull the abstract and draft a patient-education WhatsApp you can share?",
                  "Abstract + patient WhatsApp draft bhej doon?")
    return Draft(ctx.salutation + ",", " ".join(parts), cta, "binary_yes_no",
                 f"Research digest ({item.get('id')}) with source citation; anchored to merchant cohort data; "
                 f"reciprocity offer (abstract + patient draft) with single YES CTA.",
                 "vera_research_digest_v1", levers=["specificity", "curiosity", "reciprocity"])


def k_regulation_change(ctx: Ctx) -> Draft:
    item = ctx.digest_item(ctx.P.get("top_item_id") or ctx.P.get("digest_item_id"))
    deadline = ctx.P.get("deadline_iso")
    if not item:
        return k_generic(ctx)
    title = re.sub(r"\s*effective\s+\d{4}-\d{2}-\d{2}", "", item.get("title", "")).strip()
    summary = item.get("summary", "")
    lead = "compliance heads-up"
    if deadline:
        lead += f" with a {fmt_date(deadline, with_year=True)} deadline"
    core = f"{lead}: {cite(title, item.get('source'))} {summary}"
    if item.get("actionable"):
        core += f" Suggested step: {item['actionable'][0].lower() + item['actionable'][1:]}."
    cta = ask_yes(ctx, "Want me to draft a 1-page audit checklist + SOP note for your team?",
                  "Audit checklist + SOP note draft kar doon?")
    return Draft(ctx.salutation + ",", core, cta, "binary_yes_no",
                 f"Regulation change ({item.get('id')}) with hard deadline {deadline}; states exact thresholds from the "
                 f"circular, cites source, offers effort externalisation (checklist draft).",
                 "vera_compliance_alert_v1", levers=["specificity", "loss_aversion", "effort_externalization"])


def k_cde_opportunity(ctx: Ctx) -> Draft:
    item = ctx.digest_item(ctx.P.get("digest_item_id") or ctx.P.get("top_item_id"))
    if not item:
        return k_generic(ctx)
    when = item.get("date")
    when_s = f"{fmt_date(when, with_dow=True)}, {fmt_time(when)}" if when else ""
    credits = ctx.P.get("credits") or item.get("credits")
    title = item.get("title") or ""
    org, talk = (title.split(":", 1) + [""])[:2] if ":" in title else (item.get("source") or "A CDE session", title)
    bits = [f"{org.strip()} has a CDE session" + (f" on {when_s}" if when_s else "") + f": “{talk.strip()}”."]
    summ = item.get("summary")
    if summ:
        bits.append(summ)
    fee = item.get("actionable") or humanize(ctx.P.get("fee"))
    if credits:
        bits.append(f"{credits} CDE credits; {fee[0].lower() + fee[1:] if fee else ''}".rstrip("; ") + ".")
    interest = ctx.merchant_interest()
    if interest:
        bits.append(f"Relevant to the {interest} work you flagged earlier.")
    cta = ask_yes(ctx, "Want me to send you the registration details and a reminder on the day?",
                  "Registration details + reminder bhej doon?")
    return Draft(ctx.salutation + ",", " ".join(bits), cta, "binary_yes_no",
                 "CDE opportunity: exact date/time, credits and fee from the digest item; tied to the merchant's "
                 "own stated interest from conversation history; low-friction YES.",
                 "vera_cde_invite_v1", levers=["specificity", "curiosity", "low_friction"])


def _price_of(title: str) -> Optional[int]:
    m = re.search(r"₹\s?([\d,]+)", title or "")
    return int(m.group(1).replace(",", "")) if m else None


def _service_of(title: str) -> str:
    return (title or "").split("@")[0].strip().lower()


def k_competitor_opened(ctx: Ctx) -> Draft:
    name = ctx.P.get("competitor_name")
    dist = ctx.P.get("distance_km")
    their = ctx.P.get("their_offer")
    opened = ctx.P.get("opened_date")
    pos = ctx.review_theme("pos")
    if name:
        core = f"a new competitor, {name}, opened {dist} km from you" if dist else f"a new competitor, {name}, opened near you"
        if opened:
            core += f" on {fmt_date(opened)}"
        core += "."
        comp_price = _price_of(their or "")
        mine = None
        for o in ctx.active_offers():
            if _service_of(o.get("title")) and _service_of(o.get("title")) == _service_of(their or ""):
                mine = o
        if their:
            core += f" They're listing {their}"
            if mine and comp_price and _price_of(mine["title"]):
                diff = _price_of(mine["title"]) - comp_price
                if diff > 0:
                    ctx.d(diff)
                    core += f", {fmt_inr(diff)} under your {fmt_inr(_price_of(mine['title']))}"
            core += "."
        if pos and pos.get("occurrences_30d"):
            quote = pos.get("common_quote")
            core += (f" I wouldn't match on price: your edge is trust. {pos['occurrences_30d']} reviews this month "
                     f"praise {humanize(pos.get('theme'))}" + (f" (“{quote}”)" if quote else "") + ".")
        neg = ctx.review_theme("neg")
        if neg and neg.get("occurrences_30d"):
            core += f" The one gap they could exploit: {neg['occurrences_30d']} reviews mention {humanize(neg.get('theme'))}."
        cta = ask_yes(ctx, "Want me to draft a GBP post that leads with that strength?",
                      "Woh strength highlight karte hue GBP post draft kar doon?")
        rationale = ("Competitor event from trigger payload (name, distance, offer, date); computes the price gap vs "
                     "merchant's own active offer; recommends a non-price response grounded in review themes.")
    else:
        # Placeholder trigger: event known, competitor details unknown -> do not invent them.
        core = (f"our tracker flagged a new competitor listing opening in your area{' (' + ctx.locality + ')' if ctx.locality else ''}. "
                f"I don't have their offers yet, so no reason for a price reaction.")
        strengths = []
        pr = ctx.peer_ratio_line("views")
        if pr:
            strengths.append(pr)
        rep = ctx.agg.get("repeat_customer_pct")
        if isinstance(rep, (int, float)):
            strengths.append(f"{fmt_pct(rep)} repeat customers")
        if pos and pos.get("occurrences_30d"):
            strengths.append(f"{pos['occurrences_30d']} reviews this month praising {humanize(pos.get('theme'))}")
        if strengths:
            core += " You start from strength: " + "; ".join(strengths) + "."
        offers = ctx.active_offers()
        if offers:
            cta = ask_yes(ctx, f"Want me to draft a GBP post pushing your {offers[0]['title']} so new searchers see it first?",
                          f"Aapke {offers[0]['title']} ka GBP post draft kar doon?")
        else:
            cta = ask_yes(ctx, "Want me to draft a GBP post so new searchers see you first?", "GBP post draft kar doon?")
        rationale = ("competitor_opened trigger has no competitor details (placeholder payload), so none are invented; "
                     "message anchors on the merchant's verifiable strengths and proposes a defensive post.")
    return Draft(ctx.salutation + ",", core, cta, "binary_yes_no", rationale, "vera_competitor_watch_v1",
                 levers=["loss_aversion", "specificity", "effort_externalization"])


def k_curious_ask(ctx: Ctx) -> Draft:
    calls = ctx.delta.get("calls_pct")
    pos = ctx.review_theme("pos")
    offers = ctx.active_offers()
    core = "quick one"
    if isinstance(calls, (int, float)) and calls > 0.05:
        core += f": calls are up {fmt_pct(calls)} this week."
    else:
        core += "."
    # If the most-praised theme is about an existing offer, that offer is the anchor; ask what else moves.
    anchor = None
    if pos:
        words = [w for w in str(pos.get("theme", "")).split("_") if len(w) > 3]
        anchor = next((o for o in offers if any(w in o["title"].lower() for w in words)), None)
    noun = "dish" if ctx.slug == "restaurants" else "service"
    if anchor:
        core += (f" Your {anchor['title']} is clearly the anchor ({pos.get('occurrences_30d')} reviews this month praise the "
                 f"{humanize(pos.get('theme')).split()[0]}) — what else is moving fastest at {ctx.name} right now?")
    else:
        options = []
        if pos and pos.get("occurrences_30d"):
            q = f": “{pos['common_quote']}”" if pos.get("common_quote") else ""
            options.append(f"the {humanize(pos.get('theme'))} your reviews keep praising ({pos['occurrences_30d']} this month{q})")
        options += [f"the {o['title']}" for o in offers[:2]]
        core += f" Which {noun} are people asking for most at {ctx.name} right now"
        if options:
            core += " — " + ", ".join(options) + ", or something new?"
        else:
            core += "?"
    if ctx.mx_hinglish:
        cta = "Bas ek line mein bata dijiye — main use Google post + customers ke liye ready WhatsApp reply mein badal dungi. 5 minute ka kaam."
    else:
        cta = "Reply with one line and I'll turn it into a Google post + a ready WhatsApp reply for customers who ask. Takes 5 minutes."
    return Draft(ctx.salutation + ",", core, cta, "open_ended",
                 "Weekly curious-ask cadence: asks the merchant (strongest under-used lever) with options grounded in "
                 "their own review themes/offers; reciprocity (post + reply draft) and a 5-minute effort cap.",
                 "vera_curious_ask_v1", levers=["asking_the_merchant", "reciprocity", "effort_externalization"])


def _plan_thali(ctx: Ctx) -> tuple[str, str]:
    offer = next((o for o in ctx.active_offers() if "thali" in (o.get("title") or "").lower()), None)
    price = _price_of(offer["title"]) if offer else None
    if not price:
        return "", ""
    p10, p15 = round(price * 0.90), round(price * 0.85)
    for x in (p10, p15, 10, 15, 25):
        ctx.d(x)
    loc = f" in {ctx.locality}" if ctx.locality else ""
    draft = (f"here's a starter Corporate Thali you can edit: (1) 10-24 thalis/day @ {fmt_inr(p10)} each (10% off your "
             f"{fmt_inr(price)} retail), (2) 25+ thalis @ {fmt_inr(p15)} each (15% off), (3) order on WhatsApp by 5pm "
             f"the day before, delivered for lunch to offices{loc}.")
    orders = None
    for turn in ctx.history:
        m = re.search(r"(\d+)\s*orders/day", turn.get("body") or "")
        if m:
            orders = int(m.group(1))
    if orders:
        draft += (f" You're already at {orders} thali orders/day, so a single 25-thali office would more than double "
                  f"weekday volume without new walk-ins.")
    return draft, "Want me to turn it into a 3-line WhatsApp pitch for office admins + a GBP post?"


def _plan_from_history(ctx: Ctx, topic: str) -> tuple[str, str]:
    """Re-use a plan Vera already proposed in conversation history (grounded), else outline."""
    proposal = ""
    for turn in reversed(ctx.history):
        if (turn.get("from") or "").lower() == "vera" and re.search(r"₹|\d", turn.get("body") or ""):
            proposal = turn["body"]
            break
    m = re.search(r"[Ss]uggest\s+(.+?)\.\s", proposal + " ")
    plan = m.group(1) if m else ""
    if plan:
        draft = f"here's the {humanize(topic)} draft, built on what we discussed: {plan}."
    else:
        draft = f"here's a first outline for the {humanize(topic)} — you can edit every line."
    pos = [t for t in (ctx.M.get("review_themes") or []) if t.get("sentiment") == "pos"]
    if pos:
        bits = [f"{t.get('occurrences_30d')} reviews this month praise {humanize(t.get('theme'))}" for t in pos[:2]]
        draft += " Lead with what parents already trust you for: " + " and ".join(bits) + "."
    members = ctx.agg.get("total_active_members")
    if members:
        draft += f" Your {fmt_int(members)} active members are the easiest first audience — no ad spend needed."
    return draft, "Want me to draft the GBP post + a WhatsApp note for your members?"


def k_active_planning(ctx: Ctx) -> Draft:
    topic = ctx.P.get("intent_topic") or "plan"
    said = ctx.P.get("merchant_last_message")
    if "thali" in topic or "corporate" in topic:
        draft, ask = _plan_thali(ctx)
    else:
        draft, ask = _plan_from_history(ctx, topic)
    if not draft:
        draft, ask = _plan_from_history(ctx, topic)
    cta = ask_yes(ctx, ask, None)
    return Draft(ctx.salutation + ",", draft, cta, "binary_yes_no",
                 f"Merchant already expressed intent (“{said}”) — switching straight to action: a concrete, editable "
                 f"draft built only from their own price/history, then one YES to produce the outreach assets.",
                 "vera_planning_draft_v1", levers=["effort_externalization", "specificity", "single_binary"])


def k_perf_dip(ctx: Ctx) -> Draft:
    metric = ctx.P.get("metric")
    dpct = ctx.P.get("delta_pct")
    base = ctx.P.get("vs_baseline")
    facts = []
    if metric and isinstance(dpct, (int, float)):
        line = f"{metric} to {ctx.name} dropped {fmt_pct(dpct)} this week"
        if base:
            line += f" against your usual baseline of {fmt_int(base)}"
        facts.append(line + ".")
        other = "views" if metric == "calls" else "calls"
        od = ctx.delta.get(f"{other}_pct")
        if isinstance(od, (int, float)) and od < -0.05:
            facts[-1] = facts[-1][:-1] + f", and {other} are down {fmt_pct(od)} too."
    else:
        # Placeholder trigger: report the flag honestly, then the real numbers we do have.
        facts.append(f"our monitor flagged a dip on {possessive(ctx.name)} listing.")
        v, c = ctx.delta.get("views_pct"), ctx.delta.get("calls_pct")
        if isinstance(v, (int, float)) and isinstance(c, (int, float)):
            facts.append(f"Your 7-day numbers look steady (views {fmt_pct(v, True)}, calls {fmt_pct(c, True)}), so it's early.")
        calls, avg_calls = ctx.perf.get("calls"), ctx.peer.get("avg_calls_30d")
        ctr, avg_ctr = ctx.perf.get("ctr"), ctx.peer.get("avg_ctr")
        if isinstance(calls, (int, float)) and isinstance(avg_calls, (int, float)) and calls < avg_calls:
            line = f"But at {fmt_int(calls)} calls in 30 days you're below the {fmt_int(avg_calls)}-call {ctx.peer_label} average"
            if isinstance(ctr, (int, float)) and isinstance(avg_ctr, (int, float)) and ctr > avg_ctr:
                line += f" despite a strong {fmt_pct(ctr)} CTR (vs a {fmt_pct(avg_ctr)} average) — people click, then don't call"
            facts.append(line + ".")
    causes = []
    if ctx.ident.get("verified") is False or ctx.signal("unverified"):
        causes.append("the listing is still unverified on Google")
    if not ctx.active_offers():
        causes.append("there's no active offer giving searchers a reason to call")
    if (ctx.sub.get("status") == "expired") and ctx.sub.get("days_since_expiry"):
        causes.append(f"your plan lapsed {ctx.sub['days_since_expiry']} days ago, so posts and offer updates have stopped")
    stale = ctx.signal("stale_posts")
    if stale:
        causes.append(f"posts are stale ({stale.split(':')[-1]} since the last one)")
    views, avg_views = ctx.perf.get("views"), ctx.peer.get("avg_views_30d")
    if isinstance(views, (int, float)) and isinstance(avg_views, (int, float)) and views < 0.8 * avg_views and metric:
        facts.append(f"30-day views are {fmt_int(views)} vs the {fmt_int(avg_views)} {ctx.peer_label} average.")
    if causes:
        joined = causes[0] if len(causes) == 1 else ", ".join(causes[:-1][:2]) + ", and " + causes[min(len(causes), 3) - 1]
        facts.append(("Two fixable causes stand out: " if len(causes) == 2 else "Likely contributor: " if len(causes) == 1
                      else "Likely contributors: ") + joined + ".")
    offer = ctx.catalog_offer("Cleaning", "Haircut", "Thali", "Trial", "Consultation", "Check")
    if not ctx.active_offers() and offer:
        cta = ask_yes(ctx, f"Want me to draft a '{offer['title']}' offer and a fresh post for your approval?",
                      f"'{offer['title']}' offer + ek fresh post draft kar doon?")
    else:
        cta = ask_yes(ctx, "Want me to send the full breakdown with a 2-step fix?", "Poora breakdown + 2-step fix bhej doon?")
    return Draft(ctx.salutation + ",", " ".join(facts), cta, "binary_yes_no",
                 "Performance dip: exact delta/baseline from trigger (or, for placeholder triggers, only the merchant's "
                 "real 7d/30d numbers and peer benchmarks); names concrete, verifiable causes from merchant state; one YES.",
                 "vera_perf_dip_v1", levers=["loss_aversion", "specificity", "effort_externalization"])


def k_perf_spike(ctx: Ctx) -> Draft:
    metric = ctx.P.get("metric")
    dpct = ctx.P.get("delta_pct")
    driver = ctx.P.get("likely_driver")
    base = ctx.P.get("vs_baseline")
    if not (metric and isinstance(dpct, (int, float))):
        best = ctx.biggest_delta(positive=True)
        if best:
            metric, dpct = best
    if metric and isinstance(dpct, (int, float)):
        core = f"{metric} to {ctx.name} are up {fmt_pct(dpct)} this week"
        if base:
            core += f" (your usual baseline is {fmt_int(base)})"
        core += "."
    else:
        core = f"{ctx.name}'s listing is trending up this week."
    if driver:
        core += f" The likely driver is your {humanize(driver)} — that's the format to repeat while interest is warm."
        key = humanize(driver).split()[0].lower()
        ask_en_plan = None
        for turn in reversed(ctx.history):
            m = re.search(r"[Ss]uggest\s+(.+?)\.\s", (turn.get("body") or "") + " ")
            if (turn.get("from") or "").lower() == "vera" and m and key in (turn.get("body") or "").lower():
                core += f" Natural next step: open bookings for the plan we outlined ({m.group(1)})."
                ask_en_plan = "Want me to draft the booking post for it this week?"
                break
        ask_en = ask_en_plan or f"Want me to draft a follow-up to the {humanize(driver)} for this week?"
        ask_hi = f"{humanize(driver).capitalize()} ka follow-up draft kar doon?"
    else:
        item = ctx.digest_by_kind("tech", "trend")
        chronic = ctx.agg.get("chronic_rx_count")
        if ctx.slug == "pharmacies" and chronic:
            sub = next((d for d in ctx.C.get("digest") or [] if "retention" in (d.get("title") or "").lower()), None)
            core += f" Good moment to lock that interest into repeat business: you have {fmt_int(chronic)} chronic-Rx customers on file."
            if sub:
                core += " " + cite(first_sentence(sub.get("summary", "")), sub.get("source"))
            ask_en = f"Want me to set up WhatsApp refill reminders for those {fmt_int(chronic)} customers?"
            ask_hi = f"Un {fmt_int(chronic)} customers ke liye WhatsApp refill reminders set up kar doon?"
        else:
            core += " Best time to give new visitors a reason to call."
            offer = ctx.active_offers()[0]["title"] if ctx.active_offers() else None
            ask_en = f"Want me to post your {offer} while traffic is up?" if offer else "Want me to draft a post to capture it?"
            ask_hi = "Post draft kar doon?"
    return Draft(ctx.salutation + ",", core, ask_yes(ctx, ask_en, ask_hi), "binary_yes_no",
                 "Performance spike: uses the trigger's metric/delta/driver (or the merchant's real 7d delta when the "
                 "payload is a placeholder) and converts momentum into one concrete next step.",
                 "vera_perf_spike_v1", levers=["specificity", "momentum", "effort_externalization"])


def k_milestone(ctx: Ctx) -> Draft:
    metric = ctx.P.get("metric")
    now_v, target = ctx.P.get("value_now"), ctx.P.get("milestone_value")
    pos = ctx.review_theme("pos")
    if metric and isinstance(now_v, (int, float)) and isinstance(target, (int, float)):
        gap = target - now_v
        ctx.d(gap)
        if gap > 0:
            unit = humanize(metric).replace("count", "").strip() or "point"
            unit = unit if gap == 1 else (unit if unit.endswith("s") else unit + "s")
            core = f"{ctx.name} is {fmt_int(gap)} {unit} away from {fmt_int(target)} on Google ({fmt_int(now_v)} now)."
        else:
            core = f"{ctx.name} just crossed {fmt_int(target)} {humanize(metric)} on Google."
        avg = ctx.peer.get("avg_review_count")
        if "review" in metric and isinstance(avg, (int, float)) and now_v > avg:
            core += f" That's already above the {fmt_int(avg)}-review {ctx.peer_label} average."
        if pos and pos.get("occurrences_30d"):
            core += f" And {pos['occurrences_30d']} reviews this month praise your {humanize(pos.get('theme'))}."
        core += " Easiest way to close the gap: a small table card + a WhatsApp nudge to regulars asking for a review."
        ask_en, ask_hi = "Want me to draft both?", "Dono draft kar doon?"
    else:
        # Placeholder: we don't know which milestone -> celebrate a stat we can verify instead.
        core = f"a milestone just showed up on our tracker for {ctx.name}"
        ctr, avg_ctr = ctx.perf.get("ctr"), ctx.peer.get("avg_ctr")
        if isinstance(ctr, (int, float)) and isinstance(avg_ctr, (int, float)) and ctr > avg_ctr:
            ratio = ctr / avg_ctr
            ctx.d(round(ratio, 1))
            core += (f", and one stat deserves the credit: your listing converts {fmt_pct(ctr)} of viewers, "
                     f"{ratio:.1f}x the {fmt_pct(avg_ctr)} {ctx.peer_label} average.")
        else:
            core += "."
        v, c = ctx.delta.get("views_pct"), ctx.delta.get("calls_pct")
        if isinstance(v, (int, float)) and isinstance(c, (int, float)) and v > 0 and c < 0:
            core += f" One leak to fix: views are up {fmt_pct(v)} this week but calls are down {fmt_pct(c)}."
        offer = None if ctx.active_offers() else ctx.catalog_offer("Pizza", "Thali", "Haircut", "Trial", "Cleaning")
        if offer:
            core += " There's no active offer on your listing to turn that traffic into calls."
            ask_en, ask_hi = (f"Want me to set up '{offer['title']}' as your first offer?",
                              f"'{offer['title']}' ko pehla offer bana doon?")
        else:
            ask_en, ask_hi = "Want me to draft a thank-you post for your regulars?", "Regulars ke liye thank-you post draft kar doon?"
    return Draft(ctx.salutation + ",", core, ask_yes(ctx, ask_en, ask_hi), "binary_yes_no",
                 "Milestone: exact gap computed from trigger values with peer benchmark and review proof; for "
                 "placeholder payloads, celebrates only verifiable merchant stats and fixes a visible leak.",
                 "vera_milestone_v1", levers=["social_proof", "specificity", "goal_gradient"])


def k_dormant(ctx: Ctx) -> Draft:
    days = ctx.P.get("days_since_last_merchant_message")
    last_topic = ctx.P.get("last_topic")
    core = f"it's been {days} days since we last spoke" if days else "it's been a while since we caught up"
    if last_topic:
        core += f" (last time it was about {humanize(last_topic)})"
    core += " — no pitch, just what your numbers say."
    facts = []
    c = ctx.delta.get("calls_pct")
    if isinstance(c, (int, float)) and c < -0.05:
        line = f"Calls to {ctx.name} are down {fmt_pct(c)} this week"
        views = ctx.perf.get("views")
        if views:
            line += f", even though {fmt_int(views)} people viewed your listing in the last 30 days"
        facts.append(line + ".")
    lapsed = ctx.agg.get("lapsed_90d_plus") or ctx.agg.get("lapsed_180d_plus")
    total = ctx.agg.get("total_unique_ytd")
    if lapsed and total:
        window = "90" if ctx.agg.get("lapsed_90d_plus") else "180"
        facts.append(f"And {fmt_int(lapsed)} of your {fmt_int(total)} customers this year haven't been back in {window}+ days.")
    if not facts:
        facts.append(f"Your listing had {fmt_int(ctx.perf.get('views', 0))} views in the last 30 days.")
    core += " " + " ".join(facts)
    if ctx.sub.get("status") == "expired" and ctx.sub.get("days_since_expiry"):
        core += f" With your plan lapsed {ctx.sub['days_since_expiry']} days ago, profile updates are paused too."
    if lapsed:
        ask_en, ask_hi = (f"Want me to draft a short 'we miss you' WhatsApp for those {fmt_int(lapsed)} customers, for you to review?",
                          f"Un {fmt_int(lapsed)} customers ke liye 'we miss you' WhatsApp draft kar doon?")
    else:
        offer = None if ctx.active_offers() else ctx.catalog_offer("Delivery", "Thali", "Haircut", "Trial", "Cleaning", "Check")
        if offer:
            core += " There's also no active offer on your listing to give viewers a reason to call."
            ask_en, ask_hi = (f"Want me to set up '{offer['title']}' from the {ctx.slug} catalog?",
                              f"'{offer['title']}' offer set up kar doon?")
        else:
            ask_en, ask_hi = "Want a quick 3-point health check of your listing?", "Listing ka quick 3-point health check bhej doon?"
    return Draft(ctx.salutation + ",", core, ask_yes(ctx, ask_en, ask_hi), "binary_yes_no",
                 "Re-engagement after dormancy: no re-introduction, leads with one verifiable number (reciprocity), "
                 "loss-framed but non-pushy, single low-effort YES.",
                 "vera_reengage_v1", levers=["reciprocity", "loss_aversion", "low_friction"])


def k_festival(ctx: Ctx) -> Draft:
    fest = ctx.P.get("festival")
    date = ctx.P.get("date")
    days = ctx.P.get("days_until")
    beats = ctx.C.get("seasonal_beats") or []
    peak = next((b for b in beats if "festival" in (b.get("note") or "").lower()), None)
    if fest:
        core = f"{fest} falls on {fmt_date(date)}" if date else f"{fest} is coming up"
        if isinstance(days, int) and days > 45:
            core += f" — {days} days away, so it's too early for a promo, but the right time to plan it."
        elif isinstance(days, int):
            core += f" — {days} days to go."
        else:
            core += "."
        if peak:
            core += f" {peak.get('month_range')} is your category's peak: {peak.get('note')}."
    else:
        core = "a festival window is coming up on our calendar"
        core += (f" — for your category that's when {peak.get('note').split('—')[-1].strip()}." if peak else ".")
    pr = ctx.peer_ratio_line("views")
    c = ctx.delta.get("calls_pct")
    if isinstance(c, (int, float)) and c > 0.05:
        core += f" Momentum is on your side: calls are up {fmt_pct(c)} this week."
    elif pr and not fest:
        core += f" You're well placed: {pr}."
    offers = ctx.active_offers()
    if offers:
        base = offers[-1]["title"]
        ask_en = f"Want me to draft a festive package built on your {base}, ready to open for pre-booking?"
        ask_hi = f"Aapke {base} par ek festive package draft kar doon?"
    else:
        offer = ctx.catalog_offer("Refer", "Membership", "Trial", "Combo", "Thali", "Haircut")
        core += " Right now there's no active offer on your listing to convert that interest."
        ask_en = f"Want me to set up '{offer['title']}' as your festive offer?" if offer else "Want me to draft a festive offer?"
        ask_hi = f"'{offer['title']}' ko festive offer bana doon?" if offer else "Festive offer draft kar doon?"
    return Draft(ctx.salutation + ",", core, ask_yes(ctx, ask_en, ask_hi), "binary_yes_no",
                 "Festival trigger: exact date/days-until from payload (nothing invented for placeholder payloads), "
                 "adds timing judgment from category seasonal beats, and proposes one offer built on real data.",
                 "vera_festival_plan_v1", levers=["timing_judgment", "specificity", "effort_externalization"])


def k_gbp_unverified(ctx: Ctx) -> Draft:
    up = ctx.P.get("estimated_uplift_pct")
    path = ctx.P.get("verification_path")
    core = f"{possessive(ctx.name)} Google profile is still unverified."
    calls = ctx.perf.get("calls")
    if isinstance(up, (int, float)):
        core += f" Verified listings carry an estimated uplift of about {fmt_pct(up)}"
        if isinstance(calls, (int, float)) and calls:
            est = round(calls * (1 + up))
            ctx.d(est)
            core += f" — on your current {fmt_int(calls)} calls a month, that's roughly {fmt_int(est)}"
        core += "."
    if path:
        core += f" Verification is quick: Google confirms by {humanize(path).replace(' or ', ' or a ')}."
    if not ctx.active_offers():
        core += " Once verified, your first offer becomes the next easy win."
    cta = ask_yes(ctx, "Want me to start the verification request and walk you through it?",
                  "Verification request shuru karke step-by-step guide kar doon?")
    return Draft(ctx.salutation + ",", core, cta, "binary_yes_no",
                 "GBP unverified: quantifies the estimated uplift from the trigger against the merchant's own call "
                 "volume (loss aversion), explains the verification path, single YES.",
                 "vera_gbp_verify_v1", levers=["loss_aversion", "specificity", "effort_externalization"])


def k_ipl(ctx: Ctx) -> Draft:
    match, venue, t_iso = ctx.P.get("match"), ctx.P.get("venue"), ctx.P.get("match_time_iso")
    weeknight = ctx.P.get("is_weeknight")
    core = f"{match} tonight" + (f" at {venue}" if venue else "") + (f", {fmt_time(t_iso)}" if t_iso else "") + "."
    item = next((d for d in ctx.C.get("digest") or [] if "ipl" in (d.get("title") or "").lower()), None)
    offers = ctx.active_offers()
    dlv, dine = ctx.agg.get("delivery_orders_30d"), ctx.agg.get("dine_in_orders_30d")
    if weeknight is False:
        if item:
            core += " Before you plan a dine-in promo: " + cite(first_sentence(item.get("summary", "")), item.get("source"))
        if isinstance(dlv, (int, float)) and isinstance(dine, (int, float)):
            total = dlv + dine
            ctx.d(total)
            core += f" So tonight, play delivery — it's already {fmt_int(dlv)} of your {fmt_int(total)} orders this month."
        timed = [o for o in offers if re.search(r"tue|wed|thu", o.get("title", ""), re.I)]
        if timed:
            core += f" Your {timed[0]['title']} doesn't apply on a Saturday, so save it for the next weeknight match."
        neg = ctx.review_theme("neg")
        if neg and "deliver" in (neg.get("theme") or "") and neg.get("occurrences_30d"):
            core += f" With {neg['occurrences_30d']} late-delivery reviews this month, an extra rider for the match window is worth it."
        ask_en, ask_hi = "Want me to draft a match-night delivery post for this evening?", "Aaj shaam ke liye match-night delivery post draft kar doon?"
    else:
        if item:
            core += f" Weeknight matches have been lifting covers ({item.get('source')})."
        combo = ctx.catalog_offer("Match-night")
        ask_en = f"Want me to put up a '{combo['title']}' for tonight?" if combo else "Want me to draft a match-night post?"
        ask_hi = "Match-night combo post kar doon?"
    return Draft(ctx.salutation + ",", core, ask_yes(ctx, ask_en, ask_hi), "binary_yes_no",
                 "IPL trigger interpreted with category data: weekend match -> contrarian delivery-first advice, "
                 "respects the BOGO's Tue-Thu validity, uses the merchant's own order mix; one YES.",
                 "vera_ipl_matchday_v1", levers=["contrarian_judgment", "specificity", "loss_aversion"])


def k_review_theme(ctx: Ctx) -> Draft:
    theme, occ, trend, quote = (ctx.P.get("theme"), ctx.P.get("occurrences_30d"), ctx.P.get("trend"),
                                ctx.P.get("common_quote"))
    core = f"{occ} reviews in the last 30 days mention {humanize(theme)}" if occ else f"a review pattern is emerging around {humanize(theme)}"
    if trend:
        core += f", and the trend is {trend}"
    core += "." + (f" Typical line: “{quote}”." if quote else "")
    pos = ctx.review_theme("pos")
    if pos and pos.get("theme") != theme and pos.get("occurrences_30d"):
        core += f" The good news: {pos['occurrences_30d']} reviews praise your {humanize(pos.get('theme'))}, so this is fixable, not structural."
    core += " A calm public reply to each + one operational fix usually stops it spreading."
    return Draft(ctx.salutation + ",", core,
                 ask_yes(ctx, "Want me to draft the replies for you to approve?", "Replies draft kar doon, aap approve kar dena?"),
                 "binary_yes_no",
                 "Review theme from trigger with exact count and quote; balanced with positive theme; offers drafted replies.",
                 "vera_review_theme_v1", levers=["loss_aversion", "specificity", "effort_externalization"])


def k_renewal(ctx: Ctx) -> Draft:
    days = ctx.P.get("days_remaining") or ctx.sub.get("days_remaining")
    plan = ctx.P.get("plan") or ctx.sub.get("plan")
    amt = ctx.P.get("renewal_amount")
    core = f"your {plan or ''} plan renews in {days} days".replace("  ", " ") + (f" ({fmt_inr(amt)})" if amt else "") + "."
    c = ctx.delta.get("calls_pct")
    if isinstance(c, (int, float)) and c < -0.1:
        core += (f" Straight talk before you decide: calls are down {fmt_pct(c)} this week, so the next 30 days matter more "
                 f"than usual.")
    if ctx.ident.get("verified") is False:
        core += " Renewing keeps posts and profile fixes running — including getting your listing verified."
    return Draft(ctx.salutation + ",", core,
                 ask_yes(ctx, "Want me to share exactly what I'd fix in the first 2 weeks after renewal?",
                         "Renewal ke baad pehle 2 hafton ka plan bhej doon?"),
                 "binary_yes_no", "Renewal due: exact days/amount from trigger, honest performance context, value-first CTA.",
                 "vera_renewal_v1", levers=["loss_aversion", "specificity"])


def k_winback_merchant(ctx: Ctx) -> Draft:
    days = ctx.P.get("days_since_expiry")
    dip = ctx.P.get("perf_dip_pct")
    added = ctx.P.get("lapsed_customers_added_since_expiry")
    core = f"it's been {days} days since your plan lapsed." if days else "your plan has lapsed."
    if isinstance(dip, (int, float)):
        core += f" Since then calls/views are down about {fmt_pct(dip)}"
        if added:
            core += f" and {added} more customers have slipped into the lapsed list"
        core += "."
    return Draft(ctx.salutation + ",", core,
                 ask_yes(ctx, "Want me to show what restarting would fix first?", "Restart karne par pehle kya fix hoga, dikha doon?"),
                 "binary_yes_no", "Winback: quantified cost of the lapse from trigger payload; low-pressure CTA.",
                 "vera_winback_v1", levers=["loss_aversion", "specificity"])


def k_seasonal_dip(ctx: Ctx) -> Draft:
    metric, dpct = ctx.P.get("metric"), ctx.P.get("delta_pct")
    core = f"{metric} are down {fmt_pct(dpct)} this week" if metric and isinstance(dpct, (int, float)) else "traffic is down this week"
    core += " — and that's expected, not a problem."
    beat = next((b for b in ctx.C.get("seasonal_beats") or [] if "acquisition" in (b.get("note") or "")), None)
    item = ctx.digest_by_kind("seasonal")
    if beat:
        core += f" {beat.get('month_range')} is the {beat.get('note')}."
    if item and item.get("actionable"):
        core += f" Practical move: {item['actionable'][0].lower() + item['actionable'][1:]}."
    members = ctx.agg.get("total_active_members")
    churn, peer_churn = ctx.agg.get("monthly_churn_pct"), ctx.peer.get("monthly_churn_pct")
    if members and isinstance(churn, (int, float)):
        at_risk = round(members * churn)
        ctx.d(at_risk)
        core += f" The real lever now is retention: at {fmt_pct(churn)} monthly churn"
        if isinstance(peer_churn, (int, float)):
            core += f" ({ctx.peer_label} average {fmt_pct(peer_churn)})"
        core += f", about {at_risk} of your {fmt_int(members)} members could walk this month."
    return Draft(ctx.salutation + ",", core,
                 ask_yes(ctx, "Want me to draft a 4-week attendance challenge to keep them through the lull?",
                         "Members ke liye 4-week attendance challenge draft kar doon?"),
                 "binary_yes_no",
                 "Seasonal dip reframed with category seasonal data (anxiety pre-emption) and a retention number "
                 "computed from the merchant's own churn and member count.",
                 "vera_seasonal_dip_v1", levers=["reframe", "specificity", "loss_aversion"])


def k_supply_alert(ctx: Ctx) -> Draft:
    mol, batches, mfr = ctx.P.get("molecule"), ctx.P.get("affected_batches") or [], ctx.P.get("manufacturer")
    item = ctx.digest_item(ctx.P.get("alert_id"))
    core = f"urgent: voluntary recall on {mol}" + (f" batches {', '.join(batches)}" if batches else "") + (f" ({mfr})" if mfr else "") + "."
    if item:
        core += f" {item.get('summary', '').replace('(numbers in alert)', '').strip()}"
        if item.get("source"):
            core += f" ({item['source']})"
    chronic = ctx.agg.get("chronic_rx_count")
    core += " Step 1: pull those batches from the shelf."
    if chronic:
        core += f" Step 2: I filter your {fmt_int(chronic)} chronic-Rx customers for recent {mol} dispenses and draft their replacement note."
    return Draft(ctx.salutation + ",", core,
                 ask_yes(ctx, "Want me to run that filter now?", "Filter abhi chala doon?"), "binary_yes_no",
                 "Supply/recall alert: batch numbers and manufacturer from trigger, risk framing from the CDSCO digest "
                 "item, merchant's chronic-Rx base; urgent but not alarmist.",
                 "vera_supply_alert_v1", levers=["urgency", "specificity", "effort_externalization"])


def k_category_seasonal(ctx: Ctx) -> Draft:
    trends = ctx.P.get("trends") or []
    ups, downs = [], []
    for t in trends:
        m = re.match(r"^(.*)_demand_([+-]\d+)$", str(t))
        if not m:
            continue
        label, val = humanize(m.group(1)), int(m.group(2))
        (ups if val > 0 else downs).append(f"{label} {'+' if val > 0 else ''}{val}%")
    season = humanize(ctx.P.get("season") or "seasonal")
    item = ctx.digest_by_kind("seasonal")
    core = f"the {season} demand shift is showing up"
    if ups:
        core += ": " + ", ".join(ups)
    if downs:
        core += ", while " + ", ".join(downs)
    core += "."
    if item and item.get("source"):
        core = core[:-1] + f" ({item['source']})."
    if ctx.P.get("shelf_action_recommended") and item and item.get("actionable"):
        core += f" Worth a quick shelf reset this week: {item['actionable'][0].lower() + item['actionable'][1:]}."
    rep = ctx.agg.get("repeat_customer_pct")
    dl = next((o["title"] for o in ctx.active_offers() if "deliver" in o["title"].lower()), None)
    if isinstance(rep, (int, float)):
        core += f" With {fmt_pct(rep)} of your customers buying repeatedly, a short 'summer essentials' WhatsApp"
        core += f" with your {dl} can move stock without discounting." if dl else " can move stock without discounting."
    return Draft(ctx.salutation + ",", core,
                 ask_yes(ctx, "Want me to draft that WhatsApp?", "Woh WhatsApp draft kar doon?"), "binary_yes_no",
                 "Category seasonal shift: exact demand deltas from trigger + cited aggregate, concrete shelf action, "
                 "leverages merchant's repeat rate and existing delivery offer.",
                 "vera_seasonal_shift_v1", levers=["specificity", "effort_externalization"])


def k_generic(ctx: Ctx) -> Draft:
    kind = humanize(ctx.T.get("kind") or "update")
    core = f"a {kind} signal just came up for {ctx.name}."
    pr = ctx.peer_ratio_line("views")
    if pr:
        core += f" For context: {pr}."
    offer = ctx.active_offers()[0]["title"] if ctx.active_offers() else None
    ask_en = f"Want me to draft a post around your {offer}?" if offer else "Want a 3-point breakdown of what to do about it?"
    return Draft(ctx.salutation + ",", core, ask_yes(ctx, ask_en, "Breakdown bhej doon?"), "binary_yes_no",
                 f"Unrecognised trigger kind '{ctx.T.get('kind')}': kept to verifiable merchant facts only.",
                 "vera_generic_update_v1", levers=["specificity"])


# ============================================================== customer-facing kinds
def _greet(ctx: Ctx, name: Optional[str] = None) -> str:
    name = name if name is not None else _cust_name(ctx)
    if ctx.cx_lang == "hi":
        return f"Namaste {name} ji," if name else "Namaste,"
    return f"Hi {name}," if name else "Hi,"


def _cust_name(ctx: Ctx) -> str:
    n = ((ctx.K or {}).get("identity") or {}).get("name") or ""
    n = re.sub(r"\(.*?\)", "", n).strip()
    return "" if n.startswith("(") or "walk-in" in n.lower() else n


def _from(ctx: Ctx) -> str:
    sender = ctx.sender
    if ctx.cx_lang in ("hi", "mix"):
        return f"{sender} se."
    return f"{sender} here."


def _rel(ctx: Ctx) -> dict:
    return (ctx.K or {}).get("relationship") or {}


def c_recall(ctx: Ctx) -> Draft:
    rel = _rel(ctx)
    svc = humanize(ctx.P.get("service_due"))
    last = ctx.P.get("last_service_date") or rel.get("last_visit")
    slots = ctx.P.get("available_slots") or []
    offer = next((o["title"] for o in ctx.active_offers()
                  if svc and any(w in o["title"].lower() for w in svc.lower().split() if len(w) > 4)), None)
    price = _price_of(offer) if offer else None
    lang = ctx.cx_lang
    if svc:
        core = (f"Aapki {svc} recall due hai" if lang != "en" else f"your {svc} recall is due")
        if last:
            core += (f" — last visit {fmt_date(last)} ko hui thi." if lang != "en" else f" — your last visit was on {fmt_date(last)}.")
        else:
            core += "."
    else:
        visits = rel.get("visits_total")
        core = (f"aapki last visit {fmt_date(last)} ko thi" if lang != "en" else f"it's been a while since your last visit on {fmt_date(last)}") if last else (
            "kaafi time ho gaya" if lang != "en" else "it's been a while since your last visit")
        if visits:
            core += (f" — {visits} visits ke baad aapko miss kar rahe hain." if lang != "en"
                     else f" — after {visits} visits with us, we'd love to keep you on track.")
        else:
            core += "."
    if slots:
        labels = [s.get("label") for s in slots[:2] if s.get("label")]
        pref = humanize(((ctx.K or {}).get("preferences") or {}).get("preferred_slots"))
        pref = re.sub(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
                      lambda m: m.group(1).capitalize(), pref.lower())
        if lang == "en":
            if len(labels) == 1:
                core += f" We've kept a {pref + ' ' if pref else ''}slot for you: {labels[0]}."
            else:
                core += f" We've kept {len(labels)} {pref + ' ' if pref else ''}slots for you: " + " or ".join(labels) + "."
        else:
            if len(labels) == 1:
                core += f" Aapke liye ek {pref + ' ' if pref else ''}slot ready hai: {labels[0]}."
            else:
                core += f" Aapke liye {len(labels)} {pref + ' ' if pref else ''}slots ready hain: " + " ya ".join(labels) + "."
        if price:
            core += (f" Cleaning {fmt_inr(price)} mein." if lang != "en" else f" Cleaning is {fmt_inr(price)}.")
        if len(labels) == 1:
            cta = ("Reply YES to book it, or tell us a time that works." if lang == "en"
                   else "Book karne ke liye YES likhiye, ya koi aur time bata dijiye.")
            cta_type = "binary_confirm_cancel"
        elif lang == "en":
            cta = "Reply 1 for the first slot, 2 for the second, or tell us a time that works."
            cta_type = "multi_choice_slot"
        else:
            cta = "Reply 1 pehle slot ke liye, 2 doosre ke liye, ya koi aur time bata dijiye."
            cta_type = "multi_choice_slot"
    else:
        extra = next((o["title"] for o in ctx.active_offers() if "free" in o["title"].lower()), None)
        if extra:
            core += (f" Wapas aane par {extra} available hai." if lang != "en"
                     else f" When you're back, a {extra} is on us so you can see where you stand.")
        cta = ("Reply YES aur hum is hafte ke slots bhej denge." if lang != "en"
               else "Reply YES and we'll share this week's slots.")
        cta_type = "binary_yes_no"
    return Draft(_greet(ctx) + " " + _from(ctx), core, cta, cta_type,
                 "Customer recall on the merchant's behalf: consent verified, uses only the trigger's service/slots and "
                 "the customer's real last-visit date; honours language preference; slot CTA for booking flows.",
                 "merchant_recall_reminder_v1", send_as="merchant_on_behalf", levers=["specificity", "low_friction"])


def c_appointment(ctx: Ctx) -> Draft:
    lang = ctx.cx_lang
    t_iso = ctx.P.get("appointment_iso") or ctx.P.get("slot_iso")
    when = f" ({fmt_date(t_iso, with_dow=True)}, {fmt_time(t_iso)})" if t_iso else ""
    if lang == "hi":
        core = f"Kal aapka appointment hai{when} — bas yaad dila rahe the. 🙂"
        cta = "Confirm karne ke liye YES likhiye, ya time badalna ho to bata dijiye — hum naya slot rakh denge."
    elif lang == "mix":
        core = f"Kal aapka appointment hai{when} — just a quick reminder. 🙂"
        cta = "Reply YES to confirm, ya time change karna ho to bata dijiye."
    else:
        core = f"Just a reminder that your appointment with us is tomorrow{when}. 🙂"
        cta = "Reply YES to confirm, or tell us if you'd like to reschedule and we'll find you another slot."
    return Draft(_greet(ctx) + " " + _from(ctx), core, cta, "binary_confirm_cancel",
                 "Appointment reminder on the merchant's behalf; no time is stated unless present in the trigger "
                 "(placeholder payload); confirm/reschedule CTA in the customer's preferred language.",
                 "merchant_appointment_reminder_v1", send_as="merchant_on_behalf", levers=["low_friction"])


def c_refill(ctx: Ctx) -> Draft:
    lang = ctx.cx_lang
    mols = ctx.P.get("molecule_list") or []
    runs_out = ctx.P.get("stock_runs_out_iso")
    last = ctx.P.get("last_refill")
    prefs = (ctx.K or {}).get("preferences") or {}
    ident = (ctx.K or {}).get("identity") or {}
    via_family = "via" in str(prefs.get("channel", ""))
    name = _cust_name(ctx)
    honorific = (re.sub(r"^(Mr\.|Mrs\.|Ms\.)\s*", "", name) + " ji") if name else ""
    offers = ctx.active_offers()
    senior = next((o["title"] for o in offers if "senior" in o["title"].lower()), None)
    delivery = next((o["title"] for o in offers if "deliver" in o["title"].lower()), None)
    if mols:
        if lang in ("hi", "mix"):
            who = honorific if via_family else "Aapki"
            core = f"{who}{' ki' if via_family else ''} {len(mols)} regular medicines — {', '.join(mols)} —"
            core += f" {fmt_date(runs_out)} ko khatam hone wali hain" if runs_out else " ka refill due hai"
            core += f" (last refill {fmt_date(last)})." if last else "."
            core += " Same dose ka pack ready rakh sakte hain."
            if senior and ident.get("senior_citizen"):
                core += f" {senior} lagega"
                core += f", aur {delivery.replace('Free Home Delivery', 'free home delivery')} saved address par." if delivery and prefs.get("delivery_address") == "saved" else "."
            recall = next((d for d in ctx.C.get("digest") or [] if d.get("kind") == "alert"
                           and any(m.lower() in (d.get("title") or "").lower() for m in mols)), None)
            if recall:
                mol = next(m for m in mols if m.lower() in recall["title"].lower())
                core += f" {mol.capitalize()} ka batch hum current recall list se check karke hi denge."
            cta = "Dispatch karne ke liye CONFIRM likhiye; dose mein koi badlav ho to pehle bata dijiye."
        else:
            core = f"your regular medicines ({', '.join(mols)}) are due for a refill"
            core += f" — current stock runs out on {fmt_date(runs_out)}." if runs_out else "."
            core += " We can keep the same pack ready."
            if delivery:
                core += f" {delivery} applies."
            cta = "Reply CONFIRM to have it prepared, or let us know if anything has changed in your prescription."
        cta_type = "binary_confirm_cancel"
    else:  # pragma: no cover - routed to m_data_gap() before reaching here
        owner = ctx.owner
        if lang in ("hi", "mix"):
            core = "hamare records ke hisaab se aapka prescription refill due hai."
            cta = "Reply YES aur hamari team aapko call karke arrange kar degi."
        else:
            core = "our records show your prescription refill is due."
            if owner:
                core += f" If anything has changed since your last visit, {owner} can review it first."
            cta = "Reply YES and our team will call you to arrange it."
        cta_type = "binary_yes_no"
    greet = "Namaste 🙏" if (lang in ("hi", "mix") and via_family) else _greet(ctx)
    return Draft(greet + " " + _from(ctx), core, cta, cta_type,
                 "Chronic refill on the merchant's behalf: consent covers refill reminders; molecules/dates only from the "
                 "trigger (none guessed for placeholder payloads); applies the merchant's real senior/delivery offers; "
                 "no dosing advice.",
                 "merchant_refill_reminder_v1", send_as="merchant_on_behalf", levers=["specificity", "low_friction"])


def c_lapsed(ctx: Ctx) -> Draft:
    lang = ctx.cx_lang
    rel = _rel(ctx)
    days = ctx.P.get("days_since_last_visit")
    focus = ctx.P.get("previous_focus") or ((ctx.K or {}).get("preferences") or {}).get("training_focus")
    months = ctx.P.get("previous_membership_months")
    visits = rel.get("visits_total")
    last = rel.get("last_visit")
    owner = ctx.owner
    opener = _greet(ctx).rstrip(",") + " 👋 " + (f"{owner} from {ctx.sender} here." if owner and lang == "en" and ctx.slug == "gyms" else _from(ctx))
    if lang == "en":
        if days:
            weeks = round(days / 7)
            ctx.d(weeks)
            core = f"it's been about {weeks} weeks since your last session — completely normal, life gets busy, no judgment."
        elif last:
            core = f"we haven't seen you since your last visit on {fmt_date(last)}"
            core += f" — after {visits} visits with us, we'd love to have you back." if visits else "."
        else:
            core = "it's been a while — we'd love to have you back."
        if months and not visits:
            core += f" You put in {months} solid months with us."
        offer = next((o["title"] for o in ctx.active_offers() if any(w in o["title"].lower() for w in ("free", "trial", "first"))), None)
        pref = humanize(((ctx.K or {}).get("preferences") or {}).get("preferred_slots"))
        if offer and focus:
            core += f" Since {humanize(focus)} was your focus, an easy way back: {offer}, no commitment."
        elif offer:
            core += f" An easy way back: {offer}, no commitment."
        elif ctx.slug == "dentists":
            core += " A routine check-up is a simple next step."
        elif ctx.slug == "pharmacies":
            core += " If you need any regular medicines or essentials, just send us your list."
        if pref and offer:
            core += f" We can keep it to {pref} slots like before."
        cta = "Want us to hold a spot for you this week? Reply YES." if ctx.slug in ("gyms", "salons", "dentists") else \
              "Reply YES and we'll have everything ready."
    else:
        core = (f"aapki last visit {fmt_date(last)} ko thi" if last else "kaafi time ho gaya")
        core += f" — {visits} visits ke baad aapko miss kar rahe hain. 🙂" if visits else " — aapko miss kar rahe hain. 🙂"
        if ctx.slug == "pharmacies":
            core += " Regular medicines ya health essentials chahiye hon to bas list WhatsApp kar dijiye, hum ready rakh denge."
        elif ctx.active_offers():
            core += f" Wapas aane par {ctx.active_offers()[0]['title']} available hai."
        cta = "Reply YES to get started." if lang == "mix" else "Shuru karne ke liye YES likhiye."
    return Draft(opener, core, cta, "binary_yes_no",
                 "Lapsed-customer winback on the merchant's behalf: warm, no-shame tone; references only real visit "
                 "history/focus; merchant's actual offers; single YES; language preference honoured.",
                 "merchant_winback_v1", send_as="merchant_on_behalf", levers=["warmth", "low_friction", "no_commitment"])


def c_trial_followup(ctx: Ctx) -> Draft:
    opts = ctx.P.get("next_session_options") or []
    trial = ctx.P.get("trial_date")
    raw = ((ctx.K or {}).get("identity") or {}).get("name") or ""
    parent = re.search(r"parent:\s*([^)]+)", raw)
    child = _cust_name(ctx)
    opener = (f"Hi {parent.group(1).strip()}," if parent else _greet(ctx)) + " " + f"{ctx.sender} here."
    core = (f"thank you for bringing {child} for the trial" if parent else "thanks for coming in for the trial")
    core += f" on {fmt_date(trial)}." if trial else "."
    if opts:
        core += f" The next session is {opts[0].get('label')}."
    return Draft(opener, core, "Want us to save a spot? Reply YES.", "binary_yes_no",
                 "Trial follow-up to parent (consent: program updates); next session from trigger payload.",
                 "merchant_trial_followup_v1", send_as="merchant_on_behalf", levers=["low_friction", "specificity"])


def c_wedding(ctx: Ctx) -> Draft:
    wd, days, nxt = ctx.P.get("wedding_date"), ctx.P.get("days_to_wedding"), ctx.P.get("next_step_window_open")
    trial = ctx.P.get("trial_completed")
    core = f"{days} days to your wedding on {fmt_date(wd)}" if days and wd else "your wedding is coming up"
    if nxt:
        core += f" — this is the right window to start the {humanize(nxt).replace('30day', '30-day')}"
    core += "."
    if trial:
        core += f" It builds on your bridal trial from {fmt_date(trial)}."
    pref = humanize(((ctx.K or {}).get("preferences") or {}).get("preferred_slots"))
    cta = f"Want us to hold a {pref} slot for your first session? Reply YES." if pref else "Want us to hold a slot? Reply YES."
    return Draft(_greet(ctx).rstrip(",") + " 💍 " + _from(ctx), core, cta, "binary_yes_no",
                 "Bridal follow-up on merchant's behalf with exact countdown; no invented package price.",
                 "merchant_bridal_followup_v1", send_as="merchant_on_behalf", levers=["timing", "specificity"])


def c_generic(ctx: Ctx) -> Draft:
    core = "we wanted to check in."
    offer = ctx.active_offers()[0]["title"] if ctx.active_offers() else None
    if offer:
        core += f" {offer} is available right now."
    return Draft(_greet(ctx) + " " + _from(ctx), core, "Reply YES if you'd like us to set something up.", "binary_yes_no",
                 f"Customer-facing fallback for kind '{ctx.T.get('kind')}'; facts limited to merchant offers.",
                 "merchant_generic_v1", send_as="merchant_on_behalf")


def m_data_gap(ctx: Ctx, missing: str) -> Draft:
    """Customer trigger whose essential details are missing: ask the merchant instead of messaging blind."""
    name = _cust_name(ctx) or "a customer"
    rel = _rel(ctx)
    kind = re.sub(r"\s+due$", "", humanize(ctx.T.get("kind")))
    facts = []
    if rel.get("visits_total"):
        facts.append(f"{rel['visits_total']} visits")
    if rel.get("last_visit"):
        facts.append(f"last on {fmt_date(rel['last_visit'])}")
    if rel.get("lifetime_value"):
        facts.append(f"{fmt_inr(rel['lifetime_value'])} lifetime")
    core = f"{name}" + (f" ({', '.join(facts)})" if facts else "") + f" is flagged for a {kind} reminder"
    core += f", but there's no {missing} on file, so I haven't messaged them — a vague reminder from {ctx.name} would do more harm than good."
    return Draft(ctx.salutation + ",", core,
                 ask_yes(ctx, f"Want me to send {name} a short check-in from {ctx.name} instead, asking if they need anything?",
                         f"{name} ko {ctx.name} ki taraf se ek chhota check-in bhej doon?"),
                 "binary_yes_no",
                 f"Customer-scoped {ctx.T.get('kind')} trigger with no {missing} in the payload: refusing to guess "
                 f"clinical/prescription details; routing the decision to the merchant with the customer's real history.",
                 "vera_customer_data_gap_v1", send_as="vera", levers=["decision_quality", "trust"])


def m_consent_blocked(ctx: Ctx, why: str) -> Draft:
    """Customer trigger without valid consent: route to the merchant instead of messaging the customer."""
    name = _cust_name(ctx) or "a customer"
    kind = humanize(ctx.T.get("kind"))
    rel = _rel(ctx)
    core = f"{name} is flagged for a {kind}"
    if rel.get("last_visit"):
        core += f" (last visit {fmt_date(rel['last_visit'])}"
        core += f", {rel['visits_total']} visits)" if rel.get("visits_total") else ")"
    core += ", but I don't have their consent on file for this kind of message, so I haven't contacted them."
    return Draft(ctx.salutation + ",", core,
                 ask_yes(ctx, "Want me to draft a note you can send personally instead?", "Aap khud bhej sakein, aisa note draft kar doon?"),
                 "binary_yes_no", f"Consent check failed ({why}); no customer outreach — merchant decides.",
                 "vera_consent_check_v1", send_as="vera", levers=["compliance"])


MERCHANT_KINDS: dict[str, Callable[[Ctx], Draft]] = {
    "research_digest": k_research_digest, "category_research_digest_release": k_research_digest,
    "research_digest_release": k_research_digest,
    "regulation_change": k_regulation_change, "cde_opportunity": k_cde_opportunity,
    "competitor_opened": k_competitor_opened, "curious_ask_due": k_curious_ask,
    "active_planning_intent": k_active_planning, "perf_dip": k_perf_dip, "perf_spike": k_perf_spike,
    "milestone_reached": k_milestone, "dormant_with_vera": k_dormant, "festival_upcoming": k_festival,
    "gbp_unverified": k_gbp_unverified, "ipl_match_today": k_ipl, "review_theme_emerged": k_review_theme,
    "renewal_due": k_renewal, "winback_eligible": k_winback_merchant, "seasonal_perf_dip": k_seasonal_dip,
    "supply_alert": k_supply_alert, "category_seasonal": k_category_seasonal,
}
CUSTOMER_KINDS: dict[str, Callable[[Ctx], Draft]] = {
    "recall_due": c_recall, "appointment_tomorrow": c_appointment, "chronic_refill_due": c_refill,
    "customer_lapsed_soft": c_lapsed, "customer_lapsed_hard": c_lapsed, "trial_followup": c_trial_followup,
    "wedding_package_followup": c_wedding,
}


def suppression_key(trigger: dict) -> str:
    sk = trigger.get("suppression_key")
    if sk:
        return sk
    raw = f"{trigger.get('kind')}:{trigger.get('merchant_id')}:{trigger.get('customer_id') or ''}:{trigger.get('id')}"
    return raw


def draft_for(ctx: Ctx) -> tuple[Draft, dict]:
    """Pick the composer for this trigger. Returns (draft, meta) where meta records routing decisions."""
    kind = ctx.T.get("kind") or ""
    meta: dict = {"kind": kind}
    if ctx.K is not None:
        ok, why = consent_ok(ctx.K, kind)
        meta["consent"] = why
        if not ok:
            meta["routed"] = "consent_blocked"
            return m_consent_blocked(ctx, why), meta
        if kind == "chronic_refill_due" and not ctx.P.get("molecule_list"):
            meta["routed"] = "data_gap"
            return m_data_gap(ctx, "prescription detail"), meta
        fn = CUSTOMER_KINDS.get(kind, c_generic)
        return fn(ctx), meta
    fn = MERCHANT_KINDS.get(kind, k_generic)
    return fn(ctx), meta


def stable_hash(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:8]
