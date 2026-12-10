"""Score submission.jsonl with judge_simulator.py's own LLMScorer (imported, not modified).

    export JUDGE_PROVIDER=gemini JUDGE_MODEL=gemini-flash-lite-latest
    python scripts/score_submission.py [submission.jsonl] > reports/simulator_scores.md

These are LOCAL simulator scores from a small judge model, not the official judge's scores.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import judge_simulator as js  # noqa: E402

provider = os.environ.get("JUDGE_PROVIDER", "gemini")
key_env = {"gemini": "GEMINI_API_KEY", "openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}.get(provider, "")
js.LLM_PROVIDER, js.LLM_MODEL = provider, os.environ.get("JUDGE_MODEL", "")
js.LLM_API_KEY = os.environ.get("JUDGE_API_KEY") or os.environ.get(key_env, "")
js.print_llm = lambda *_: None  # silence progress lines
js.print_warn = lambda t: print(f"[warn] {t}", file=sys.stderr)
PAUSE_S = float(os.environ.get("JUDGE_PAUSE_S", "6"))  # free-tier rate limits


def load(p):
    return json.load(open(p, encoding="utf-8"))


def main():
    sub = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "submission.jsonl"
    exp = ROOT / "expanded"
    pairs = {p["test_id"]: p for p in load(exp / "test_pairs.json")["pairs"]}
    scorer = js.LLMScorer(js.create_provider(), None)
    dims = ["specificity", "category_fit", "merchant_fit", "decision_quality", "engagement_compulsion"]
    totals = {d: 0 for d in dims}
    rows = []
    for line in open(sub, encoding="utf-8"):
        rec = json.loads(line)
        p = pairs[rec["test_id"]]
        trg = load(exp / "triggers" / f"{p['trigger_id']}.json")
        mer = load(exp / "merchants" / f"{p['merchant_id']}.json")
        cat = load(exp / "categories" / f"{mer['category_slug']}.json")
        cus = load(exp / "customers" / f"{p['customer_id']}.json") if p.get("customer_id") else None
        for attempt in range(4):
            s = scorer.score(rec, cat, mer, trg, cus)
            if "LLM scoring failed" not in (s.hint or ""):
                break
            time.sleep(20 * (attempt + 1))  # fallback heuristic score -> rate-limited; back off and retry
        else:
            print(f"{rec['test_id']} could not be scored (fallback heuristic used)", file=sys.stderr)
        time.sleep(PAUSE_S)
        vals = [getattr(s, d) for d in dims]
        for d, v in zip(dims, vals):
            totals[d] += v
        rows.append((rec["test_id"], trg["kind"], vals, s.total, s.hint, s.specificity_reason, s.merchant_fit_reason))
        print(f"{rec['test_id']} {trg['kind']:24} {vals} = {s.total}", file=sys.stderr)
    n = len(rows)
    print("# Local simulator scores (judge_simulator.LLMScorer, model: "
          f"{js.LLM_PROVIDER}/{js.LLM_MODEL or 'default'})\n")
    print("Not the official judge. Dimensions: specificity, category fit, merchant fit, decision quality "
          "(trigger relevance), engagement.\n")
    print("| Test | Kind | Spec | Cat | Merch | Decision | Engage | Total | Judge hint |")
    print("|---|---|---|---|---|---|---|---|---|")
    for tid, kind, vals, tot, hint, *_ in rows:
        print(f"| {tid} | {kind} | " + " | ".join(map(str, vals)) + f" | **{tot}** | {hint.replace('|', '/')} |")
    print("\n**Averages:** " + ", ".join(f"{d} {totals[d]/n:.1f}" for d in dims)
          + f" — **total {sum(totals.values())/n:.1f}/50**\n")
    print("## Lowest-scoring reasons\n")
    for tid, kind, vals, tot, hint, sr, mr in sorted(rows, key=lambda r: r[3])[:6]:
        print(f"- **{tid} ({kind}, {tot}/50)** — specificity: {sr} · merchant fit: {mr}")


if __name__ == "__main__":
    main()
