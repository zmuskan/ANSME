# ANSME backend architecture

## Request flow (`POST /analyze`)

```
URL ──► url_safety (syntax, DNS → public IP, pinned connection, re-checked redirects)
    ──► product_extractor._fetch_html (size/time caps, honest user agent)
    ──► product_extractor._parse_product_page
          JSON-LD / microdata / meta / text  →  title, brand, price, currency,
          rating, review count, specifications, cleaned page text
    ──► [optional] app.ai.pipeline.enrich_product   (AI_PROVIDER set)
          evidence workflow (LangGraph) → validated, quote-grounded evidence
          interpret.apply_evidence → fills gaps only, records every decision
    ──► requirement_language.parse_request (required / preferred / avoided items)
    ──► analysis_engine.analyze_product  (deterministic; AI may supply the
          requirement assessment, nothing else)
    ──► verdict_engine.compute_verdict   (deterministic final decision, with gates)
    ──► decision_insights                (confidence, checks, scenarios; no scoring)
    ──► [optional] explanation workflow  (prose grounded in evidence IDs)
    ──► response + Analysis row (ai_evidence JSON column, nullable)
```

`POST /analytics/compare` and the MCP `compare_products` tool call
`comparison_engine.compare_products`, which is deterministic and unchanged by
the AI layer. `/analytics/compare` also returns `ai_evidence.product_a` /
`product_b`: the AI evidence each product got from `/analyze`, passed back by
the client and **rebuilt** by `app/ai/evidence_transport.py`. That module
re-validates it against the strict `ProductEvidence` schema, keeps only the
bounded fields the panel shows, and drops the whole summary if anything is
malformed. Compare has no page text, so it cannot re-run quote validation; a
client can only change what it is shown itself, and nothing is stored. The
engine never sees these fields.

## Decision ownership

The deterministic engines make every decision. The model only proposes
evidence, and nothing it proposes is used until it has been validated:

