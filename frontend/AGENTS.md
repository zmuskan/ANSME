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

- Identity: "hold the listing up to the light", as a monochrome editorial page. Near-black `#101010` and charcoal `#191919`, warm ivory `#F5F3ED` and white paper, Besley for headings and quotes, Libre Franklin for the rest (including prices, because Besley has no rupee sign). Tokens and component classes live in `src/styles.css`; use them instead of one-off colours.
- Solid colours only. No CSS gradients, glass, blur, glow, purple or pink. Separate things with rules and space, not shadows or rounded cards. The only light effect is the real lamp in the three.js scene.
- Orange `#F36B3F` means an action. Yellow `#F2E46C` means text quoted word for word from a listing. Never use either for decoration.
- Green is met, muted red is not met, grey is unknown. Always pair them with an icon and a word. Products A, B and C are told apart by letter and shade, not by accent colours.
- Demo prices are in rupees with Indian digit grouping. Never convert a real listing's currency.
- Show only what the backend returned. No placeholder scores, invented progress or decorative charts. A missing value says so.
- Shared state lives in `src/lib/app-state.tsx`. Response parsing lives in plain `.ts` files in `src/lib`, so `npm test` can cover it.
- `src/data/sample-decision.json` is engine output. Regenerate it with `python -m eval.export_examples` from `backend/`; never edit it by hand.
- three.js loads only in the browser and only for the landing hero (`src/components/lamp`), with `public/media/hero*.webp` as the static fallback. It draws only while something moves.
