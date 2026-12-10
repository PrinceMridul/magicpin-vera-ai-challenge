# Vera — magicpin AI Challenge submission

An unofficial challenge submission that rebuilds **Vera**, magicpin's WhatsApp assistant for merchants. This is not a magicpin product and is not affiliated with or endorsed by magicpin. All merchant and customer data it was built on is the challenge's synthetic dataset.

## What Vera does

Given four layers of context, Vera composes the next WhatsApp message:

| Layer | Contents |
|---|---|
| **Category** | Voice, offer catalog, peer benchmarks, research digest |
| **Merchant** | Identity, performance, offers, history, signals |
| **Trigger** | The event that justifies messaging now |
| **Customer** | Optional: for messages the merchant sends to their own customers |

Vera then carries the conversation forward:
- spots WhatsApp Business auto-replies;
- switches from pitching to doing the work as soon as the merchant says yes;
- exits politely on opt-out or hostility;
- declines off-topic requests honestly.

It is exposed both as a Python function (`bot.compose`) and as the HTTP service the challenge judge calls.

## Architecture

```
POST /v1/context ─► context_store.py   versioned store keyed by (scope, context_id); same/older version → 409
POST /v1/tick ────► trigger_router.py  resolve ids → expiry vs simulated `now` → dedup by suppression_key
                                        → opt-out / back-off → consent → priority (urgency) → 1 msg/merchant/tick
                    composer.py         one composer per trigger kind (26 kinds + generic) → {opener, core, CTA}
                    llm.py (optional)   Claude rewrites wording only; rejected if it adds numbers/taboos/URLs
                    validators.py       CTA enum, send_as, URL/taboo checks, number-provenance check
POST /v1/reply ───► conversation_handlers.py
                    opt-out → auto-reply → booking replies → commitment→action → wait → off-topic → question
GET /v1/healthz · GET /v1/metadata · POST /v1/teardown (wipes all state)
bot.py              compose(category, merchant, trigger, customer=None) + `app` for uvicorn
```

| File | Responsibility |
|---|---|
| `bot.py` | Challenge `compose()` contract; exposes the FastAPI `app` |
| `app.py` | HTTP endpoints |
| `context_store.py` | Thread-safe versioned context + conversation/merchant state |
| `validators.py` | Timestamp parsing, id-strict relationship resolution, consent rules, output + number-provenance checks |
| `trigger_router.py` | Tick eligibility, prioritisation, parallel composition under a time budget |
| `composer.py` | Deterministic, evidence-grounded message composition per trigger kind |
| `llm.py` | Optional Claude polish with validation, caching and fallback |
| `conversation_handlers.py` | Multi-turn reply state machine |
| `config.py` | Environment-driven settings (no secrets in code) |

## Technical decisions

### Deterministic core; the LLM never owns data
- Trigger → merchant → category → customer is resolved strictly by id.
- A customer must belong to the trigger's merchant.
- A trigger that names a category must match the merchant's category.

### No fabrication by construction
- Every number in a message comes from a context field, or from arithmetic the composer records (e.g. 10% off ₹149 = ₹134).
- `ungrounded_numbers()` enforces this. It is empty for all 30 submission rows, and a test checks it for every seed trigger.

### Placeholder triggers
13 of the 30 canonical test pairs use generated triggers whose payload is only `{"placeholder": true}`. For those, Vera:
- states only the event kind;
- anchors on the merchant's real numbers and category benchmarks;
- never invents competitor names, festivals, milestones, appointment times or medicines.

### Customer-facing safety
- Consent scope (or an explicit `reminder_opt_in`) must cover the trigger kind; otherwise the merchant gets a note instead of the customer getting a message.
- A refill reminder with no prescription details goes to the merchant to decide.

### Simulated time
- Trigger expiry uses `/v1/tick.now`.
- Back-off and the 24h session window use `/v1/reply.received_at`.
- The host clock is never used for these decisions.