| Field | Deterministic extractor found it | Deterministic extractor did not |
|---|---|---|
| price / currency | kept. If the AI disagrees by more than 1%, a `conflict` decision is recorded | AI value used, but only if its quote contains the number and a matching currency |
| rating, review count | kept | AI value used **only if quoted from structured data** (JSON-LD). Page-text claims such as "rated 5 stars" are recorded as `not_used`, because seller copy and prompt injection both live there |
| brand | kept | AI value used if grounded |
| specifications | kept | AI specs added under names not already present |
| requirement match | deterministic status per requirement (title, description, specifications) | merged **per requirement**: an AI `unknown` never overrides a deterministic status; a deterministic `unknown` takes the validated AI status; different definite statuses become `unknown` (conflict). Scored `met / (met + not_met)`, see [SCORING.md § Requirement score](SCORING.md#requirement-score) (`requirement_method: "ai_validated"`) |
| verdict, scores, comparison winner | always deterministic | always deterministic |

## AI evidence layer (`app/ai/`)

| Module | Role |
|---|---|
| `schemas.py` | Strict Pydantic evidence model `product_evidence.v1` (`extra="forbid"`, bounded lengths and counts). Every claim has a status (`stated`/`not_found`/`uncertain`) and verbatim quotes tagged with their location. Requirements are `met`/`not_met`/`contradicted`/`unknown`, and features have a polarity (`present`/`absent`). There is deliberately no review-sentiment field. `to_wire_schema` emits the strict JSON Schema sent to the model. |
| `validation.py` | Grounding checks against exactly the text that was sent: NFKC/casefold/quote-and-dash normalised substring matching, and structured-data quotes must occur in the JSON-LD text. Numbers must appear in their quotes, currencies must match symbols, and negation decides polarity (`met` needs an affirming quote **and** no sentence in the sent content that denies the requirement, so one cherry-picked quote cannot outweigh a denial elsewhere; `not_met` needs a denying quote; `contradicted` needs two distinct quotes). `sanitize_evidence` removes failing claims or downgrades them to `uncertain`/`unknown`. |
| `prompts.py` | Versioned prompts (`extract.v1`, `explain.v1`). Content is budgeted per section (structured data, specs, page text) and truncation is flagged. The page is wrapped in tagged sections, closing tags inside it are neutralised, and it is labelled as untrusted data. |
| `providers.py` | `LLMProvider` protocol with two providers. `AnthropicProvider` uses the default model `claude-opus-5-5`, adaptive thinking, an explicit effort level, structured JSON-schema output and server-side refusal fallbacks (`fallbacks: "default"`), and maps stop reasons and SDK errors to typed `ProviderError`s. `OpenAICompatibleProvider` serves local or self-hosted `/chat/completions` servers (strict `json_schema`, no proxy env, no redirects). `ScriptedProvider` is for tests. Token cost is estimated from a price table. |
| `workflow.py` | LangGraph state machine: `route_start → extract → check → (repair → extract)* → finalize / failed / skipped`. Validation errors are fed back to the model for at most `AI_MAX_REPAIR_ATTEMPTS` repairs. If a repair is malformed, the last parseable answer is kept. A global semaphore and an overall timeout apply. Provenance records the model, prompt and schema versions, the content SHA-256, attempts, tokens and cost. |
| `interpret.py` | Merges validated evidence into the product under the precedence rules above, derives the requirement assessment and builds the JSON-safe `ai_evidence` summary. |
| `explanation.py` | Second LangGraph workflow. The model writes 2–5 sentences, each citing evidence IDs (`E1…`). A checker rejects unknown IDs, numbers not present in the cited evidence, a wrong verdict label, and claims about reviews, sentiment, durability or guarantees. It retries once, then falls back to no AI explanation. |
| `tracing.py` | Langfuse spans when keys are set; otherwise a no-op. Spans carry **metadata only** (sizes, hashes, statuses, tokens, cost) and never page text. Tracing failures are swallowed. |
| `pipeline.py` | Entry points used by the API: `get_provider`, `enrich_product`, `explain_decision`. Every failure degrades to the deterministic result with `ai_evidence: {"outcome": "failed"}`. |

### Outcomes

`validated` means the first answer passed. `repaired` means a repair passed. `sanitized` means failing claims were removed and the rest was kept. `failed` means there was no usable answer (provider error, timeout, schema-invalid output), so the deterministic result is unchanged. `skipped` means no provider was configured or there was no content.

## Backwards compatibility

- With `AI_PROVIDER` unset (the default), no AI code runs and responses have exactly the previous shape. A test enforces this.
- `analyses.ai_evidence` is a new nullable JSON column (migration `0002_ai_evidence`, idempotent), so existing rows read as `null`.
- `analyses.requirement_results` (migration `0003_requirement_results`, idempotent, nullable) stores per-requirement statuses, sources and evidence excerpts. Rows saved earlier read as `null`; their `requirement_match` keeps the value computed at the time (the older `met / total` formula).
- Additive response fields: `analysis.requirement_summary` and `analysis.requirement_assessments` (`/analyze`), `requirement_results` (`/history/{id}`), `ai_evidence` (`/analytics/compare`). `requirement_match` is now `met / (met + not_met) × 10` and is `null` when nothing could be evaluated.
- `analyze_product` gained one optional keyword argument.
- Raw page text (`cleaned_content`, `structured_data_text`, `spec_table_text`) is never returned or stored.

## MCP server (`app/mcp_server.py`)

This is a stdio-only MCP server with two tools:

- `analyze_product_url(url, requirements?, budget?, budget_currency?)` runs the same path as `/analyze` for one URL, including the SSRF protections and the optional AI layer. It does not write to the database.
- `compare_products(product_a, product_b, context?)` runs the deterministic comparison.

Inputs are validated with the HTTP schemas (`AnalyzeRequest`, `CompareRequest`). Each tool has a process-wide rate limit (10 analyses and 60 comparisons per minute). Errors are returned as MCP tool errors. There is no network transport, because it would need authentication that is not implemented. Run it with `python -m app.mcp_server` from `backend/`.

## Security notes specific to the AI layer

- Page content is untrusted. The defence is structural, not prompt-based:
  - every claim must be quoted from the page;
  - ratings and review counts are accepted only from structured data;
  - the model never sets the verdict;
  - explanations may cite only validated evidence.
- Prompt-injection fixtures are part of the test suite (`tests/test_ai_workflow.py`) and the evaluation set (`syn-05`, `syn-22`).
- Provider HTTP clients ignore proxy environment variables and do not follow redirects. API keys come only from the environment or `ant auth login`, and are never logged or traced.
