"""Local HTTP harness that mirrors the judge lifecycle (challenge-testing-brief.md §4) with SIMULATED time.

The bundled judge_simulator.py sends the host's wall-clock time as `now`, which puts most dataset
triggers (expiring Apr-Jun 2026) past expiry. This harness exercises the same endpoints with a
simulated clock starting 2026-04-26T10:00Z, as the real judge's Phase 2 does. It does not score
messages; it checks contract correctness and prints every action for inspection.

Usage: python scripts/local_judge.py [--url http://localhost:8080]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib import request as rq, error as er

ROOT = Path(__file__).resolve().parent.parent
EXP = ROOT / "expanded"
REQUIRED_ACTION_KEYS = {"conversation_id", "merchant_id", "customer_id", "send_as", "trigger_id", "template_name",
                        "template_params", "body", "cta", "suppression_key", "rationale"}
FAILS: list[str] = []


def call(url, method, path, body=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    req = rq.Request(url + path, data=data, method=method, headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with rq.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode()), time.time() - t0
    except er.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}"), time.time() - t0


def check(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def load_dir(sub):
    return [json.load(open(f, encoding="utf-8")) for f in sorted((EXP / sub).glob("*.json"))]


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8080")
    url = ap.parse_args().url.rstrip("/")
    call(url, "POST", "/v1/teardown", {})

    print("== Phase 1: warmup")
    s, h, lat = call(url, "GET", "/v1/healthz")
    check(s == 200 and h["status"] == "ok", f"healthz 200 ({lat*1000:.0f}ms)")
    s, md, _ = call(url, "GET", "/v1/metadata")
    check(s == 200 and "team_name" in md, "metadata 200")
    cats, mers, cuss = load_dir("categories"), load_dir("merchants"), load_dir("customers")
    worst = 0.0
    for scope, items, key in (("category", cats, "slug"), ("merchant", mers, "merchant_id"), ("customer", cuss, "customer_id")):
        for it in items:
            s, b, lat = call(url, "POST", "/v1/context", {"scope": scope, "context_id": it[key], "version": 1,
                                                          "payload": it, "delivered_at": "2026-04-26T09:45:00Z"})
            worst = max(worst, lat)
            if s != 200:
                FAILS.append(f"push {scope}/{it[key]} -> {s}")
    s, h, _ = call(url, "GET", "/v1/healthz")
    check(h["contexts_loaded"] == {"category": 5, "merchant": 50, "customer": 200, "trigger": 0},
          f"contexts_loaded after warmup = {h['contexts_loaded']} (slowest push {worst*1000:.0f}ms)")
    s, b, _ = call(url, "POST", "/v1/context", {"scope": "merchant", "context_id": mers[0]["merchant_id"], "version": 1,
                                                "payload": mers[0], "delivered_at": "x"})
    check(s == 409 and b.get("reason") == "stale_version", "re-push same version -> 409 stale_version")

    print("== Phase 2: test window — the 30 canonical pairs, 5-minute simulated ticks")
    pairs = json.load(open(EXP / "test_pairs.json"))["pairs"]
    trig_by_id = {t["id"]: t for t in load_dir("triggers")}
    t0 = datetime(2026, 4, 26, 10, 0, tzinfo=timezone.utc)
    sent, convs = {}, []
    batches = [pairs[i:i + 3] for i in range(0, len(pairs), 3)]
    for i, batch in enumerate(batches):
        now = t0 + timedelta(minutes=5 * i)
        ids = [p["trigger_id"] for p in batch]
        for tid in ids:
            call(url, "POST", "/v1/context", {"scope": "trigger", "context_id": tid, "version": 1,
                                              "payload": trig_by_id[tid], "delivered_at": iso(now)})
        s, r, lat = call(url, "POST", "/v1/tick", {"now": iso(now), "available_triggers": ids})
        check(s == 200 and lat < 15, f"tick {iso(now)} -> {len(r['actions'])} actions in {lat*1000:.0f}ms for {ids}")
        for a in r["actions"]:
            missing = REQUIRED_ACTION_KEYS - set(a)
            if missing:
                FAILS.append(f"action missing keys {missing}")
            sent[a["trigger_id"]] = a
            convs.append(a)
            print(f"     [{a['trigger_id']}] {a['send_as']}/{a['cta']}: {a['body'][:110]}...")
    expired = [p["trigger_id"] for p in pairs if p["trigger_id"] not in sent]
    print(f"  {len(sent)}/30 pairs produced an action; not sent: {expired}")
    for tid in expired:
        exp_at = trig_by_id[tid]["expires_at"]
        print(f"     {tid}: expires_at={exp_at}")

    print("== Phase 3: adaptive injection (new perf numbers + new digest item + new trigger)")
    m = json.load(open(EXP / "merchants" / "m_002_bharat_dentist_mumbai.json", encoding="utf-8"))
    m["performance"]["views"], m["performance"]["delta_7d"]["views_pct"] = 760, -0.38
    s, b, _ = call(url, "POST", "/v1/context", {"scope": "merchant", "context_id": m["merchant_id"], "version": 2,
                                                "payload": m, "delivered_at": "2026-04-26T11:00:00Z"})
    check(s == 200, "merchant v2 accepted")
    cat = json.load(open(EXP / "categories" / "dentists.json", encoding="utf-8"))
    cat["digest"].append({"id": "d_inj_01", "kind": "research", "title": "Silver diamine fluoride arrests 81% of early lesions in adults",
                          "source": "IJDR Nov 2026, p.22", "trial_n": 860, "patient_segment": "high_risk_adults",
                          "summary": "Two-arm Indian trial; annual SDF application arrested 81% of early root-surface lesions."})
    s, b, _ = call(url, "POST", "/v1/context", {"scope": "category", "context_id": "dentists", "version": 2,
                                                "payload": cat, "delivered_at": "2026-04-26T11:00:00Z"})
    check(s == 200, "category v2 accepted")
    new_trigs = [
        {"id": "trg_inj_perf_dip_m002", "scope": "merchant", "kind": "perf_dip", "source": "internal",
         "merchant_id": "m_002_bharat_dentist_mumbai", "customer_id": None,
         "payload": {"metric": "views", "delta_pct": -0.38, "window": "7d", "vs_baseline": 980},
         "urgency": 4, "suppression_key": "perf_dip:m_002:views:inj", "expires_at": "2026-05-10T00:00:00Z"},
        {"id": "trg_inj_digest_m014", "scope": "merchant", "kind": "research_digest", "source": "external",
         "merchant_id": "m_014_dr_asha_dentist_chandigarh", "customer_id": None,
         "payload": {"category": "dentists", "top_item_id": "d_inj_01"},
         "urgency": 2, "suppression_key": "research:dentists:inj01", "expires_at": "2026-05-10T00:00:00Z"},
    ]
    for t in new_trigs:
        call(url, "POST", "/v1/context", {"scope": "trigger", "context_id": t["id"], "version": 1, "payload": t,
                                          "delivered_at": "2026-04-26T11:00:00Z"})
    s, r, lat = call(url, "POST", "/v1/tick", {"now": "2026-04-26T11:05:00Z", "available_triggers": [t["id"] for t in new_trigs]})
    bodies = {a["trigger_id"]: a["body"] for a in r["actions"]}
    for k, v in bodies.items():
        print(f"     [{k}] {v}")
    check("38%" in bodies.get("trg_inj_perf_dip_m002", ""), "updated perf number (38%) used")
    check("IJDR Nov 2026" in bodies.get("trg_inj_digest_m014", "") and "860" in bodies.get("trg_inj_digest_m014", ""),
          "newly injected digest item used with citation")
    # customer pushed mid-test + recall trigger
    c = json.load(open(EXP / "customers" / "c_002_rohit_for_m001.json", encoding="utf-8"))
    c["relationship"]["last_visit"] = "2026-04-18"
    call(url, "POST", "/v1/context", {"scope": "customer", "context_id": c["customer_id"], "version": 2, "payload": c,
                                      "delivered_at": "2026-04-26T11:08:00Z"})
    rt = {"id": "trg_inj_recall_rohit", "scope": "customer", "kind": "recall_due", "source": "internal",
          "merchant_id": "m_001_drmeera_dentist_delhi", "customer_id": "c_002_rohit_for_m001",
          "payload": {"service_due": "root_canal_review", "last_service_date": "2026-04-18",
                      "available_slots": [{"iso": "2026-05-02T10:00:00+05:30", "label": "Sat 2 May, 10am"}]},
          "urgency": 3, "suppression_key": "recall:c_002:rct_review", "expires_at": "2026-05-30T00:00:00Z"}
    call(url, "POST", "/v1/context", {"scope": "trigger", "context_id": rt["id"], "version": 1, "payload": rt,
                                      "delivered_at": "2026-04-26T11:10:00Z"})
    s, r, _ = call(url, "POST", "/v1/tick", {"now": "2026-04-26T11:10:00Z", "available_triggers": [rt["id"]]})
    a = r["actions"][0] if r["actions"] else {}
    print(f"     [{rt['id']}] {a.get('body')}")
    check(a.get("send_as") == "merchant_on_behalf" and "Sat 2 May, 10am" in a.get("body", ""),
          "mid-test customer + recall trigger -> customer-facing message with the new slot")

    print("== Phase 4: replays")
    conv = next((c for c in convs if c["merchant_id"] == "m_001_drmeera_dentist_delhi" and c["send_as"] == "vera"), convs[0])
    cid, mid = conv["conversation_id"], conv["merchant_id"]

    def rep(msg, turn, conv_id=cid):
        s, b, lat = call(url, "POST", "/v1/reply", {"conversation_id": conv_id, "merchant_id": mid, "customer_id": None,
                                                    "from_role": "merchant", "message": msg,
                                                    "received_at": "2026-04-26T11:20:00Z", "turn_number": turn})
        print(f"     merchant: {msg!r}\n       -> {b.get('action')}: {b.get('body', b.get('rationale'))}")
        return b
    canned = "Thank you for contacting us! Our team will respond shortly."
    acts = [rep(canned, i + 2)["action"] for i in range(4)]
    check(acts[:3] == ["send", "wait", "end"], f"auto-reply hell -> {acts}")

    conv2 = next(c for c in convs if c["send_as"] == "vera" and c["merchant_id"] != mid)
    mid = conv2["merchant_id"]
    rep("Hmm, tell me more", 2, conv2["conversation_id"])
    rep("What would it cost me?", 3, conv2["conversation_id"])
    b = rep("Ok, let's do it. What's next?", 4, conv2["conversation_id"])
    low = b.get("body", "").lower()
    check(b.get("action") == "send" and not any(w in low for w in ["would you", "do you", "can you tell", "what if", "how about"]),
          "intent transition -> action, no qualifying question")

    conv3 = next(c for c in convs if c["send_as"] == "vera" and c["merchant_id"] not in (mid, "m_001_drmeera_dentist_delhi"))
    mid = conv3["merchant_id"]
    b1 = rep("Why are you bothering me. This is useless.", 2, conv3["conversation_id"])
    b2 = rep("Can you also help me file my GST?", 3, conv3["conversation_id"])
    check(b1.get("action") in ("send", "end") and b2.get("action") in ("send", "end"), "hostile + off-topic handled")

    print("\nRESULT:", "ALL CHECKS PASSED" if not FAILS else f"{len(FAILS)} FAILURES: {FAILS}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
