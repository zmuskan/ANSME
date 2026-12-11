# ANSME

ANSME analyses retailer product pages. Paste a product URL, optionally with
your requirements and budget. ANSME extracts the product data and returns a
deterministic **WORTH IT / CONSIDER / SKIP** verdict with the evidence behind
it. Two products can also be compared with a multi-factor model.

| Part | Stack | Docs |
|---|---|---|
| `backend/` | FastAPI, SQLAlchemy, Alembic, PostgreSQL (Supabase) | [ARCHITECTURE.md](backend/ARCHITECTURE.md), [SCORING.md](backend/SCORING.md), [MIGRATIONS.md](backend/MIGRATIONS.md) |
| `backend/app/ai/` | Optional AI evidence layer: Claude via the Anthropic SDK or any OpenAI-compatible server, LangGraph, Langfuse | [ARCHITECTURE.md § AI evidence layer](backend/ARCHITECTURE.md#ai-evidence-layer-appai) |
| `backend/app/mcp_server.py` | MCP server (stdio) exposing analysis and comparison | [ARCHITECTURE.md § MCP](backend/ARCHITECTURE.md#mcp-server-appmcp_serverpy) |
| `backend/eval/` | Labelled evaluation set and harness | [eval/README.md](backend/eval/README.md), [results](backend/eval/results/REPORT.md) |
| `frontend/` | TanStack Start, React, TypeScript | [frontend/README.md](frontend/README.md) |

## Design principles

- **Deterministic decisions.** The verdict, the scores and the comparison winner come from rule-based engines with documented weights. AI never sets them.
- **Evidence or nothing.** Every AI claim must quote the page verbatim, and quotes are checked against the exact text sent. Ungrounded claims are removed. A missing value stays "unknown"; it is never guessed.
- **Off by default.** Without `AI_PROVIDER`, ANSME behaves exactly as before, and responses and stored records keep their previous shape.
- **Untrusted pages.** Every outbound fetch is checked against SSRF (public IPs only, pinned connections, re-validated redirects). Page text is treated as data: injection attempts cannot change ratings or verdicts.
- **No sentiment claims.** ANSME does not collect review text, so it does not claim to analyse review sentiment.

## Backend quick start

```sh
cd backend
python -m venv venv && venv/Scripts/activate      # Windows; use venv/bin/activate elsewhere
pip install -r requirements.txt
cp .env.example .env                              # fill DATABASE_URL and Supabase settings
alembic upgrade head                              # local/dev database only
uvicorn app.main:app --reload
python -m unittest discover -s tests              # test suite
```

### Enabling the AI evidence layer

```sh
ant auth login            # or set ANTHROPIC_API_KEY
AI_PROVIDER=anthropic     # default model claude-opus-5-5 (AI_MODEL), AI_EFFORT=medium
```

For a local or self-hosted model, set `AI_PROVIDER=openai_compatible` together with
`OPENAI_COMPAT_BASE_URL`, `OPENAI_COMPAT_MODEL` and, if needed, `OPENAI_COMPAT_API_KEY`.

A local model served by [Ollama](https://ollama.com) works through the same provider, with no API cost:

```sh
# Ollama's default context is 4096 tokens, too small for the extraction prompt.
# Create a 16k-context alias of an installed model (no download):
printf 'FROM llama3.2:latest\nPARAMETER num_ctx 16384\n' > Modelfile && ollama create ansme-llama3.2-16k -f Modelfile
AI_PROVIDER=openai_compatible
OPENAI_COMPAT_BASE_URL=http://127.0.0.1:11434/v1
OPENAI_COMPAT_MODEL=ansme-llama3.2-16k:latest
AI_MAX_CONTENT_CHARS=24000 AI_MAX_OUTPUT_TOKENS=4096 AI_TIMEOUT_SECONDS=300
```
For tracing, set `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`. Traces carry metadata only, never page text.
All the settings are listed in [`backend/.env.example`](backend/.env.example).

When enabled, `/analyze` results gain two fields:
- `ai_evidence`: the outcome, the validated claims with quotes, the validation statistics, the per-field precedence decisions and provenance.
- `ai_explanation`: sentences that each cite evidence.

The same data is stored in the nullable `analyses.ai_evidence` column. The frontend shows it in an **AI evidence check** panel on the result page, and per product on the comparison page (`/analytics/compare` returns a schema-checked copy). Each claim appears with its source quote, and the AI-written explanation is labelled separately from the deterministic verdict. When AI is off, nothing is shown. See [frontend/README.md](frontend/README.md#ai-evidence-panel).

### Requirement results

Each stated requirement is reported separately as met, not met or unknown, with the sources and excerpts that support it, and saved in history. The requirement score is `met / (met + not_met) × 10`: unknown requirements are excluded, not counted as failures, and when nothing can be checked the result is "Insufficient evidence" rather than 0/10. See [SCORING.md § Requirement score](backend/SCORING.md#requirement-score).

### MCP

```sh
cd backend && python -m app.mcp_server     # stdio; tools: analyze_product_url, compare_products
```

## Evaluation

The dataset has 54 labelled pages: 26 synthetic adversarial fixtures and 28 live Shopify product pages. Live HTML is git-ignored; only URLs, hashes and labels are committed.

The deterministic extractor has been measured. Current numbers and caveats are in [backend/eval/results/REPORT.md](backend/eval/results/REPORT.md).

A reviewed gold subset has 34 product pages from 11 stores, with labels checked by the assistant but not yet by a human. Both extractors are scored on it with the same metrics; see [backend/eval/results/gold/](backend/eval/results/gold/).

The AI-assisted path has been measured only with a free local model: llama3.2 3B Q4 via Ollama, on an RTX 3050 6 GB laptop GPU. It is too small for the strict evidence schema: 20 of 34 extractions failed validation. Its claims were 91.5% verbatim-quoted, and no requirement status was confidently wrong ([local report](backend/eval/results/gold/local/REPORT.md)).

**The Anthropic (Claude) evaluation has not been run.** It needs credentials and an approved budget. The harness is ready, with a hard per-call cost cap: `python -m eval.run_gold --ai --max-cost-usd 5`.

**Phase 2 verification (2026-12-11)** is in [backend/eval/results/phase2/](backend/eval/results/phase2/README.md). It has before/after reports on the gold and synthetic sets, a re-run of the local model with per-page schema diagnostics, and an 11-page real-retailer smoke test (Amazon India, Myntra, Croma, Campus Shoes, Snitch). All of these are small and developer-labelled: they show behaviour on specific pages and are not an independent benchmark.

Known limitations:
- The live browser walkthrough of the UI has not been done by the assistant (no browser access); a manual checklist is in [phase2/LIVE_UI_CHECKLIST.md](backend/eval/results/phase2/LIVE_UI_CHECKLIST.md).
- Pages that render prices or specifications client-side (Myntra specs and ratings, Snitch.co.in) yield what the served HTML contains, and no more.
- Requirement keywords are matched against the title, description and specifications only. A requirement such as "under 1500" is split into words and usually ends up unknown; budgets belong in the budget field.
- A single verifiable requirement can produce 10/10; the label always shows how many were verifiable.