### Multi-turn
- **Auto-replies** are detected from canned phrasing, or from the same text repeated per merchant across conversations. Policy: one nudge to the owner → wait 24h → end.
- **A commitment** ("ok let's do it", "haan kar do") gets a concrete draft plus a CONFIRM request, with no more qualifying questions.
- **Opt-out** ends the conversation and suppresses future ticks.
- **Language** follows the latest message (English / Hindi-English).
- **No repeats:** a body is never sent twice in the same conversation.

### Deterministic vs LLM components

| Component | Deterministic | LLM |
|---|---|---|
| Context storage, versioning, resolution | ✅ | — |
| Trigger eligibility, dedup, priority, consent | ✅ | — |
| Message facts and structure | ✅ | — |
| Message wording | ✅ (default) | Optional Claude polish, validated; falls back on any failure |
| Reply classification and actions | ✅ | — |

Current Claude models reject `temperature`, so when the polish layer is on, determinism comes from a per-input cache plus the deterministic fallback.

## API

| Method | Path | Behaviour |
|---|---|---|
| GET | `/v1/healthz` | `{status, uptime_seconds, contexts_loaded{category,merchant,customer,trigger}}` |
| GET | `/v1/metadata` | Team/model/approach/version |
| POST | `/v1/context` | `{scope, context_id, version, payload, delivered_at}` → 200 `{accepted, ack_id, stored_at}` · 409 `stale_version` · 400 malformed |
| POST | `/v1/tick` | `{now, available_triggers[]}` → `{actions[]}`; each action has `conversation_id, merchant_id, customer_id, send_as, trigger_id, template_name, template_params, body, cta, suppression_key, rationale` |
| POST | `/v1/reply` | `{conversation_id, merchant_id, customer_id, from_role, message, received_at, turn_number}` → `send` / `wait` / `end` |
| POST | `/v1/teardown` | Wipes all state |

`cta` is one of `open_ended`, `binary_yes_no`, `binary_confirm_cancel`, `multi_choice_slot`, `none`. `send_as` is `vera` for merchant-facing messages and `merchant_on_behalf` for customer-facing ones.

## Installation and running

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn bot:app --host 0.0.0.0 --port 8080
```

| Variable | Default | Purpose |
|---|---|---|
| `VERA_USE_LLM` | off (on if `ANTHROPIC_API_KEY` is set) | Enable the Claude polish layer |
| `VERA_MODEL` | `claude-opus-5-5` | Claude model for polish |
| `VERA_LLM_EFFORT` | `low` | Effort setting for polish |
| `VERA_TICK_BUDGET_S` | `10` | Time budget for composition in one tick |
| `VERA_TEAM_NAME`, `VERA_TEAM_MEMBERS`, `VERA_CONTACT_EMAIL` | placeholders | `/v1/metadata` identity |

Claude credentials are read by the Anthropic SDK from the environment (`ANTHROPIC_API_KEY`, or `ant auth login`). Never commit them.

## Deployment

The service keeps all state in memory, so run **one** worker and don't restart it during a test window.

- **Docker (any host — Render, Railway, Fly, a VM):** `docker build -t vera . && docker run -p 7860:7860 vera` (listens on port 7860).
- **Quick public URL from a local machine:** run the server, then `cloudflared tunnel --url http://127.0.0.1:8080`. This prints an `https://<random>.trycloudflare.com` base URL. It is live only while both processes and the machine are running, and the URL changes on every restart.

After a smoke test, call `POST /v1/teardown` so the judge's version-1 context pushes aren't rejected as stale.

## Reproducing the dataset, submission and evaluation

The challenge materials (briefs, dataset, `judge_simulator.py`) are **not** redistributed here. Unzip the official challenge pack into the repo root so that `dataset/` and `judge_simulator.py` sit next to `bot.py`. Then:

