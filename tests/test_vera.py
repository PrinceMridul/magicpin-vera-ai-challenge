"""End-to-end and unit tests for Vera. Run: python -m pytest -q"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

import config  # noqa: E402
import llm  # noqa: E402
from app import app  # noqa: E402
from bot import compose, compose_full  # noqa: E402
from context_store import STORE  # noqa: E402
from validators import context_numbers, ungrounded_numbers, validate_output  # noqa: E402

DS = ROOT / "dataset"
if not (DS / "merchants_seed.json").exists():
    pytest.skip("challenge dataset not present: copy the official challenge pack's dataset/ into the repo root "
                "(see README > Reproduce)", allow_module_level=True)


def _load_seed():
    cats = {json.load(open(f, encoding="utf-8"))["slug"]: json.load(open(f, encoding="utf-8"))
            for f in (DS / "categories").glob("*.json")}
    m = {x["merchant_id"]: x for x in json.load(open(DS / "merchants_seed.json", encoding="utf-8"))["merchants"]}
    c = {x["customer_id"]: x for x in json.load(open(DS / "customers_seed.json", encoding="utf-8"))["customers"]}
    t = {x["id"]: x for x in json.load(open(DS / "triggers_seed.json", encoding="utf-8"))["triggers"]}
    return cats, m, c, t


CATS, MERCH, CUST, TRIG = _load_seed()
NOW = "2026-04-26T10:30:00Z"


@pytest.fixture()
def client():
    STORE.reset()
    return TestClient(app)


def push(client, scope, cid, payload, version=1):
    return client.post("/v1/context", json={"scope": scope, "context_id": cid, "version": version,
                                            "payload": payload, "delivered_at": NOW})


def load_base(client):
    for slug, cat in CATS.items():
        assert push(client, "category", slug, cat).status_code == 200
    for mid, m in MERCH.items():
        assert push(client, "merchant", mid, m).status_code == 200
    for cid, c in CUST.items():
        assert push(client, "customer", cid, c).status_code == 200


# ------------------------------------------------------------------ endpoints
def test_healthz_metadata(client):
    r = client.get("/v1/healthz").json()
    assert r["status"] == "ok" and r["contexts_loaded"] == {"category": 0, "merchant": 0, "customer": 0, "trigger": 0}
    md = client.get("/v1/metadata").json()
    for k in ("team_name", "team_members", "model", "approach", "contact_email", "version", "submitted_at"):
        assert k in md


def test_context_versioning(client):
    m = copy.deepcopy(MERCH["m_001_drmeera_dentist_delhi"])
    r = push(client, "merchant", m["merchant_id"], m)
    assert r.status_code == 200 and r.json()["accepted"] is True and r.json()["ack_id"]
    # same version again -> 409 stale
    r = push(client, "merchant", m["merchant_id"], m)
    assert r.status_code == 409 and r.json() == {"accepted": False, "reason": "stale_version", "current_version": 1}
    # higher version replaces
    m2 = copy.deepcopy(m)
    m2["performance"]["views"] = 2580
    assert push(client, "merchant", m["merchant_id"], m2, version=2).status_code == 200
    assert STORE.get("merchant", m["merchant_id"])["performance"]["views"] == 2580
    # older version afterwards -> 409, value unchanged
    r = push(client, "merchant", m["merchant_id"], m, version=1)
    assert r.status_code == 409 and r.json()["current_version"] == 2
    assert STORE.get("merchant", m["merchant_id"])["performance"]["views"] == 2580


def test_context_malformed(client):
    r = client.post("/v1/context", json={"scope": "weather", "context_id": "x", "version": 1, "payload": {}})
    assert r.status_code == 400 and r.json()["reason"] == "invalid_scope"
    r = client.post("/v1/context", json={"scope": "merchant", "context_id": "x", "version": "one", "payload": {}})
    assert r.status_code == 400


def test_full_warmup_counts(client):
    load_base(client)
    counts = client.get("/v1/healthz").json()["contexts_loaded"]
    assert counts == {"category": 5, "merchant": 10, "customer": 15, "trigger": 0}


# ------------------------------------------------------------------ tick
def test_tick_research_digest_flow(client):
    load_base(client)
    push(client, "trigger", "trg_001_research_digest_dentists", TRIG["trg_001_research_digest_dentists"])
    r = client.post("/v1/tick", json={"now": NOW, "available_triggers": ["trg_001_research_digest_dentists"]}).json()
    assert len(r["actions"]) == 1
    a = r["actions"][0]
    assert a["merchant_id"] == "m_001_drmeera_dentist_delhi" and a["send_as"] == "vera" and a["customer_id"] is None
    assert a["suppression_key"] == "research:dentists:2026-W17"
    assert a["body"].startswith("Dr. Meera") and "JIDA Oct 2026" in a["body"] and "2,100" in a["body"]
    assert a["cta"] in {"open_ended", "binary_yes_no"} and a["template_name"] and len(a["template_params"]) == 3
    # dedup: same trigger again in a later tick -> nothing
    r2 = client.post("/v1/tick", json={"now": "2026-04-26T10:35:00Z",
                                       "available_triggers": ["trg_001_research_digest_dentists"]}).json()
    assert r2["actions"] == []


def test_tick_expired_trigger_uses_simulated_now(client):
    load_base(client)
    push(client, "trigger", "trg_010_ipl_match_delhi", TRIG["trg_010_ipl_match_delhi"])
    late = client.post("/v1/tick", json={"now": "2026-04-27T10:00:00Z", "available_triggers": ["trg_010_ipl_match_delhi"]})
    assert late.json()["actions"] == []
    ok = client.post("/v1/tick", json={"now": "2026-04-26T08:00:00Z", "available_triggers": ["trg_010_ipl_match_delhi"]})
    assert len(ok.json()["actions"]) == 1


def test_tick_missing_context_and_unknown_trigger(client):
    push(client, "trigger", "trg_001_research_digest_dentists", TRIG["trg_001_research_digest_dentists"])
    r = client.post("/v1/tick", json={"now": NOW, "available_triggers": ["trg_001_research_digest_dentists", "nope"]})
    assert r.status_code == 200 and r.json()["actions"] == []


def test_tick_customer_trigger_and_consent(client):
    load_base(client)
    push(client, "trigger", "trg_003_recall_due_priya", TRIG["trg_003_recall_due_priya"])
    a = client.post("/v1/tick", json={"now": NOW, "available_triggers": ["trg_003_recall_due_priya"]}).json()["actions"][0]
    assert a["send_as"] == "merchant_on_behalf" and a["customer_id"] == "c_001_priya_for_m001"
    assert "Wed 5 Nov, 6pm" in a["body"] and a["cta"] == "multi_choice_slot"


def test_customer_without_consent_is_not_messaged():
    trig = dict(TRIG["trg_003_recall_due_priya"], customer_id="c_015_anonymous_for_m010",
                merchant_id="m_010_sunrisepharm_pharmacy_lucknow")
    out = compose_full(CATS["pharmacies"], MERCH["m_010_sunrisepharm_pharmacy_lucknow"], trig,
                       CUST["c_015_anonymous_for_m010"], use_llm=False)
    assert out["send_as"] == "vera" and "consent" in out["body"]


def test_customer_merchant_mismatch_is_rejected(client):
    load_base(client)
    bad = dict(TRIG["trg_003_recall_due_priya"], id="trg_bad", customer_id="c_013_grandfather_for_m009")
    push(client, "trigger", "trg_bad", bad)
    assert client.post("/v1/tick", json={"now": NOW, "available_triggers": ["trg_bad"]}).json()["actions"] == []


def test_category_mismatch_is_rejected(client):
    load_base(client)
    bad = copy.deepcopy(TRIG["trg_001_research_digest_dentists"])
    bad["id"], bad["merchant_id"] = "trg_bad_cat", "m_003_studio11_salon_hyderabad"
    push(client, "trigger", "trg_bad_cat", bad)
    assert client.post("/v1/tick", json={"now": NOW, "available_triggers": ["trg_bad_cat"]}).json()["actions"] == []


def test_new_context_version_is_used(client):
    load_base(client)
    m = copy.deepcopy(MERCH["m_002_bharat_dentist_mumbai"])
    m["performance"]["delta_7d"]["views_pct"] = -0.41
    push(client, "merchant", m["merchant_id"], m, version=2)
    push(client, "trigger", "trg_004_perf_dip_bharat", TRIG["trg_004_perf_dip_bharat"])
    a = client.post("/v1/tick", json={"now": NOW, "available_triggers": ["trg_004_perf_dip_bharat"]}).json()["actions"][0]
    assert "41%" in a["body"] and "22%" not in a["body"]


def test_new_digest_item_is_used(client):
    load_base(client)
    cat = copy.deepcopy(CATS["dentists"])
    cat["digest"].append({"id": "d_new_item", "kind": "research", "title": "New bruxism splint trial",
                          "source": "IJDR Nov 2026, p.3", "trial_n": 640, "summary": "Night splints cut wear 21%."})
    push(client, "category", "dentists", cat, version=2)
    trig = dict(TRIG["trg_001_research_digest_dentists"], id="trg_new", suppression_key="research:new",
                payload={"category": "dentists", "top_item_id": "d_new_item"})
    push(client, "trigger", "trg_new", trig)
    a = client.post("/v1/tick", json={"now": NOW, "available_triggers": ["trg_new"]}).json()["actions"][0]
    assert "IJDR Nov 2026" in a["body"] and "640" in a["body"]


def test_one_merchant_message_per_tick(client):
    load_base(client)
    for tid in ("trg_001_research_digest_dentists", "trg_002_compliance_dci_radiograph", "trg_023_competitor_opened_dentist"):
        push(client, "trigger", tid, TRIG[tid])
    acts = client.post("/v1/tick", json={"now": NOW, "available_triggers": [
        "trg_001_research_digest_dentists", "trg_002_compliance_dci_radiograph", "trg_023_competitor_opened_dentist"]}).json()["actions"]
    assert len(acts) == 1 and acts[0]["trigger_id"] == "trg_002_compliance_dci_radiograph"  # highest urgency


# ------------------------------------------------------------------ replies
def _start(client, tid="trg_001_research_digest_dentists"):
    load_base(client)
    push(client, "trigger", tid, TRIG[tid])
    return client.post("/v1/tick", json={"now": NOW, "available_triggers": [tid]}).json()["actions"][0]


def _reply(client, conv, msg, turn=2, mid="m_001_drmeera_dentist_delhi", role="merchant", cid=None):
    return client.post("/v1/reply", json={"conversation_id": conv, "merchant_id": mid, "customer_id": cid,
                                          "from_role": role, "message": msg,
                                          "received_at": "2026-04-26T10:45:00Z", "turn_number": turn}).json()


def test_auto_reply_sequence(client):
    a = _start(client)
    canned = "Thank you for contacting Dr. Meera's Dental Clinic! Our team will respond shortly."
    r1 = _reply(client, a["conversation_id"], canned, 2)
    assert r1["action"] == "send" and "auto-reply" in r1["body"].lower()
    assert _reply(client, a["conversation_id"], canned, 3)["action"] == "wait"
    assert _reply(client, a["conversation_id"], canned, 4)["action"] == "end"


def test_auto_reply_across_conversations(client):
    load_base(client)
    msg = "Thank you for contacting us! Our team will respond shortly."
    actions = [_reply(client, f"conv_auto_{i}", msg, i + 1)["action"] for i in range(1, 5)]
    assert "end" in actions[:3]


def test_repeated_identical_message_flags_auto_reply(client):
    a = _start(client)
    msg = "Welcome to our clinic, we are open 10am to 8pm all days"
    assert _reply(client, a["conversation_id"], msg)["action"] == "send"
    r = _reply(client, a["conversation_id"], msg, 3)
    assert r["action"] in ("send", "wait") and ("auto-reply" in r.get("body", "").lower() or r["action"] == "wait")


def test_intent_transition_goes_to_action(client):
    a = _start(client)
    r = _reply(client, a["conversation_id"], "Ok lets do it. Whats next?")
    body = r["body"].lower()
    assert r["action"] == "send" and r["cta"] == "binary_confirm_cancel"
    assert any(w in body for w in ["draft", "confirm", "starting"])
    assert not any(w in body for w in ["would you", "do you", "can you tell", "what if", "how about"])
    r2 = _reply(client, a["conversation_id"], "CONFIRM", 3)
    assert r2["action"] == "send" and r2["cta"] == "none"


def test_hinglish_intent(client):
    a = _start(client)
    r = _reply(client, a["conversation_id"], "Haan kar do")
    assert r["action"] == "send" and ("draft" in r["body"].lower() or "shuru" in r["body"].lower())


def test_opt_out_and_no_more_ticks(client):
    a = _start(client)
    assert _reply(client, a["conversation_id"], "Stop messaging me. This is useless spam.")["action"] == "end"
    push(client, "trigger", "trg_023_competitor_opened_dentist", TRIG["trg_023_competitor_opened_dentist"])
    assert client.post("/v1/tick", json={"now": "2026-04-26T11:00:00Z",
                                         "available_triggers": ["trg_023_competitor_opened_dentist"]}).json()["actions"] == []


def test_off_topic_and_abuse(client):
    a = _start(client)
    r = _reply(client, a["conversation_id"], "Why do you keep bothering me, this is useless")
    assert r["action"] == "send" and "sorry" in r["body"].lower()
    r = _reply(client, a["conversation_id"], "Btw can you also help me with my GST filing this month?", 3)
    assert r["action"] == "send" and "gst" in r["body"].lower() and "YES" not in r["body"]


def test_off_topic_redirects_when_not_hostile(client):
    a = _start(client)
    r = _reply(client, a["conversation_id"], "Btw can you also help me with my GST filing this month?")
    assert r["action"] == "send" and "CA" in r["body"] and "YES" in r["body"]


def test_later_waits(client):
    a = _start(client)
    r = _reply(client, a["conversation_id"], "Busy right now, message me tomorrow")
    assert r["action"] == "wait" and r["wait_seconds"] == 86400


def test_no_repeated_bodies(client):
    a = _start(client)
    bodies = []
    for i, m in enumerate(["hmm", "ok noted", "hmm", "fine"]):
        r = _reply(client, a["conversation_id"], m, i + 2)
        if r["action"] == "send":
            bodies.append(r["body"])
    assert len(bodies) == len(set(bodies))


def test_customer_slot_pick(client):
    a = _start(client, "trg_003_recall_due_priya")
    r = _reply(client, a["conversation_id"], "1", role="customer", cid="c_001_priya_for_m001")
    assert r["action"] == "send" and "Wed 5 Nov, 6pm" in r["body"]


def test_reply_unknown_conversation_does_not_crash(client):
    r = _reply(client, "conv_never_started", "hello?", mid="m_unknown")
    assert r["action"] in ("send", "wait", "end")


def test_teardown(client):
    load_base(client)
    client.post("/v1/teardown")
    assert client.get("/v1/healthz").json()["contexts_loaded"]["merchant"] == 0


# ------------------------------------------------------------------ composer / llm
def test_compose_contract_and_determinism():
    args = (CATS["dentists"], MERCH["m_001_drmeera_dentist_delhi"], TRIG["trg_002_compliance_dci_radiograph"], None)
    a, b = compose(*args), compose(*args)
    assert a == b and set(a) == {"body", "cta", "send_as", "suppression_key", "rationale"}


def test_all_seed_triggers_compose_grounded():
    for tid, t in TRIG.items():
        m = MERCH[t["merchant_id"]]
        c = CUST.get(t.get("customer_id")) if t.get("customer_id") else None
        cat = CATS[m["category_slug"]]
        out = compose_full(cat, m, t, c, use_llm=False)
        assert not validate_output(out, cat["voice"].get("vocab_taboo", [])), tid
        allowed = context_numbers(cat, m, t, c, extra=out["_meta"]["derived_numbers"])
        assert ungrounded_numbers(out["body"], allowed) == [], (tid, out["body"])


def test_llm_rejects_fabricated_numbers_and_falls_back(monkeypatch):
    monkeypatch.setattr(config, "LLM_ENABLED", True)
    llm._cache.clear()
    args = (CATS["dentists"], MERCH["m_001_drmeera_dentist_delhi"], TRIG["trg_023_competitor_opened_dentist"], None)
    base = compose_full(*args, use_llm=False)["body"]

    monkeypatch.setattr(llm, "_call_claude", lambda s, u: "Dr. Meera, 47 new patients searched for you! Reply YES.")
    out = compose_full(*args)
    assert out["body"] == base and out["_meta"]["source"].startswith("deterministic:rejected")


def test_llm_timeout_and_malformed(monkeypatch):
    monkeypatch.setattr(config, "LLM_ENABLED", True)
    llm._cache.clear()
    args = (CATS["salons"], MERCH["m_003_studio11_salon_hyderabad"], TRIG["trg_006_festival_diwali"], None)
    base = compose_full(*args, use_llm=False)["body"]

    def boom(s, u):
        raise TimeoutError("simulated timeout")
    monkeypatch.setattr(llm, "_call_claude", boom)
    assert compose_full(*args)["body"] == base
    llm._cache.clear()
    monkeypatch.setattr(llm, "_call_claude", lambda s, u: "")
    assert compose_full(*args)["body"] == base


def test_llm_good_rewrite_accepted(monkeypatch):
    monkeypatch.setattr(config, "LLM_ENABLED", True)
    llm._cache.clear()
    args = (CATS["dentists"], MERCH["m_001_drmeera_dentist_delhi"], TRIG["trg_023_competitor_opened_dentist"], None)
    base = compose_full(*args, use_llm=False)["body"]
    rewrite = base.replace("I wouldn't match on price", "I'd hold your price")
    monkeypatch.setattr(llm, "_call_claude", lambda s, u: rewrite)
    out = compose_full(*args)
    assert out["body"] == rewrite and out["_meta"]["source"] == "llm"
