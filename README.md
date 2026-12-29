<p align="center">
  <img src="frontend/src/assets/favicon-6.png" alt="ANSME Logo" width="120">
</p>

<h1 align="center">ANSME 2.0</h1>

<p align="center">
  <strong>Don't Buy Dumb Stuff.</strong>
</p>

<p align="center">
  <a href="https://ansme-five.vercel.app/"><strong>🚀 Live Application</strong></a>
  &nbsp; · &nbsp;
  <a href="https://github.com/zmuskan/ANSME"><strong>GitHub Repository</strong></a>
</p>

<p align="center">
  An evidence-grounded product research and decision engine. Paste a retailer product URL with your budget and requirements, and ANSME extracts the listing, checks every requirement against what the page actually says, and returns a deterministic <strong>WORTH IT / CONSIDER / SKIP</strong> verdict with the evidence behind it.
</p>

<p align="center">
  <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.142-009688?logo=fastapi&logoColor=white">
  <img alt="React 19" src="https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black">
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white">
  <img alt="PostgreSQL on Supabase" src="https://img.shields.io/badge/PostgreSQL-Supabase-3ECF8E?logo=supabase&logoColor=white">
  <img alt="SQLAlchemy and Alembic" src="https://img.shields.io/badge/SQLAlchemy_2.1-Alembic-D71F00">
  <img alt="LangGraph" src="https://img.shields.io/badge/LangGraph-optional_AI_layer-1C3C3C">
  <img alt="MCP stdio server" src="https://img.shields.io/badge/MCP-stdio_server-6E56CF">
</p>

---

## Screenshots

> Fresh screenshots of the ANSME 2.0 interface will be added here. Each slot below describes the screen that belongs in it. The pre-2.0 screenshots remain in `frontend/public/` and can be overwritten in place.

### 1. Sign-in and landing

The entry screen (`/` redirects here) offers Google sign-in and guest access.

<!-- SCREENSHOT PLACEHOLDER: ANSME 2.0 Sign-in / landing page (/auth). Suggested path: frontend/public/auth.png -->

### 2. Product analysis workspace

Submit one or more product URLs, a budget and currency, and the requirements that matter to you.

<!-- SCREENSHOT PLACEHOLDER: ANSME 2.0 Workspace (/workspace). Suggested path: frontend/public/enquiry.png -->

### 3. Analysis in progress

<!-- SCREENSHOT PLACEHOLDER: ANSME 2.0 Analysis progress (/analyzing). Suggested path: frontend/public/analyzing.png -->

### 4. Verdict and score breakdown

The verdict, overall score, metric contributions, listing data completeness, and any inputs that were unknown.

<!-- SCREENSHOT PLACEHOLDER: ANSME 2.0 Result page: verdict, score breakdown, missing inputs (/result). Suggested path: frontend/public/result1.png -->

### 5. Requirement evidence

Each stated requirement marked MET, NOT MET or UNKNOWN, with the source and excerpt that support it, and the requirement score shown with its coverage.

<!-- SCREENSHOT PLACEHOLDER: ANSME 2.0 "Your requirements" panel with per-requirement evidence (/result). Suggested path: frontend/public/result2.png -->

### 6. AI evidence check (only when the AI layer is enabled)

Validated claims with their verbatim source quotes, and the AI-written explanation, labelled separately from the deterministic verdict.

<!-- SCREENSHOT PLACEHOLDER: ANSME 2.0 AI evidence check panel (/result, AI_PROVIDER set). Suggested path: frontend/public/ai-evidence.png -->

### 7. Product comparison

The head-to-head decision, per-dimension scores, requirement coverage per product, and the reason for the winner.

<!-- SCREENSHOT PLACEHOLDER: ANSME 2.0 Comparison results (/comparison). Suggested path: frontend/public/comparison.png -->

### 8. Requirement results and AI evidence by product

<!-- SCREENSHOT PLACEHOLDER: ANSME 2.0 Comparison: "Requirement results by product" and "AI evidence by product" (/comparison). Suggested path: frontend/public/comparison-evidence.png -->

### 9. Decision history

Search previous analyses, reopen results with their saved requirement evidence, export to CSV, and delete entries.

<!-- SCREENSHOT PLACEHOLDER: ANSME 2.0 History (/history). Suggested path: frontend/public/history.png -->

### 10. Product leaderboard

<!-- SCREENSHOT PLACEHOLDER: ANSME 2.0 Leaderboard (/leaderboard). Suggested path: frontend/public/leaderboard.png -->

### 11. Settings and privacy

History, personalised advice, notifications, leaderboard participation, theme, data export and history deletion.

<!-- SCREENSHOT PLACEHOLDER: ANSME 2.0 Settings and privacy (/settings). Suggested path: frontend/public/settings.png -->

---

## Table of Contents

