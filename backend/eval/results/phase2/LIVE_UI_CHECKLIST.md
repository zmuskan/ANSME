# Live UI walkthrough: manual checklist

**Status: not yet run.** The assistant had no browser access, so everything below still needs a person at a browser. The API underneath was checked live on 2026-12-11, in the Docker image against a throwaway Postgres:
- auth;
- SSRF refusals;
- `/analyze` with per-requirement results;
- `/analytics/compare` with carried AI evidence;
- history persistence;
- migrations.

These API checks do not show that the screens render correctly.

## 1. Set up a safe environment

Use a **throwaway database**. `backend/.env` points at a real database, and starting the backend applies migration `0003_requirement_results` to whatever `DATABASE_URL` names.

```sh
# Throwaway Postgres
docker run -d --name ansme-ui-pg -p 127.0.0.1:55432:5432 \
  -e POSTGRES_USER=ansme -e POSTGRES_PASSWORD=localonly -e POSTGRES_DB=ansme postgres:16-alpine

# Backend (new terminal, from backend/)
export DATABASE_URL=postgresql://ansme:localonly@127.0.0.1:55432/ansme
export FRONTEND_URLS=http://localhost:8080
# Sign-in uses your Supabase project: SUPABASE_URL/SUPABASE_ANON_KEY (or the VITE_ names) from backend/.env.
# Optional AI (free, local): AI_PROVIDER=openai_compatible OPENAI_COMPAT_BASE_URL=http://127.0.0.1:11434/v1 \
#   OPENAI_COMPAT_MODEL=ansme-llama3.2-16k:latest AI_MAX_CONTENT_CHARS=24000 AI_MAX_OUTPUT_TOKENS=4096 AI_TIMEOUT_SECONDS=300
./venv/Scripts/alembic upgrade head
./venv/Scripts/uvicorn app.main:app --port 8000

# Frontend (new terminal, from frontend/)
VITE_API_URL=http://127.0.0.1:8000 npm run dev      # serves http://localhost:8080
```

Open http://localhost:8080 with the browser developer tools open: check the Console and Network tabs.

## 2. Checklist

Record pass or fail and a screenshot for each item.

### Authentication
- [ ] Signed out, visiting `/workspace` or `/history` asks you to sign in (no data shown).
- [ ] Sign-in with your Supabase account works; sign-out returns to the sign-in screen.

### URL submission and validation
- [ ] An empty or invalid URL (e.g. `not a url`) is rejected with a visible message. The page does not crash.
- [ ] `http://127.0.0.1:8000/health` and `http://169.254.169.254/` are refused: the error is shown, and nothing is fetched.
- [ ] More than the allowed number of URLs cannot be submitted.

### Single-product analysis
URL: `https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html`. Requirements: `in stock, hardcover`.
- [ ] A loading state appears ("Analyzing…" button, analyzing screen), and the button cannot be double-submitted.
- [ ] The result shows the title, a price of 51.77 GBP, the verdict and the score.
- [ ] **Your requirements** shows `in stock` as **MET** with the excerpt "Availability: In stock (22 available)" · Specifications.
- [ ] `hardcover` shows **UNKNOWN** with the "not counted for or against" note.
- [ ] The score reads "10/10" with "from 1 of 2 requirements (1 met · 1 unverified)" on the line beneath, highlighted, plus a note that the other requirement is not reflected in the score. The "Requirements match" line in the details shows the same coverage.
- [ ] Requirements `under 1500` give **Insufficient evidence**, not 0/10.
- [ ] With AI on, the **AI evidence check** panel appears. If the model failed, a short notice appears instead; quotes are shown for any claims.
- [ ] With AI off, there is no AI panel and no errors in the console.

### Retailer pages (fixed extraction)
- [ ] Croma `https://www.croma.com/philips-2000-series-6-2l-1700-watt-digital-air-fryer-with-rapid-air-technology-black-/p/306892`: title without "Buy … Online - Croma", brand Philips, price ₹9,299. This was verified via the API on 2026-12-11; prices change.
- [ ] Requirement `at least 1500 w` on that page: **MET**, with the title or the "Power" line as evidence.
- [ ] Amazon India pages may show no price when the item is unavailable. That is expected. Note anything that looks like a CAPTCHA or block page, but do not try to bypass it.

### Blocked page and errors
- [ ] A URL that returns an error or a block page (e.g. a non-existent product path on a retailer) shows a per-URL error message. Other URLs in the same request still complete.
- [ ] Stop the backend and submit: a clear error appears (no endless spinner).

### Comparison (2–3 URLs)
Use the two URLs above, with the requirement `in stock`.
- [ ] Loading, then the comparison screen. The deterministic recommendation banner and the side-by-side table appear.
- [ ] Each "Requirements match" cell shows the score with its coverage beneath ("from X of N requirements (…)"), or "Insufficient evidence" with "none of N requirements could be checked".
- [ ] With requirements `in stock, hardcover` (one product can confirm `in stock`, the other may not), a highlighted note says the scores rest on different numbers of checked requirements.
- [ ] **Requirement results by product** (expandable) lists each product's MET / NOT MET / UNKNOWN rows.
- [ ] With AI on: **AI evidence by product** shows one panel, or "No AI evidence is available", per product. In the Network tab, the `/analytics/compare` response has `ai_evidence.product_a` / `product_b`.
- [ ] If one URL fails, the comparison still shows the successful products and lists the failure.

### History
- [ ] Both analyses appear in History; search filters them; CSV export downloads.
- [ ] Reopen an analysis: requirement rows and evidence appear as they did live, and so does the AI panel when it was stored.
- [ ] An analysis saved **before** this change, if you have one, reopens with its old score and the note "Per-requirement detail was not stored…".
- [ ] Delete removes the item. Signed in as a different user, the item is not visible.

### Layout
- [ ] Repeat the single-product and comparison checks at mobile width (~390 px): no overlapping text, and the requirement list and AI panels are readable.

## 3. Clean up

```sh
docker rm -f ansme-ui-pg
```
