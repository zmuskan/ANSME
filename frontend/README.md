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
- Checks: `npm test` (Node test runner over `tests/*.test.mjs`), `npm run typecheck`, `npm run build`.

### AI evidence panel

When the backend runs with AI enabled, an analysis may include `ai_evidence` and `ai_explanation`. A saved analysis keeps the explanation inside `ai_evidence`.

The result page then shows an **AI evidence check** section (`src/components/ai-evidence-panel.tsx`):

- the validation status: validated, validated after a correction, or unsupported claims removed;
- the extracted facts, features and requirement assessments, each with its verbatim source quote;
- any contradictions found on the page, and any value where the AI disagreed with the extracted one;
- the AI-written explanation. It is labelled as AI-written and separate from the verdict, and each sentence can be expanded to show the evidence it cites.

The panel never reads or changes the verdict, score or comparison winner. Those always come from the backend's deterministic engine.

It shows nothing when AI is disabled or the response predates the AI layer. If the AI step ran but failed, it shows a short notice. It does not display prompts, token counts, costs or prompt versions.

All parsing lives in `src/lib/ai-evidence.ts`, which treats the JSON as untrusted. `tests/ai-evidence.test.mjs` covers it.
