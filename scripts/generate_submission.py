"""Generate submission.jsonl for the 30 canonical test pairs.

Usage (from project root):
    python dataset/generate_dataset.py --seed-dir ./dataset --out ./expanded
    python scripts/generate_submission.py --expanded ./expanded --out submission.jsonl [--report reports/quality_report.md]

Each pair is resolved strictly by id: trigger -> merchant (must equal the pair's merchant_id) ->
category (merchant.category_slug) -> customer (must belong to that merchant). Any mismatch aborts.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bot import compose_full  # noqa: E402
from validators import context_numbers, ungrounded_numbers, validate_output  # noqa: E402

KEYS = ("body", "cta", "send_as", "suppression_key", "rationale")


def load(p: Path) -> dict:
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def resolve_pair(exp: Path, pair: dict) -> tuple[dict, dict, dict, dict | None]:
    trigger = load(exp / "triggers" / f"{pair['trigger_id']}.json")
    if trigger["id"] != pair["trigger_id"]:
        raise ValueError(f"{pair['test_id']}: trigger id mismatch")
    if trigger.get("merchant_id") != pair["merchant_id"]:
        raise ValueError(f"{pair['test_id']}: trigger merchant {trigger.get('merchant_id')} != pair {pair['merchant_id']}")
    merchant = load(exp / "merchants" / f"{pair['merchant_id']}.json")
    category = load(exp / "categories" / f"{merchant['category_slug']}.json")
    customer = None
    cid = pair.get("customer_id")
    if cid:
        if trigger.get("customer_id") != cid:
            raise ValueError(f"{pair['test_id']}: trigger customer {trigger.get('customer_id')} != pair {cid}")
        customer = load(exp / "customers" / f"{cid}.json")
        if customer.get("merchant_id") != merchant["merchant_id"]:
            raise ValueError(f"{pair['test_id']}: customer {cid} belongs to {customer.get('merchant_id')}")
    elif trigger.get("customer_id"):
        raise ValueError(f"{pair['test_id']}: trigger has a customer but pair does not")
    return category, merchant, trigger, customer


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--expanded", default=str(ROOT / "expanded"))
    ap.add_argument("--out", default=str(ROOT / "submission.jsonl"))
    ap.add_argument("--report", default=str(ROOT / "reports" / "quality_report.md"))
    ap.add_argument("--no-llm", action="store_true", help="force the deterministic composer")
    args = ap.parse_args()

    exp = Path(args.expanded)
    pairs = load(exp / "test_pairs.json")["pairs"]
    if len(pairs) != 30:
        print(f"expected 30 pairs, found {len(pairs)}", file=sys.stderr)
        return 1

    lines, rows = [], []
    for pair in pairs:
        cat, mer, trg, cus = resolve_pair(exp, pair)
        full = compose_full(cat, mer, trg, cus, use_llm=False if args.no_llm else None)
        rec = {"test_id": pair["test_id"], **{k: full[k] for k in KEYS}}
        problems = validate_output(rec, (cat.get("voice") or {}).get("vocab_taboo") or [])
        allowed = context_numbers(cat, mer, trg, cus, extra=full["_meta"]["derived_numbers"])
        ungrounded = ungrounded_numbers(rec["body"], allowed)
        expected_send_as = "merchant_on_behalf" if cus is not None else "vera"
        if full["_meta"].get("routed") in ("consent_blocked", "data_gap"):
            expected_send_as = "vera"
        if rec["send_as"] != expected_send_as:
            problems.append(f"send_as_mismatch:{rec['send_as']}")
        if problems:
            print(f"{pair['test_id']} PROBLEMS: {problems}", file=sys.stderr)
            return 1
        lines.append(json.dumps(rec, ensure_ascii=False))
        rows.append((pair, trg, mer, cus, full, ungrounded))

    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {len(lines)} records -> {args.out}")

    if args.report:
        rp = Path(args.report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        out = ["# Submission quality report (auto-generated checks)\n",
               "Columns: resolution = trigger/merchant/category/customer ids verified; ungrounded = numbers in the body "
               "not found in any context field or registered derivation (should be empty); placeholder = trigger payload "
               "carried no event details.\n"]
        for pair, trg, mer, cus, full, ung in rows:
            placeholder = bool((trg.get("payload") or {}).get("placeholder"))
            out.append(f"## {pair['test_id']} · {trg['kind']} · {mer['merchant_id']}"
                       + (f" → {cus['customer_id']}" if cus else ""))
            out.append(f"- resolution: OK · category `{mer['category_slug']}` · send_as `{full['send_as']}` · "
                       f"cta `{full['cta']}` · placeholder payload: {placeholder}")
            out.append(f"- source: {full['_meta']['source']} · consent: {full['_meta'].get('consent', 'n/a')} · "
                       f"levers: {', '.join(full['_meta']['levers'])}")
            out.append(f"- ungrounded numbers: {ung or 'none'} · derived: {full['_meta']['derived_numbers'] or 'none'}")
            out.append(f"- chars: {len(full['body'])}\n\n> {full['body']}\n")
        rp.write_text("\n".join(out), encoding="utf-8")
        print(f"report -> {rp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
