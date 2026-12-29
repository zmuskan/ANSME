# Welcome to your Lovable project

This project was built with [Lovable](https://lovable.dev).

## Build with Lovable

Open your project in the [Lovable editor](https://lovable.dev) and keep building.

- **Ship faster**: describe what you want to build and Lovable handles the code.
- **Stay in sync**: connect the project to GitHub and every change made in Lovable is committed straight to your repository.
- **Full ownership**: this code is yours. Push to your repository and your changes sync back into Lovable, ready for your next prompt.

## Development

Prefer working locally? You need Node.js and npm — [install with nvm](https://github.com/nvm-sh/nvm#installing-and-updating).

```sh
git clone <this-repository-url>
cd <repository-name>
npm i
npm run dev
```

## Built with

- TanStack Start
- TypeScript
- React
- Tailwind CSS

## ANSME frontend notes

- The backend URL comes from `VITE_API_URL`. Sign-in uses Supabase (see `src/lib/supabase.ts`).
- Checks: `npm run lint`, `npm run typecheck`, `npm test` (Node test runner over `tests/*.test.mjs`), `npm run build`.
- `src/screens` holds one file per screen, `src/components` the shared pieces, and `src/lib` state, API calls and response parsing.
- The landing page and the sample decision use `src/data/sample-decision.json`, which is the engine's own output for two fictional listings. A backend test fails if the two drift apart.
- The hero model is generated in code (`src/components/headphones-model.ts`) with three.js (MIT). `scripts/render-media.mjs` renders the still images in `public/media` from the same model. It is skipped for reduced motion and when WebGL is missing.
- Fonts are Instrument Sans and Newsreader, both under the SIL Open Font License, bundled through Fontsource.

### AI evidence panel

When the backend runs with AI enabled, an analysis may include `ai_evidence` and `ai_explanation`. A saved analysis keeps the explanation inside `ai_evidence`.

The result page then shows an **AI evidence check** section (`src/components/ai-evidence-panel.tsx`):

- the validation status: validated, validated after a correction, or unsupported claims removed;
- the extracted facts, features and requirement assessments, each with its verbatim source quote;
- any contradictions found on the page, and any value where the AI disagreed with the extracted one;
- the AI-written explanation. It is labelled as AI-written and separate from the verdict, and each sentence can be expanded to show the evidence it cites.

The panel never reads or changes the verdict, score or comparison winner. Those always come from the backend's deterministic engine.

It shows nothing when AI is disabled or the response predates the AI layer. If the AI step ran but failed, it shows a short notice. It does not display prompts, token counts, costs or prompt versions.

The comparison page shows the same panel for each compared product, under **AI evidence by product**. It uses the server-checked copy returned by `/analytics/compare` (`src/lib/comparison-evidence.ts`); if the server returned `null` for a product, no panel is shown. Without compare data (for example if the compare call failed) it falls back to the product's own `/analyze` evidence. `tests/comparison-evidence.test.mjs` covers it.

All parsing lives in `src/lib/ai-evidence.ts`, which treats the JSON as untrusted. `tests/ai-evidence.test.mjs` covers it.

### Requirement results

When requirements are given, the result page lists each one under **Your requirements** (`src/components/requirement-results.tsx`) with **Met**, **Not met** or **Unverified**, a note for unverified or conflicting items, and the supporting excerpt with its source (title, description, specifications, or a validated AI quote). Deterministic and AI-merged results are rendered the same way.

The score is always shown with its coverage (`RequirementScore` in `src/components/requirement-results.tsx`), for example "5/10 from 2 of 3 requirements (1 met · 1 not met · 1 unverified)". Partial coverage is highlighted, so a 10/10 from 1 of 4 checkable requirements cannot be mistaken for a full match. When nothing could be checked it says so, never 0/10. The comparison table shows the same score and coverage, and adds a note when the products were scored on different numbers of checked requirements. Saved analyses reopen with the same detail; analyses saved before it was stored show their old score with a note. The comparison page lines the products up requirement by requirement, and says which one is met, not met or unverified for each. Parsing is in `src/lib/requirement-results.ts` (tests: `tests/requirement-results.test.mjs`).
