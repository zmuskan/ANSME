<!-- LOVABLE:BEGIN -->

> [!IMPORTANT]
> This project is connected to [Lovable](https://lovable.dev). Avoid rewriting
> published git history — force pushing, or rebasing/amending/squashing commits
> that are already pushed — as it rewrites history on Lovable's side and the
> user will likely lose their project history.
>
> Commits you push to the connected branch sync back to Lovable and show up in
> the editor, so keep the branch in a working state.

<!-- LOVABLE:END -->

- Identity: "hold the listing up to the light". Aubergine at night, a pale page by day, orange for actions, Besley for headings and quotes, Libre Franklin for the rest. No blue, no glow, no floating labels. The landing page has fixed colours; the other screens follow the theme setting. Tokens and component classes live in `src/styles.css`; use them instead of one-off colours.
- Yellow highlighter means text quoted word for word from a listing. Never use it for decoration.
- Green, gold and crimson mean met/worth it, caution and not met/skip. Always pair them with an icon and a word. Products A, B and C have their own fixed colours.
- Show only what the backend returned. No placeholder scores, invented progress or decorative charts. A missing value says so.
- Shared state lives in `src/lib/app-state.tsx`. Response parsing lives in plain `.ts` files in `src/lib`, so `npm test` can cover it.
- `src/data/sample-decision.json` is engine output. Regenerate it with `python -m eval.export_examples` from `backend/`; never edit it by hand.
- three.js loads only in the browser and only for the landing hero (`src/components/lamp`), with `public/media/hero*.webp` as the static fallback. It draws only while something moves.