- [What is ANSME?](#what-is-ansme)
- [Problem Statement](#problem-statement)
- [Core Capabilities](#core-capabilities)
- [How ANSME Works](#how-ansme-works)
- [System Architecture](#system-architecture)
- [Product Analysis Workflow](#product-analysis-workflow)
- [Extraction and Normalization Pipeline](#extraction-and-normalization-pipeline)
- [Evidence-Grounded AI Architecture](#evidence-grounded-ai-architecture)
- [Quote Validation and Hallucination Controls](#quote-validation-and-hallucination-controls)
- [Deterministic Verdict and Comparison Engine](#deterministic-verdict-and-comparison-engine)
- [Requirement-Level Assessment](#requirement-level-assessment)
- [LangGraph Workflows](#langgraph-workflows)
- [MCP Server](#mcp-server)
- [Technology Stack](#technology-stack)
- [Repository Structure](#repository-structure)
- [Backend Architecture](#backend-architecture)
- [Frontend Architecture](#frontend-architecture)
- [Database Design and Migrations](#database-design-and-migrations)
- [Security Architecture](#security-architecture)
- [Evaluation](#evaluation)
- [Known Limitations](#known-limitations)
- [Getting Started](#getting-started)
- [Environment Configuration](#environment-configuration)
- [Running Tests](#running-tests)
- [Running the MCP Server](#running-the-mcp-server)
- [Deployment Architecture](#deployment-architecture)
- [Roadmap](#roadmap)
- [Contributing and License](#contributing-and-license)
- [Author](#author)

---

## What is ANSME?

ANSME is a full-stack web application with a React/TypeScript frontend and a Python FastAPI backend. It turns a product listing into a structured, explainable purchase decision:

- **Extract** title, brand, price, currency, rating, review count and specifications from the retailer page.
- **Assess** each of your requirements against what the listing states, including numeric requirements such as "under 2 kg" or "at least 120 kg capacity".
- **Decide** with rule-based engines whose weights are documented and whose output can be recomputed by hand.
- **Compare** two analysed products on value, quality and requirement fit.
- **Keep** a history of decisions, a community leaderboard, and user privacy settings.

ANSME 2.0 is a reliability upgrade of the original application. It adds an optional AI evidence layer in which every model claim must quote the page verbatim and is validated before use; makes missing data explicitly *unknown* instead of silently scored; replaces the price-first comparison with a multi-factor model; hardens the backend against SSRF, abuse and prompt injection; introduces Alembic migrations; exposes analysis through an MCP server; and adds a labelled evaluation harness.

### Design principles

- **Deterministic decisions.** The verdict, the scores and the comparison winner come from rule-based engines. AI never sets them.
- **Evidence or nothing.** Every AI claim must quote the page verbatim, and quotes are checked against the exact text that was sent. Ungrounded claims are removed. A missing value stays unknown; it is never guessed.
- **Off by default.** With `AI_PROVIDER` unset, no AI code runs and responses keep their pre-AI shape. A test enforces this.
- **Untrusted pages.** Every outbound fetch is SSRF-checked, and page text is treated as data: injected instructions cannot change ratings or verdicts.
- **No sentiment claims.** ANSME does not collect review text, so it does not claim to analyse review sentiment.

---

## Problem Statement

Online shopping gives access to thousands of products, but deciding what to buy requires more than a title and a star rating. Buyers have to weigh specifications, price, their own requirements and trade-offs across sources, and product pages are often incomplete, inconsistent or written to persuade.

A rating alone does not establish whether an item suits a particular buyer, and a missing field is not the same as a bad one. ANSME treats purchasing as a structured decision problem: collect what the page actually states, evaluate each relevant signal, say clearly what could not be verified, and produce an interpretable verdict.

ANSME 2.0 was driven by the limitations the original version documented: confidence that did not reflect evidence quality, keyword matching that ignored negation, "sentiment" derived from star ratings, missing data scored as if it were real, and a comparison decided by price alone. Each of these is addressed below, and the remaining gaps are listed under [Known Limitations](#known-limitations).

---

## Core Capabilities

| Area | What is implemented |
|---|---|
| Product URL analysis | `POST /analyze` accepts up to 5 URLs (configurable) with optional requirements, budget and budget currency |
| Extraction | JSON-LD, microdata, Open Graph/meta and visible-text strategies for title, brand, price, currency, rating, review count, description, image and specifications |
| Normalization | Price parsing across locales (e.g. European decimals), currency detection, strike-through/MRP and shipping-threshold handling, Unicode cleanup of spec names and values |
| Requirement assessment | Per-requirement MET / NOT MET / UNKNOWN with sources and excerpts; negation-aware keyword matching; numeric matching with unit conversion |
| Verdict | Deterministic 0–10 score and WORTH IT / CONSIDER / SKIP, with unknown inputs excluded rather than invented |
| Comparison | `weighted_multi_factor_v2`: value, quality and requirements dimensions with category-specific weights, close-call tie-breakers and a confidence value |
| Evidence-grounded AI (optional) | Claude via the Anthropic SDK, or any OpenAI-compatible server; LangGraph workflows; strict Pydantic schema; quote validation; bounded repair; grounded explanations |
| Observability (optional) | Langfuse tracing with metadata only, never page text; structured JSON logs with request IDs |
| MCP | stdio server exposing `analyze_product_url` and `compare_products` |
| Persistence | History, analytics, price history, user preferences and leaderboard on PostgreSQL via SQLAlchemy and Alembic |
| Accounts | Supabase Google sign-in and anonymous guest sessions; JWTs verified by the backend |
| Evaluation | Synthetic, live and gold datasets with a harness that scores the deterministic and AI extractors on the same metrics |

---

## How ANSME Works

1. **Input.** The user signs in (Google or guest), submits product URLs, an optional budget and currency, and free-text requirements.
2. **Safe fetch.** Each URL is validated (public IP only, pinned connection, redirects re-checked) and fetched with size and time limits.
3. **Extraction.** The page is parsed into a structured product: title, brand, price, currency, rating, review count, specifications and cleaned text.
4. **Optional AI evidence.** If `AI_PROVIDER` is set, a LangGraph workflow asks the model for quote-backed evidence, validates every quote against the text it was sent, and fills only the gaps the deterministic extractor left.
5. **Requirement assessment.** Each requirement is matched deterministically (keywords with negation handling, numeric clauses by value), then merged per requirement with validated AI assessments if present.
6. **Verdict.** The verdict engine computes value, rating and confidence scores and the final WORTH IT / CONSIDER / SKIP.
7. **Optional explanation.** A second workflow writes 2–5 sentences that must each cite validated evidence.
8. **Persistence and presentation.** The result is stored (raw page text never is) and shown with its evidence, coverage and unknowns. Two results can then be compared.

---

## System Architecture

The original system diagram has been updated for 2.0: the review-analysis and keyword-retrieval services were removed, and the security, AI and MCP layers were added.

```mermaid
flowchart TB
    subgraph Client["Frontend: React 19 + TanStack Start (Vercel)"]
        UI["Routes: auth, workspace, analyzing,<br/>result, comparison, history,<br/>leaderboard, settings"]
        APIC["API client (lib/api.ts)"]
        SBC["Supabase JS client<br/>(Google OAuth, guest sessions)"]
        UI --> APIC
        UI --> SBC
    end

    subgraph Backend["Backend: FastAPI (Docker)"]
        MW["Middleware: request ID,<br/>body-size limit, CORS"]
        AUTH["JWT verification (auth.py)"]
        RL["Rate limiters"]
        ROUTES["Routes: /analyze, /analytics,<br/>/analytics/compare, /history,<br/>/leaderboard, /health"]
        SAFE["url_safety (SSRF guard)"]
        EXT["product_extractor<br/>+ normalization"]
        AI["app/ai (optional):<br/>LangGraph evidence and<br/>explanation workflows"]
        AN["analysis_engine<br/>+ numeric_requirements"]
        VE["verdict_engine"]
        CE["comparison_engine"]
        REPO["SQLAlchemy models<br/>and repositories"]
        MW --> AUTH --> RL --> ROUTES
        ROUTES --> SAFE --> EXT
        EXT --> AI
        EXT --> AN
        AI --> AN
        AN --> VE
        ROUTES --> CE
        ROUTES --> REPO
    end

    MCP["MCP stdio server<br/>(app/mcp_server.py)"]
    LLM["LLM provider (optional):<br/>Anthropic or OpenAI-compatible"]
    LF["Langfuse (optional)"]
    DB[("PostgreSQL<br/>(Supabase)")]
    SBA["Supabase Auth"]
    WEB(["Retailer product pages"])

    APIC -->|"Bearer JWT"| MW
    SBC --> SBA
    AUTH -.->|"remote verification<br/>if no JWT secret"| SBA
    SAFE --> WEB
    AI --> LLM
    AI -.-> LF
    REPO --> DB
    MCP --> SAFE
    MCP --> CE
```

| Layer | Responsibility |
|---|---|
| Frontend | Collects input, renders verdicts, requirement evidence, AI evidence (when present), comparison, history, leaderboard and settings. Treats all API JSON as untrusted when parsing. |
| API layer | Authentication, rate limiting, request validation (Pydantic), orchestration of the analysis services, persistence. |
| Extraction | Safe fetching and parsing of retailer HTML into a normalised product. |
| AI layer (optional) | Proposes quote-backed evidence; nothing is used until validated. Never decides. |
| Decision layer | Pure-Python deterministic engines for requirement assessment, verdict and comparison. |
| Persistence | PostgreSQL hosted on Supabase, accessed through SQLAlchemy repositories, schema managed by Alembic. |

---

## Product Analysis Workflow

Updated from the original "Analysis Pipeline" diagram to match the 2.0 request flow in `app/api/analyze.py`.

```mermaid
flowchart TD
    A["Product URLs, budget, currency,<br/>requirements"] --> B["POST /analyze<br/>(JWT, rate limits, input limits)"]
    B --> C["url_safety:<br/>public IP, pinned connection,<br/>re-checked redirects"]
    C --> D["product_extractor:<br/>fetch with size/time caps"]
    D --> E["Parse: JSON-LD, microdata,<br/>meta, visible text"]
    E --> F{"AI_PROVIDER set?"}
    F -->|"no (default)"| H
    F -->|yes| G["AI evidence workflow<br/>(validated, gap-filling only)"]
    G --> H["analysis_engine:<br/>requirement assessment,<br/>metric scores"]
    H --> I["verdict_engine:<br/>score and verdict"]
    I --> J{"AI explanations on?"}
    J -->|no| K
    J -->|yes| J2["Explanation workflow<br/>(must cite evidence IDs)"]
    J2 --> K["Response + Analysis row<br/>(no raw page text stored)"]
    K --> L["Frontend result page"]
    K --> M["History, analytics,<br/>leaderboard APIs"]
```

Every AI failure (provider error, timeout, schema-invalid output) degrades to the deterministic result with `ai_evidence.outcome = "failed"`; the analysis itself still succeeds.

---

## Extraction and Normalization Pipeline

`app/services/product_extractor.py` and `app/services/normalization.py` turn untrusted HTML into a structured product.

| Stage | Behaviour |
|---|---|
| Fetch | SSRF-safe client, honest user agent, response-size cap (2 MiB default), total timeout (25 s), at most 5 redirects, per-request and global concurrency limits |
| Structured data first | Product JSON-LD and microdata are preferred over visible text. When strict JSON-LD parsing fails, a narrowly scoped recovery handles exactly two known faults (raw control characters, up to two surplus closing braces) and keeps the result only if its name matches the page title and its offer URL is this page |
| Title and brand | Retailer title wrappers are avoided by preferring the product's own declared name; brand comes from structured data or bounded text patterns |
| Price and currency | Locale-aware number parsing; ISO currency or symbol detection; strike-through MRP, shipping thresholds and savings amounts are ignored |
| Rating and review count | Taken from structured `aggregateRating` or aggregate markup only. A star icon inside an individual review is never used as the product rating |
| Specifications | Tables and definition/bullet lists under specification headings; bidi marks, zero-width spaces, BOM and soft hyphens are removed from names and values (ZWJ/ZWNJ kept for Indic and Persian scripts) |
| Text for the AI layer | `cleaned_content`, `structured_data_text` and `spec_table_text` are kept in memory for validation only; they are never returned or stored |

Evidence completeness (`app/services/evidence_completeness.py`) reports the weighted share of key fields that were extracted. It measures how much data was found, not whether it is good, and the UI shows it as "Listing data completeness".

---

## Evidence-Grounded AI Architecture

The AI layer in `backend/app/ai/` is **disabled by default**. When enabled it proposes evidence; the deterministic engines still make every decision.

```mermaid
flowchart LR
    P["Source page<br/>(cleaned text, JSON-LD text,<br/>spec text)"] --> PR["prompts.py:<br/>budgeted, tagged sections,<br/>labelled untrusted"]
    PR --> M["LLM provider<br/>(structured JSON output)"]
    M --> S["schemas.py:<br/>strict Pydantic<br/>product_evidence.v1"]
    S --> V["validation.py:<br/>quote, number, currency,<br/>negation checks"]
    V -->|"failing claims"| X["Removed or downgraded<br/>to uncertain / unknown"]
    V -->|"grounded claims"| AE["Accepted evidence"]
    AE --> I["interpret.py:<br/>precedence rules,<br/>fill gaps only"]
    I --> D["Deterministic engines<br/>(verdict unchanged by AI)"]
    AE --> EX["explanation.py:<br/>sentences citing E1, E2, ..."]
```

| Module | Role |
|---|---|
| `schemas.py` | Strict evidence model (`extra="forbid"`, bounded lengths and counts). Claims are `stated` / `not_found` / `uncertain` with location-tagged verbatim quotes; requirements are `met` / `not_met` / `contradicted` / `unknown`. There is deliberately no review-sentiment field. |
| `validation.py` | Grounding checks against exactly the text that was sent (see next section). |
| `prompts.py` | Versioned prompts (`extract.v1`, `explain.v1`), per-section content budgets, truncation flags, neutralised closing tags. |
| `providers.py` | `AnthropicProvider` (default model `claude-opus-5-5`, adaptive thinking, explicit effort, JSON-schema output, typed errors) and `OpenAICompatibleProvider` for local or self-hosted servers such as Ollama, vLLM or llama.cpp. Provider HTTP clients ignore proxy variables and do not follow redirects. |
| `workflow.py`, `explanation.py` | LangGraph state machines (see [LangGraph Workflows](#langgraph-workflows)). |
| `interpret.py` | Applies validated evidence under the precedence rules below and builds the JSON-safe `ai_evidence` summary. |
| `evidence_transport.py` | Rebuilds and re-validates AI evidence the client sends back to `/analytics/compare`; anything malformed drops the whole summary. |
| `tracing.py` | Langfuse spans with metadata only (sizes, hashes, statuses, tokens, cost). Tracing failures are swallowed. |
| `pipeline.py` | Entry points used by the API; every failure degrades to the deterministic result. |

### Decision ownership

| Field | Deterministic extractor found it | Deterministic extractor did not |
|---|---|---|
| Price / currency | Kept; if the AI disagrees by more than 1%, a `conflict` is recorded | AI value used only if its quote contains the number and a matching currency |
| Rating, review count | Kept | AI value used **only if quoted from structured data**; page-text claims such as "rated 5 stars" are recorded as `not_used` |
| Brand | Kept | AI value used if grounded |
| Specifications | Kept | AI specs added under names not already present |
| Requirement status | Deterministic status per requirement | Merged per requirement (see [Requirement-Level Assessment](#requirement-level-assessment)) |
| Verdict, scores, comparison winner | Always deterministic | Always deterministic |

When AI is enabled, `/analyze` results gain `ai_evidence` (outcome, validated claims with quotes, validation statistics, precedence decisions, provenance) and `ai_explanation`. The same data is stored in the nullable `analyses.ai_evidence` column. Provenance records the model, prompt and schema versions, content SHA-256, attempts, tokens and estimated cost.

**Outcomes:** `validated` (first answer passed), `repaired` (a repair passed), `sanitized` (failing claims removed, the rest kept), `failed` (no usable answer; deterministic result unchanged), `skipped` (no provider or no content).

---

## Quote Validation and Hallucination Controls

The defence against hallucination and prompt injection is structural, not prompt-based. `app/ai/validation.py` checks each claim against the exact content that was sent to the model:

- **Verbatim quotes.** Quotes must be substrings of the sent text after NFKC, casefold, and quote/dash normalisation. Quotes tagged as structured data must occur in the JSON-LD text.
- **Numeric checks.** A claimed number must appear in its quote; a claimed currency must match the symbol or code quoted.
- **Polarity and negation.** `met` needs an affirming quote **and** no sentence in the sent content that denies the requirement, so one cherry-picked quote cannot outweigh a denial elsewhere. `not_met` needs a denying quote. `contradicted` needs two distinct quotes.
- **Numeric requirements.** The model's status for a numeric requirement must agree with the deterministic numeric matcher, or it is reset to `unknown`.
- **Conservative sanitising.** `sanitize_evidence` removes failing claims or downgrades them to `uncertain` / `unknown`. Absence of a mention is never `not_met`.
- **Trust boundary for ratings.** Ratings and review counts are accepted only from structured data, because seller copy ("Our customers rated us 5 stars!") and injected text both live in visible page text.
- **Bounded repair.** Validation errors are returned to the model for at most `AI_MAX_REPAIR_ATTEMPTS` rounds (default 1). If a repair is malformed, the last parseable answer is kept. A global semaphore and an overall timeout apply.
- **Grounded explanations.** Each explanation sentence must cite evidence IDs. The checker rejects unknown IDs, numbers not present in the cited evidence, a wrong verdict label, and claims about reviews, sentiment, durability or guarantees. One retry, then no AI explanation.
- **Tested adversarially.** Prompt-injection fixtures are part of the test suite (`tests/test_ai_workflow.py`, `tests/test_adversarial.py`) and the evaluation set (`syn-05`, `syn-22`).

---

## Deterministic Verdict and Comparison Engine

ANSME produces two deterministic judgements; neither uses an LLM. Full rules and a worked example are in [backend/SCORING.md](backend/SCORING.md).

### Single-product verdict (`app/services/verdict_engine.py`)

| Metric | Rule |
|---|---|
| Value | Unknown if the price is unusable; 7.0 with no budget; 10.0 within budget; reduced linearly by the overrun ratio above budget |
| Rating | rating × 2 on a 0–10 scale; unknown if missing |
| Confidence (in the data) | 10.0 if price and rating are both usable, 7.0 if one is, 3.0 if neither |
| Overall | `0.45·value + 0.45·rating + 0.10·confidence`; unknown metrics are excluded and the remaining weights renormalised |
| Decision gates | Few reviews, a low adjusted rating, being over budget, a contradicted requirement or no stock cap the score at **7.9**. A very poor rating or mostly contradicted requirements cap it at **5.9** |
| Evidence cap | If price or rating is unknown the overall score is capped at **7.9**, so WORTH IT always needs both |
| Verdict | ≥ 8.0 **WORTH IT** · ≥ 6.0 **CONSIDER** · < 6.0 **SKIP** |

`missing_inputs` lists what was unknown, and `contributions` always add up to the overall score. `decision_gates` gives the reason for each cap. The result also carries `decision_confidence`, `checks_before_buying` and `scenarios`.

### Pairwise comparison (`app/services/comparison_engine.py`, `weighted_multi_factor_v2`)

The original engine ranked price first, so a product one rupee cheaper won even at 2★ against 4.8★. The 2.0 engine first rules out a product that breaks a required requirement or is more than 10% over budget, when the other one fits. Otherwise it combines normalised dimensions, weighted up for the buyer's chosen priority:

| Dimension | Requires (for both products) | Formula |
|---|---|---|
| `value` | Price in one shared, known currency | Relative price, blended 50/50 with budget fit when a budget in that currency is given |
| `quality` | Published rating | `clamp((rating − 2.5) / 2.5)`, shrunk toward a 3.5 prior when both review counts are known or one is below 20 |
| `requirements` | At least one evaluable requirement each | `(met + 0.5·unverified) / total` |
| `review_sentiment` | Real review text | Never derived from star ratings; currently unavailable because review text is not collected |

Weights depend on the shared category (default, Electronics, Fashion, Beauty, Books, Home). A dimension is used only when it can be assessed for **both** products: missing data removes it rather than scoring it 0. Margins below 0.03 go to ordered tie-breakers (rating, requirement coverage, verified price, comparable overall score) and set `close_call`. Confidence is `coverage × (0.5 + 0.5 × min(completeness))`, halved for close calls. A rating backed by fewer than 20 reviews always produces a warning. The response includes a `requirement_matrix`, `trade_offs`, and a `robustness` check of which weights or price would change the winner.

---

## Requirement-Level Assessment

```mermaid
flowchart LR
    R["User requirements<br/>(free text)"] --> P["Parser:<br/>keywords, phrases,<br/>numeric clauses"]
    P --> K["Keyword matcher:<br/>title, description, specs;<br/>negation-aware"]
    P --> N["Numeric matcher:<br/>value + unit conversion,<br/>subject-scoped"]
    K --> D["Deterministic status<br/>per requirement"]
    N --> D
    AIV["Validated AI assessment<br/>(optional)"] --> MG["Per-requirement merge"]
    D --> MG
    MG --> A["requirement_assessments:<br/>status, sources, excerpts"]
    A --> SC["requirement_match =<br/>met / (met + not_met) × 10"]
    SC --> OUT["Result page and history<br/>(score shown with coverage)"]
    SC --> CMP["Comparison:<br/>requirements dimension"]
```

- **Statuses.** `met` (title, description or specifications state it), `not_met` (a stated value contradicts it, the listing denies it, or validated AI evidence quotes a denial), `unknown` (not stated, ambiguous or conflicting), `contradicted` (the page states both).
- **Negation.** A negator up to three words before the match in the same clause, or a trailing denial within six words ("is not supported", "not included"), makes the requirement `not_met`. Terms both affirmed and denied stay `unknown`.
- **Request language** (`app/services/requirement_language.py`). Separates required, preferred ("ideally") and avoided ("no leather") items, and leaves comparative, conditional, vague or contradictory items `unknown` with a note.
- **Numeric requirements** (`app/services/numeric_requirements.py`). "minimum capacity 120 kg", "under 2 kg" and "100–120 kg" are compared by value. Units are converted within one dimension only; a requirement is met only when every relevant stated value satisfies it; a contradicting value is `not_met`; missing, incompatible or conflicting values leave it `unknown`. When the requirement names a subject ("capacity"), only clauses mentioning that subject are used.
- **AI merge.** An AI `unknown` never overrides a deterministic status; a deterministic `unknown` takes the validated AI status; two different definite statuses become `unknown`. Results are labelled `requirement_method: "ai_validated"` or `"lexical"`.
- **Scoring.** Unverified requirements are excluded rather than counted as failures. If nothing is evaluable the score is `null` and the UI shows **Insufficient evidence**, never 0/10.
- **Coverage is always shown.** For example "10/10 from 1 of 4 requirements (1 met · 3 unverified)". Partial coverage is highlighted, and the comparison notes when products were scored on different numbers of checked requirements.
- **Persistence.** Per-requirement results are saved in `analyses.requirement_results` and reopen from history. Analyses saved before this change keep their original score and are labelled as older scores.

The requirement score is used by the comparison engine. In the single-product verdict it adds no points, but a contradicted required requirement caps the score.

---

## LangGraph Workflows

Both workflows are real state machines with branches, built with `langgraph.graph.StateGraph`.

**Evidence extraction** (`app/ai/workflow.py`):

```mermaid
stateDiagram-v2
    state route_start <<choice>>
    [*] --> route_start
    route_start --> skipped: no provider or no content
    route_start --> extract: provider and content
    extract --> check
    check --> finalize: passed
    check --> extract: failed, repair attempts left (errors fed back)
    check --> failed: invalid schema, no attempts left
    check --> finalize: ungrounded claims, no attempts left (sanitize)
    finalize --> [*]
    skipped --> [*]
    failed --> [*]
```

**Grounded explanation** (`app/ai/explanation.py`):

```mermaid
stateDiagram-v2
    state route <<choice>>
    [*] --> route
    route --> fallback: no provider or no evidence
    route --> generate: provider and evidence
    generate --> check
    check --> accept: every sentence grounded
    check --> generate: failed, one retry
    check --> fallback: failed, no retries left
    accept --> [*]
    fallback --> [*]
```

---

## MCP Server

`backend/app/mcp_server.py` is a **stdio-only** Model Context Protocol server, so MCP clients (for example Claude Desktop or Claude Code) can call ANSME directly.

```mermaid
flowchart LR
    C["MCP client"] <-->|"stdio (JSON-RPC)"| S["ansme MCP server<br/>python -m app.mcp_server"]
    S --> T1["analyze_product_url"]
    S --> T2["compare_products"]
    T1 --> V1["AnalyzeRequest validation<br/>+ rate limit 10/min"]
    T2 --> V2["CompareRequest validation<br/>+ rate limit 60/min"]
    V1 --> A["Same path as /analyze:<br/>SSRF guard, extractor,<br/>optional AI, verdict"]
    V2 --> B["comparison_engine<br/>(deterministic)"]
```

| Tool | Arguments | Behaviour |
|---|---|---|
| `analyze_product_url` | `url`, `requirements?`, `budget?`, `budget_currency?` | Runs the `/analyze` path for one URL, including SSRF protection and the optional AI layer. Does not write to the database. |
| `compare_products` | `product_a`, `product_b`, `context?` | Runs the deterministic comparison. |

Inputs are validated with the HTTP schemas, errors are returned as MCP tool errors, and each tool has a process-wide rate limit. There is no network transport, because it would need authentication that is not implemented.

---

## Technology Stack

| Layer | Technologies |
|---|---|
| Frontend framework | React 19, TypeScript 5, TanStack Start, TanStack Router, TanStack React Query |
| Build | Vite 8 (Nitro server output) |
| UI | Radix UI primitives, custom components, Tailwind CSS 4, `tw-animate-css`, Lucide icons, Motion, Recharts |
| Forms and validation | React Hook Form, Zod |
| Auth client | Supabase JS (Google OAuth, anonymous guest sessions) |
| Backend | Python 3.12 (Docker image), FastAPI 0.142, Uvicorn, Pydantic 2 |
| Fetching and parsing | HTTPX, Beautiful Soup 4, lxml, Trafilatura, jusText |
| Persistence | PostgreSQL (Supabase), SQLAlchemy 2.1, psycopg2, Alembic |
| Auth (server) | PyJWT (HS256 local verification) or Supabase Auth remote verification |
| AI layer (optional) | LangGraph, Anthropic SDK, OpenAI-compatible HTTP, Langfuse |
| MCP | `mcp` Python SDK, stdio transport |
| Testing | Python `unittest` (389 tests), Node test runner (33 tests), `tsc --noEmit` |
| Quality | ESLint, TypeScript ESLint, Prettier |
| Deployment | Vercel (frontend), Docker image with healthcheck (backend), Supabase (database and auth) |

All Python dependencies, including transitive ones, are pinned in `backend/requirements.txt`. `anthropic` and `langfuse` are imported only when configured; `mcp` only by the MCP server.

---

## Repository Structure

```text
ANSME/
├── backend/
│   ├── app/
│   │   ├── ai/                     # Optional evidence layer
│   │   │   ├── schemas.py          #   strict Pydantic evidence model
│   │   │   ├── validation.py       #   quote / number / negation grounding
│   │   │   ├── prompts.py          #   versioned prompts, content budgets
│   │   │   ├── providers.py        #   Anthropic + OpenAI-compatible providers
│   │   │   ├── workflow.py         #   LangGraph evidence workflow
│   │   │   ├── explanation.py      #   LangGraph explanation workflow
│   │   │   ├── interpret.py        #   precedence rules, ai_evidence summary
│   │   │   ├── evidence_transport.py
│   │   │   ├── tracing.py          #   Langfuse, metadata only
│   │   │   └── pipeline.py         #   entry points used by the API
│   │   ├── api/                    # analyze, analytics, history, leaderboard, health
│   │   ├── core/                   # config, logging, middleware, rate_limit
│   │   ├── db/database.py          # engine and session
│   │   ├── models/                 # Analysis, Evidence, PriceHistory, UserPreference
│   │   ├── repositories/           # data access per model
│   │   ├── schemas/analyze.py      # request/response schemas
│   │   ├── services/
│   │   │   ├── url_safety.py       #   SSRF guard
│   │   │   ├── product_extractor.py
│   │   │   ├── normalization.py
│   │   │   ├── analysis_engine.py  #   requirement assessment, metrics
│   │   │   ├── numeric_requirements.py
│   │   │   ├── evidence_completeness.py
│   │   │   ├── verdict_engine.py
│   │   │   └── comparison_engine.py
│   │   ├── auth.py                 # Supabase JWT verification
│   │   ├── mcp_server.py           # stdio MCP server
│   │   └── main.py                 # FastAPI app
│   ├── alembic/versions/           # 0001_baseline, 0002_ai_evidence, 0003_requirement_results
│   ├── migrations/                 # legacy SQL 001–006 (reference only)
│   ├── eval/                       # datasets, fixtures, harness, results
│   ├── tests/                      # unittest suite and HTML fixtures
│   ├── ARCHITECTURE.md · SCORING.md · MIGRATIONS.md
│   ├── Dockerfile · docker-entrypoint.sh
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── public/                     # screenshots, favicon, robots.txt
│   ├── src/
│   │   ├── assets/                 # logo (favicon-6.png) and page backgrounds
│   │   ├── components/
│   │   │   ├── ai-evidence-panel.tsx
│   │   │   ├── requirement-results.tsx
│   │   │   └── ui/                 # Radix-based component library
│   │   ├── hooks/
│   │   ├── lib/                    # api, auth, supabase, parsers for AI evidence,
│   │   │                           # requirement results, comparison evidence
│   │   ├── routes/                 # auth, workspace, analyzing, result, comparison,
│   │   │                           # history, leaderboard, settings
│   │   ├── router.tsx · server.ts · start.ts · styles.css
│   ├── tests/                      # Node test runner suites
│   ├── package.json
│   └── .env.example
└── README.md
```

---

## Backend Architecture

### API

| Method and path | Auth | Purpose |
|---|---|---|
| `POST /analyze` | User | Analyse 1–5 URLs with optional requirements and budget; persists each result |
| `GET /analytics` | User | Aggregated analytics for the signed-in user |
| `POST /analytics/compare` | User | Deterministic pairwise comparison; returns re-validated per-product AI evidence when supplied |
| `GET /history` | User | The caller's analysis history (`limit`/`offset` paging) |
| `GET /history/{analysis_id}` | User (owner) | Full saved analysis, including `requirement_results` |
| `DELETE /history/{analysis_id}` | User (owner) | Delete an analysis and its dependent rows |
| `GET /leaderboard/participation` · `PUT /leaderboard/participation` | User | Read or change leaderboard opt-in |
| `GET /leaderboard` | Public (IP rate-limited) | Highest- and lowest-scored analyses from opted-in users, without identifiers |
| `GET /health` · `GET /health/ready` | Public | Liveness; readiness also checks the database |

Interactive docs (`/docs`, `/openapi.json`) are available in development and disabled when `ENVIRONMENT=production`.

### Service layering

Route handlers in `app/api/` do authentication, limits and orchestration only. Extraction, assessment, verdict and comparison logic live in `app/services/` as pure or near-pure modules with no web dependencies, which is what lets the same code serve the HTTP API, the MCP server and the evaluation harness. Persistence goes through repository classes in `app/repositories/`.

### Backwards compatibility

- With `AI_PROVIDER` unset, responses have exactly the pre-AI shape (enforced by a test).
- New response fields are additive: `analysis.requirement_summary`, `analysis.requirement_assessments`, `requirement_results` on `/history/{id}`, and `ai_evidence` on `/analytics/compare`.
- `sentiment_score` (a rescaled star rating presented as sentiment) is no longer computed or exposed; the legacy column is kept and new rows store `NULL`.
- The unauthenticated `/analytics/review-analysis` endpoint and the keyword-only retrieval and lexical sentiment services were removed, because they produced misleading output.

More detail: [backend/ARCHITECTURE.md](backend/ARCHITECTURE.md).

---

## Frontend Architecture

The frontend is a TanStack Start application (React 19, TypeScript, Vite) with file-based routes:

| Route | Purpose |
|---|---|
| `/` | Redirects to `/auth` |
| `/auth` | Google sign-in and guest access |
| `/workspace` | URL, budget, currency and requirement input |
| `/analyzing` | Progress while the backend analyses |
| `/result` | Verdict, score breakdown, missing inputs, completeness, "Your requirements", AI evidence check |
| `/comparison` | Head-to-head decision, requirement results and AI evidence by product |
| `/history` | Search, reopen, CSV export, delete |
| `/leaderboard` | Community leaderboard |
| `/settings` | Preferences, privacy, export and deletion |

Key 2.0 components:

- **`components/requirement-results.tsx`** renders MET / NOT MET / UNKNOWN per requirement with its source and excerpt, and `RequirementScore` always pairs the score with its coverage.
- **`components/ai-evidence-panel.tsx`** shows the validation status, each claim with its verbatim quote, contradictions and disagreements, and the AI-written explanation, labelled separately from the verdict. It never reads or changes the verdict, score or winner, and renders nothing when AI is off.
- **`lib/ai-evidence.ts`, `lib/requirement-results.ts`, `lib/comparison-evidence.ts`** parse API JSON defensively as untrusted input.

The API base URL comes from `VITE_API_URL` (default `http://127.0.0.1:8000`). See [frontend/README.md](frontend/README.md) for component details.

---

## Database Design and Migrations

| Model | Table contents |
|---|---|
| `Analysis` | Owner `user_id`, URL, title, brand, price (raw and parsed) and currency, rating, review count, category, overall score, verdict, `requirement_match`, metrics and score breakdown, pros/cons and risk flags, explanation, timing, nullable `ai_evidence` and `requirement_results` JSON, legacy `sentiment_score` (no longer written) |
| `Evidence` | Source type, evidence text and quality score per analysis (cascade delete) |
| `PriceHistory` | Price, raw price text and currency captured per analysis (cascade delete) |
| `UserPreference` | Per-user leaderboard-sharing opt-in (`share_to_leaderboard`) |

Schema changes are managed by **Alembic**, in a single linear chain:

| Revision | Parent | Change |
|---|---|---|
| `0001_baseline` | — | Adopts any existing database without data loss: creates missing tables, columns and indexes matching legacy SQL `001`–`006`; drops nothing; downgrade is a no-op |
| `0002_ai_evidence` | `0001_baseline` | Adds nullable `analyses.ai_evidence` (idempotent) |
| `0003_requirement_results` | `0002_ai_evidence` | Adds nullable `analyses.requirement_results` (idempotent) |

Rules: migrations are additive (expand → migrate → contract across releases), never drop user data in `upgrade()`, and `alembic check` must report no drift. The legacy SQL files in `backend/migrations/` are kept for reference only. `AUTO_CREATE_TABLES=true` (which runs `create_all()`) exists only for throwaway local databases. **Back up a production database before its first `alembic upgrade head`.** See [backend/MIGRATIONS.md](backend/MIGRATIONS.md).

---

## Security Architecture

| Threat | Control |
|---|---|
| SSRF via submitted URLs | `url_safety.py`: scheme and syntax checks, DNS resolution to public IPs only, connection pinned to the checked IP, every redirect re-validated, redirect count capped |
| Oversized or slow pages | Response-size cap, total timeout, per-request and global scrape concurrency limits |
| Abuse and cost | Per-user sliding-window limits: 6 analyze requests/min, 60 URLs/hour, 2 in flight, 60 compares/min; public endpoints 60/min per IP; HTTP 429 with `Retry-After` |
| Oversized requests | Body-size limit middleware (256 KiB default), URL count and length limits, requirement length limit |
| Authentication | Supabase access tokens verified locally (HS256 with `SUPABASE_JWT_SECRET`, audience and issuer checks) or remotely against Supabase Auth with a short-lived cache |
| Authorization | History entries are scoped to their owner; leaderboard sharing is opt-in |
| Prompt injection | Page content wrapped and labelled as untrusted; every claim must be quoted; ratings only from structured data; the model never sets the verdict; explanations cite only validated evidence |
| Data minimisation | Raw page text is never stored or returned; traces carry metadata only; API keys come from the environment and are never logged |
| Browser access | CORS restricted to `FRONTEND_URLS` (`*` is ignored); errors still carry CORS headers so they are readable |
| Production surface | `/docs` and `/openapi.json` disabled in production; non-root Docker user; `--no-server-header`; request IDs on every response |

Rate-limit state is per process. With several workers or replicas the effective limit multiplies, so the Docker image defaults to `WEB_CONCURRENCY=1`.

---

## Evaluation

### Decision-quality benchmark

`python -m eval.run_decisions` runs labelled, fictional cases through the production code, and a test fails if any case regresses. The baseline was recorded before the engines changed.

| Measure | Before | After |
|---|---|---|
| Requirement status, wording not seen while writing the rules (42) | 36% | **81%** on the first run |
| No false credit, same cases (27) | 33% | **85%** on the first run |
| Requirement status, development and holdout (70) | 33% | 100% |
| Extraction fields (46) | 33% | 100% |
| Verdict (14) | 36% | 100% |
| Pairwise winner (12) | 67% | 100% |

Only the first two rows estimate performance on new wording. The others were visible while the rules were written, so they are regression checks. All cases were written by the assistant. On the older 26-page synthetic set, requirement accuracy rose from 66.7% to 86.0% (49/57) with 0 confidently wrong. The live and gold tables below were **not** re-run after these changes, because their page snapshots are not in the repository.

The evaluation harness lives in `backend/eval/`; datasets, method and every result file are documented in [backend/eval/README.md](backend/eval/README.md) and [backend/eval/results/phase2/README.md](backend/eval/results/phase2/README.md).

### What kind of evidence each number is

| Dataset | Size | Labels | What it shows |
|---|---|---|---|
| **Synthetic fixtures** | 26 fictional pages | Correct by construction | Behaviour on purpose-built and adversarial cases (negation, contradictions, strike-through prices, mixed currencies, prompt injection, seller "5 stars" claims). **Not** accuracy on real retailers |
| **Live Shopify set** | 28 pages, 7 stores | Draft labels from each store's product JSON, unreviewed | Field accuracy on real pages with known label noise |
| **Gold development subset** | 34 scored pages, 11 stores | Reviewed by the assistant (Claude), **not yet by a human** | Field and requirement accuracy. Fixes were developed while looking at these pages, so it is **not an independent benchmark** |
| **Retailer smoke test** | 11 pages, 5 Indian retailers | Developer-chosen, checked against received HTML | Behaviour on Amazon India, Myntra, Croma, Campus Shoes and Snitch. A smoke test, not a benchmark |

There are **no independently verified benchmark results** and **no production evaluation** yet.

### Deterministic extractor: gold subset (34 pages)

| Metric | Before Phase 2 (`4748397`) | Current |
|---|---|---|
| Title accuracy | — | 100% |
| Brand F1 | 66.7% | 92.0% (P 95.8%, R 88.5%) |
| Price / currency F1 | 96.7% | 96.7% |
| Spec recall | 9/13 | 13/13 |
| Spec precision (exhaustively labelled rows) | 14.3% (2/14) | 100% (4/4) |
| Requirement accuracy (n = 18) | 61.1% | 72.2% |
| Requirement unknown rate | 38.9% | 27.8% |
| Confidently wrong requirement statuses | 0 | 0 |

With only 18 labelled requirements, one page moves the rate by about 5.6 points.

### Deterministic extractor: synthetic fixtures (26 pages)

Title, brand, price, currency, rating and review count: 100%. Spec recall 45/45. Requirement accuracy 66.7% (n = 57) with **0 confidently wrong**, but a 52.6% unknown rate: the deterministic matcher found only 1 of 14 `not_met` requirements, because it rarely proves a negative and marks them unknown instead.

### Live Shopify set (keyword baseline, 28 pages)

Title 85.7%, brand 89.3% (up from 64.3%), price and currency 78.6% with 0 wrong prices. Most title "errors" are colourway suffixes present in the store JSON but not in the page heading.

### Retailer smoke test (11 pages)

| Field | Before fixes | After fixes |
|---|---|---|
| Title correct | 9/11 | 11/11 |
| Brand present (none wrong) | 9/11 | 11/11 |
| Price present (none wrong) | 5/11 | 7/11 |
| Rating present | 6/11 (1 wrong) | 7/11 (0 wrong) |

The four remaining missing prices are page limitations (three Amazon items without an offer, one sold-out page with the price only in script data). Each fix has a regression test on invented HTML that copies the page structure (`tests/test_retailer_regressions.py`); no retailer HTML is committed.

### Model evaluation: local model only

The AI path has been measured only with a free local model: **llama3.2 3B (Q4) via Ollama** on an RTX 3050 6 GB laptop GPU.

| Requirement metric | Gold: det. | Gold: merged | Synthetic: det. | Synthetic: merged |
|---|---|---|---|---|
| Accuracy | 72.2% | 72.2% | 66.7% | 75.4% |
| Unknown rate | 27.8% | 27.8% | 52.6% | 43.9% |
| Confidently wrong | 0 | 0 | 0 | 0 |

- 24 of 34 gold extractions and 16 of 26 synthetic extractions **failed** the strict schema, mostly specification and feature claims emitted without the required quotes. The model is too small for this schema.
- Quotes that were returned were 92.7% (gold) and 98.1% (synthetic) verbatim; unsupported claims were removed before use.
- On the synthetic set the per-requirement merge changed 5 statuses, each from unknown to a correct `not_met`. On gold it changed nothing.
- Validation behaved as designed: nothing ungrounded reached a verdict.

**The Anthropic (Claude) evaluation has not been run.** It needs credentials and an approved budget. The harness is ready, with a hard cost cap that meters every call, including repairs and explanations:

```sh
python -m eval.run_gold --ai --max-cost-usd 5
```

---

## Known Limitations

- **No production or independent evaluation.** All numbers above are on small, developer-labelled sets; Claude has not been evaluated; the manual live-UI walkthrough ([LIVE_UI_CHECKLIST.md](backend/eval/results/phase2/LIVE_UI_CHECKLIST.md)) has not been run.
- **AI is off by default** and production AI inference is unvalidated.
- **Client-side rendering.** Pages that render prices, specs or ratings with JavaScript (e.g. Myntra specs and ratings, Snitch.co.in) yield only what the served HTML contains.
- **Anti-bot pages.** Some retailers block automated fetches (e.g. three Decathlon pages returned HTTP 403); ANSME does not work around blocks or CAPTCHAs.
- **No review text.** Review sentiment is not collected or claimed, so the `review_sentiment` comparison dimension is currently unavailable.
- **Requirement matching is heuristic.** Rules do not understand language, and it reads only the title, description and specifications. On wording it had not seen, about 1 requirement in 5 got the wrong status: half were false matches and half were left unknown or missed. One known false match remains: "something that lasts" is matched by "Built to last".
- **Coverage vs ratio.** A single verifiable requirement can score 10/10, so the UI always shows coverage.
- **No currency conversion.** Prices in different currencies are not compared.
- **AI path and preferences.** With AI enabled, preferences are tracked per phrase, not per keyword.
- **Store-wide ratings.** Some stores declare the same aggregate rating on every product; ANSME reports what the page declares.
- **Per-process rate limits.** They do not coordinate across replicas.
- **The MCP server is stdio-only**, with no authenticated network transport.

---

## Getting Started

### Prerequisites

- Python 3.12 (the Docker image) or 3.13 (also tested locally).
- A current Node.js LTS release and npm (developed with Node 24).
- A PostgreSQL database. For local work use a local or throwaway database, **not production**.
- A Supabase project for authentication (or use the existing project's public URL and anon key).

### 1. Clone the repository

```bash
git clone https://github.com/zmuskan/ANSME.git
cd ANSME
```

### 2. Backend

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1          # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env               # macOS/Linux: cp .env.example .env
```

Fill in `DATABASE_URL` and the Supabase settings, then apply migrations **to your local or development database**:

```bash
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

API documentation: http://localhost:8000/docs

### 3. Frontend

In a second terminal:

```bash
cd frontend
npm install
```

Create `frontend/.env` from `frontend/.env.example`, set `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY`, and set `VITE_API_URL` if the backend is not at `http://127.0.0.1:8000`. Then:

```bash
npm run dev          # development server
npm run build        # production build
npm run lint         # ESLint
```

### 4. Enabling the AI evidence layer (optional)

Anthropic (Claude):

```sh
ant auth login                    # or set ANTHROPIC_API_KEY
AI_PROVIDER=anthropic             # default model claude-opus-5-5 (AI_MODEL), AI_EFFORT=medium
```

A local model through Ollama, with no API cost:

```sh
# Ollama's default 4096-token context is too small for the extraction prompt.
printf 'FROM llama3.2:latest\nPARAMETER num_ctx 16384\n' > Modelfile && ollama create ansme-llama3.2-16k -f Modelfile
AI_PROVIDER=openai_compatible
OPENAI_COMPAT_BASE_URL=http://127.0.0.1:11434/v1
OPENAI_COMPAT_MODEL=ansme-llama3.2-16k:latest
AI_MAX_CONTENT_CHARS=24000 AI_MAX_OUTPUT_TOKENS=4096 AI_TIMEOUT_SECONDS=300
```

For tracing, set `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`.

---

## Environment Configuration

Every setting is documented in [`backend/.env.example`](backend/.env.example) and [`frontend/.env.example`](frontend/.env.example).

| Variable | Where | Default | Purpose |
|---|---|---|---|
| `DATABASE_URL` | backend | required | PostgreSQL connection string |
| `SUPABASE_JWT_SECRET` | backend | — | Preferred: verify tokens locally |
| `SUPABASE_URL`, `SUPABASE_ANON_KEY` | backend | — | Remote token verification fallback |
| `FRONTEND_URLS` | backend | `http://localhost:8080,…` | CORS origins |
| `ENVIRONMENT` | backend | `development` | `production` hides `/docs` |
| `AUTO_CREATE_TABLES` | backend | `false` | Dev only; use Alembic |
| `RUN_MIGRATIONS` | Docker | `true` | Entry point runs `alembic upgrade head` before starting |
| `RATE_LIMIT_ENABLED`, `ANALYZE_*`, `COMPARE_*`, `PUBLIC_*` | backend | see example | Rate limits |
| `SCRAPE_*`, `MAX_*` | backend | see example | Fetch and request limits |
| `AI_PROVIDER` | backend | `none` | `none` · `anthropic` · `openai_compatible` |
| `AI_MODEL`, `AI_EFFORT` | backend | `claude-opus-5-5`, `medium` | Anthropic model settings |
| `AI_TIMEOUT_SECONDS`, `AI_MAX_OUTPUT_TOKENS`, `AI_MAX_CONTENT_CHARS`, `AI_MAX_REPAIR_ATTEMPTS`, `AI_EXPLANATIONS_ENABLED`, `AI_GLOBAL_CONCURRENCY` | backend | `90`, `16000`, `60000`, `1`, `true`, `4` | AI workflow bounds |
| `OPENAI_COMPAT_BASE_URL`, `OPENAI_COMPAT_MODEL`, `OPENAI_COMPAT_API_KEY` | backend | — | Local or self-hosted model |
| `ANTHROPIC_API_KEY` | backend | — | Or use `ant auth login` |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` | backend | — | Optional tracing |
| `VITE_API_URL` | frontend | `http://127.0.0.1:8000` | Backend base URL |
| `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` | frontend | — | Supabase client |

**Never commit `.env`, `.env.local`, database passwords, JWT secrets, service-role keys or API keys.** `.env` files are git-ignored; only `.env.example` files are tracked. Frontend `VITE_*` variables are bundled into the browser and are not secret.

---

## Running Tests

Backend (from `backend/`; the tests use in-memory SQLite and make no network or paid API calls):

```bash
python -m unittest discover -s tests          # 414 tests
python -m unittest tests.test_security        # e.g. one module
```

Coverage includes extraction and retailer regressions, spec and brand extraction, requirement matching, numeric requirements, requirement merge and scoring, the comparison engine, AI validation, workflows and providers (with a scripted provider), adversarial prompt-injection pages, the MCP server, security (SSRF, auth, limits), reliability and migrations, user data APIs, and the evaluation budget meter.

Frontend (from `frontend/`):

```bash
npm test             # Node test runner over tests/*.test.mjs (33 tests)
npm run typecheck    # tsc --noEmit
npm run build
```

Evaluation (from `backend/`; deterministic runs are free):

```bash
python -m eval.run_eval                       # keyword baseline on synthetic + live
python -m eval.run_decisions                  # decision-quality benchmark
python -m eval.run_gold                       # gold subset
python -m eval.run_gold --ai --max-cost-usd 5 # billed; requires credentials
```

---

## Running the MCP Server

```bash
cd backend
python -m app.mcp_server
```

The server speaks MCP over stdio. To register it with an MCP client, point the client at the backend's Python interpreter with the arguments `-m app.mcp_server` and the working directory `backend/`. It uses the same environment variables as the API (the AI layer is used only if `AI_PROVIDER` is set) and does not write to the database.

---

## Deployment Architecture

```mermaid
flowchart LR
    U["Browser"] --> V["Vercel:<br/>TanStack Start frontend<br/>ansme-five.vercel.app"]
    V -->|"HTTPS + Supabase JWT"| B["Backend container<br/>(Dockerfile, separately hosted)"]
    U --> SA["Supabase Auth"]
    B --> DB[("Supabase PostgreSQL")]
    B -.-> SA
    B --> R(["Retailer pages"])
    B -.->|"optional"| L["LLM provider"]
    B -.->|"optional"| LF["Langfuse"]
```

- **Frontend:** deployed on Vercel at https://ansme-five.vercel.app/.
- **Backend:** a slim, non-root `python:3.12-slim` image with a `/health` container healthcheck. `docker-entrypoint.sh` runs `alembic upgrade head` (additive and idempotent) unless `RUN_MIGRATIONS=false`, then starts Uvicorn with proxy headers, `--no-server-header` and `WEB_CONCURRENCY` workers (default 1).
- **Database and auth:** the existing Supabase project provides PostgreSQL and authentication.
- **Release checklist:** back up the database before the first Alembic run against it, set `ENVIRONMENT=production`, `FRONTEND_URLS` and `SUPABASE_JWT_SECRET`, and leave `AI_PROVIDER` unset unless the AI layer has been evaluated and budgeted.

---

## Roadmap

- Run the Claude evaluation on the gold subset within an approved budget.
- Have a human confirm the gold labels, and build a held-out set that was not used during development.
- Run the manual live-UI checklist against the deployed application.
- Collect real review text with source attribution before re-enabling the review-sentiment dimension.
- Handle client-side-rendered retailers without bypassing access controls.
- Move rate limiting to a shared store for multi-replica deployments.
- Add an authenticated network transport for the MCP server.

---

## Contributing and License

Issues and pull requests are welcome. Before opening a pull request, run the backend tests, `npm test`, `npm run typecheck` and `npm run build`, and write new schema changes as additive Alembic revisions (see [backend/MIGRATIONS.md](backend/MIGRATIONS.md)). Never commit `.env` files or retailer HTML snapshots.

No license file has been published yet, so all rights are reserved by the author by default.

---

## Author

**Zaiba Muskan**

- **GitHub:** [github.com/zmuskan](https://github.com/zmuskan)
- **LinkedIn:** [Zaiba Muskan](https://www.linkedin.com/in/zaiba-muskan-dm-983055388/)
- **Live Application:** [ANSME](https://ansme-five.vercel.app/)
- **Repository:** [zmuskan/ANSME](https://github.com/zmuskan/ANSME)
