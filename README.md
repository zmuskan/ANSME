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
For tracing, set `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`. Traces carry metadata only, never page text.
All the settings are listed in [`backend/.env.example`](backend/.env.example).

When enabled, `/analyze` results gain two fields:
- `ai_evidence`: the outcome, the validated claims with quotes, the validation statistics, the per-field precedence decisions and provenance.
- `ai_explanation`: sentences that each cite evidence.

The same data is stored in the nullable `analyses.ai_evidence` column.

### MCP

```sh
cd backend && python -m app.mcp_server     # stdio; tools: analyze_product_url, compare_products
```

## Evaluation

The dataset has 54 labelled pages: 26 synthetic adversarial fixtures and 28 live Shopify product pages. Live HTML is git-ignored; only URLs, hashes and labels are committed.

The deterministic extractor has been measured. The AI-assisted extractor has **not been run yet**, because it needs credentials and an approved budget. Current numbers and caveats are in [backend/eval/results/REPORT.md](backend/eval/results/REPORT.md).