```bash
python dataset/generate_dataset.py --seed-dir ./dataset --out ./expanded   # 5 categories/50 merchants/200 customers/100 triggers + test_pairs.json
python scripts/generate_submission.py --no-llm                             # -> submission.jsonl + reports/quality_report.md
python -m pytest -q                                                        # 32 tests (skipped if dataset/ is absent)
uvicorn bot:app --port 8080 &
python scripts/local_judge.py --url http://127.0.0.1:8080                  # full judge lifecycle with simulated time
JUDGE_PROVIDER=gemini JUDGE_MODEL=gemini-flash-lite-latest python scripts/run_simulator.py all   # unmodified simulator
JUDGE_PROVIDER=gemini JUDGE_MODEL=gemini-flash-lite-latest python scripts/score_submission.py > reports/simulator_scores.md
```

`scripts/run_simulator.py` and `scripts/score_submission.py` only set the simulator's documented configuration variables. They do not modify its scoring logic. The judge API key is read from `JUDGE_API_KEY` or the provider's usual variable (e.g. `GEMINI_API_KEY`).

Use `127.0.0.1` rather than `localhost` on systems where `localhost` resolves to IPv6 first; there it adds about 2 seconds per request.

## Testing and evaluation results

### Unit and integration tests
`pytest`: **32/32 passed**. Covered:
- context versioning (409 on same or older version)
- malformed pushes
- expired, duplicate and unknown triggers
- invalid customer→merchant and category pairings
- missing consent
- newly injected performance and digest values
- auto-reply sequence (including across conversations)
- intent → action, opt-out, off-topic, abuse
- no repeated bodies
- customer slot booking
- determinism
- LLM fabricated output / timeout / malformed output → fallback

### Judge lifecycle harness (`scripts/local_judge.py`, simulated time 2026-04-26)
- Warmup: 255 contexts loaded, re-push → 409.
- 29/30 canonical pairs sent, each tick under 40 ms. T12 was deliberately held back because the same merchant had a higher-urgency trigger in that tick.
- Injected performance, digest and customer context appeared in the next messages.
- Replays: auto-reply → send/wait/end; "let's do it" → draft with no qualifying question; hostile + GST → apology / honest decline.

### Provided `judge_simulator.py`, unmodified
- `all` scenario: warmup, auto_reply, intent and hostile all **PASS**.
- `full_evaluation` scored only one message (45/50). The simulator sends the host's wall-clock date as `now`, so the other dataset triggers (which expire Apr–Jun 2026) are correctly treated as expired.

### Internally simulated score for all 30 submission messages: 37.5 / 50
Produced by the simulator's own `LLMScorer` with a Gemini Flash-Lite judge (`reports/simulator_scores.md`). **This is an internal, simulated Gemini-based evaluation, not an official magicpin score.**

| Specificity | Category fit | Merchant fit | Decision quality | Engagement |
|---|---|---|---|---|
| 7.5 | 7.7 | 7.7 | 6.8 | 7.8 |

- **Strongest (42–47/50):** compliance alert, recall booking, planning drafts, refill reminder, competitor response, IPL match-day, review milestone.
- **Lowest:** customer-facing messages (21–27). The simulator's scoring prompt shows its judge only the customer's `identity` (not visit history), and it treats merchant→customer messages as the wrong audience. Also low: placeholder-payload triggers with little event detail.

`reports/quality_report.md` lists every message with its routing, consent, levers and number-provenance result.

## Known limitations

- **No live Claude run.** `submission.jsonl` was generated with the deterministic composer (`--no-llm`), because no Anthropic credentials were available. The Claude polish layer is implemented and unit-tested with mocks only.
- **Expiry is strict.** If a judge sends a `now` later than a trigger's `expires_at`, the bot does not send that trigger.
- **One merchant-facing message per merchant per tick.** Other triggers stay eligible for later ticks.
- **No real publishing.** In action mode the bot delivers the draft inside the message and asks for CONFIRM. It reports "queued", never "published".
- **Language:** English and Hindi / Hindi-English only. Customers who prefer Tamil, Telugu or Kannada mixes receive English.
- **In-memory state.** All state is lost on restart, which the challenge allows.
- **Thin placeholder messages.** Generated triggers carry no event details, so those messages are necessarily thinner.
