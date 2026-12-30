import { useNavigate } from "@tanstack/react-router";
import { type FormEvent, useState } from "react";
import { LampHero } from "@/components/lamp/hero";
import type { Listing } from "@/components/lamp/listing";
import { ScoreScale, Status, Verdict } from "@/components/primitives";
import { Shell } from "@/components/shell";
import { SAMPLE, SAMPLE_NEEDS, verdictFor } from "@/data/sample";
import type { SuccessfulProduct } from "@/lib/api";
import { useAnsme } from "@/lib/app-state";
import { pairView } from "@/lib/decision-view";
import { formatPrice } from "@/lib/format";
import { buildRequirementView, type RequirementRow } from "@/lib/requirement-results";

const [marlo, pell] = SAMPLE.products as [SuccessfulProduct, SuccessfulProduct];

function rowsOf(product: SuccessfulProduct): RequirementRow[] {
  const view = buildRequirementView(product.analysis);
  return view.kind === "results" ? view.rows : [];
}
const marloRows = rowsOf(marlo);
const pellRows = rowsOf(pell);
const budget = formatPrice(SAMPLE.budgetValue, SAMPLE.request.budgetCurrency);

/** The engine's own wording for each need, such as "no flicker" for "flicker-free". */
const LISTING: Listing = {
  title: marlo.title,
  brand: marlo.brand ?? "",
  price: formatPrice(marlo.price, marlo.price_currency),
  rating: `${marlo.rating} stars, ${marlo.review_count?.toLocaleString("en-IN")} reviews`,
  description: marlo.description ?? "",
  specs: Object.entries(marlo.specifications ?? {}).map(([name, value]) => [name, String(value)]),
  findings: marloRows.map((row, index) => ({
    need: lower(SAMPLE_NEEDS[index]!),
    status: row.status,
    text: row.evidence[0]?.text ?? null,
  })),
};
const SENTENCES = LISTING.description.split(/(?<=\.)\s+/);

function lower(text: string): string {
  return text.charAt(0).toLowerCase() + text.slice(1);
}

/** The listing as text, with the lines that settle a kept need marked. */
function Sheet({ kept }: { kept: readonly number[] }) {
  const line = (text: string, content: React.ReactNode) => {
    const index = LISTING.findings.findIndex((finding) => finding.text === text);
    if (index < 0) return content;
    const on = kept.includes(index);
    return <span className={on ? "lit on" : "lit"}>{content}</span>;
  };
  return (
    <article className="sheet" aria-label={`Listing for ${LISTING.title}`}>
      <p className="brandline">{LISTING.brand}</p>
      <h3>{LISTING.title}</h3>
      <p className="price">
        {LISTING.price} <small>{LISTING.rating}</small>
      </p>
      <p className="blurb">
        {SENTENCES.map((sentence) => (
          <span key={sentence}>{line(sentence, sentence)} </span>
        ))}
      </p>
      <h4>Specifications</h4>
      <dl>
        {LISTING.specs.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{line(`${name}: ${value}`, value)}</dd>
          </div>
        ))}
      </dl>
    </article>
  );
}

const ANSWERS = [
  ["met", "A line on the page says so. You see the line, word for word."],
  ["not_met", "The page says otherwise. For something you must have, that caps the verdict."],
  [
    "unknown",
    "The page never says. That isn't held against the product, and it isn't taken as a yes.",
  ],
] as const;

function Answers() {
  return (
    <section className="answers">
      <div className="wrap">
        <h2>Every need gets one of three answers.</h2>
        <dl>
          {ANSWERS.map(([status, text]) => (
            <div key={status}>
              <dt>
                <Status status={status} />
              </dt>
              <dd>{text}</dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  );
}

function CrossOut() {
  const [kept, setKept] = useState<number[]>(SAMPLE_NEEDS.map((_, index) => index));
  const result = verdictFor(0, kept);
  return (
    <section className="crossout">
      <div className="wrap">
        <header>
          <h2>Now cross something out.</h2>
          <p>
            Same lamp, same buyer with {budget} to spend. Take a need off the list and see what it
            was doing to the verdict.
          </p>
        </header>
        <Sheet kept={kept} />
        <div className="ledger">
          <h3 id="needs">What the buyer needs</h3>
          <ul aria-labelledby="needs">
            {LISTING.findings.map((finding, index) => {
              const on = kept.includes(index);
              return (
                <li key={finding.need}>
                  <label>
                    <input
                      type="checkbox"
                      checked={on}
                      onChange={() =>
                        setKept(on ? kept.filter((item) => item !== index) : [...kept, index])
                      }
                    />
                    <span>{finding.need}</span>
                  </label>
                  {on ? <Status status={finding.status} /> : <span className="off">Not asked</span>}
                </li>
              );
            })}
          </ul>
          <div className="outcome" aria-live="polite">
            <Verdict verdict={result.verdict} />
            <ScoreScale score={result.overall_score} verdict={result.verdict} />
            <p>
              {result.limits.length
                ? result.limits.join(" ")
                : kept.length
                  ? "Nothing left on the list is ruled out by the page."
                  : "With no needs to check, only the price and rating are left. That's how most of us shop."}
            </p>
          </div>
          <p className="fine">
            We made up this listing. The verdicts are ANSME's own, worked out ahead of time for
            every version of the list.
          </p>
        </div>
      </div>
    </section>
  );
}

const CLAIMS: { claim: number; need: number; note: string }[] = [
  {
    claim: 0,
    need: 0,
    note: "Sounds bright. The only figure on the page is further down, and it's a little over half of what this buyer needs.",
  },
  {
    claim: 2,
    need: 4,
    note: "Sounds like an answer. It never mentions flicker, so ANSME won't guess.",
  },
  { claim: 1, need: 1, note: "Not a slogan, just a fact. That's all it takes." },
];

function Claims() {
  return (
    <section className="claims">
      <div className="wrap">
        <h2>Sounding good isn't the same as saying something.</h2>
        <ol>
          {CLAIMS.map(({ claim, need, note }) => {
            const finding = LISTING.findings[need]!;
            return (
              <li key={claim}>
                <blockquote>{SENTENCES[claim]}</blockquote>
                <div>
                  <p className="asked">
                    Asked for: <b>{finding.need}</b>
                  </p>
                  <Status status={finding.status} />
                  {finding.text && finding.text !== SENTENCES[claim] && (
                    <p>
                      <q className="quote">{finding.text}</q>
                    </p>
                  )}
                  <p className="note">{note}</p>
                </div>
              </li>
            );
          })}
        </ol>
      </div>
    </section>
  );
}

function Versus({ onOpen }: { onOpen: () => void }) {
  const view = pairView(SAMPLE.pairs[0]!.result, marlo.title, pell.title);
  const facts: [string, string, string][] = [
    [
      "Price",
      formatPrice(marlo.price, marlo.price_currency),
      formatPrice(pell.price, pell.price_currency),
    ],
    [
      "Rating",
      `${marlo.rating} from ${marlo.review_count?.toLocaleString("en-IN")}`,
      `${pell.rating} from ${pell.review_count?.toLocaleString("en-IN")}`,
    ],
  ];
  return (
    <section className="versus dark">
      <div className="wrap">
        <div className="because">
          <h2>Cheaper, better rated, wrong lamp.</h2>
          <p>{view.reason}</p>
          <button type="button" className="btn" onClick={onOpen}>
            Open the full comparison
          </button>
        </div>
        <table>
          <caption className="sr-only">
            {marlo.title} and {pell.title}, need by need
          </caption>
          <thead>
            <tr>
              <td />
              {[marlo, pell].map((product) => (
                <th scope="col" key={product.url}>
                  <img
                    src={product.image_url!}
                    width={640}
                    height={640}
                    loading="lazy"
                    alt=""
                    aria-hidden="true"
                  />
                  {product.title}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {facts.map(([name, a, b]) => (
              <tr key={name}>
                <th scope="row">{name}</th>
                <td>{a}</td>
                <td>{b}</td>
              </tr>
            ))}
            {LISTING.findings.map(({ need }, index) => (
              <tr key={need}>
                <th scope="row">{need}</th>
                {[marloRows, pellRows].map((rows, side) => (
                  <td key={side}>
                    <Status status={rows[index]!.status} />
                    {rows[index]!.evidence[0] && (
                      <small>{rows[index]!.evidence[0]!.text.replace(/^[^:]+: /, "")}</small>
                    )}
                  </td>
                ))}
              </tr>
            ))}
            <tr className="end">
              <th scope="row">Verdict</th>
              {[marlo, pell].map((product) => (
                <td key={product.url}>
                  <Verdict verdict={product.verdict} />
                  <small>{product.overall_score.toFixed(1)} of 10</small>
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  );
}

function YourTurn() {
  const navigate = useNavigate();
  const { startDraft } = useAnsme();
  const [url, setUrl] = useState("");
  const [needs, setNeeds] = useState("");
  function submit(event: FormEvent) {
    event.preventDefault();
    startDraft([url.trim()], needs.trim());
    void navigate({ to: "/workspace" });
  }
  return (
    <section className="yours">
      <div className="wrap">
        <form onSubmit={submit}>
          <h2>Which page are you unsure about?</h2>
          <label htmlFor="page-link">Its link</label>
          <input
            id="page-link"
            className="input"
            type="url"
            inputMode="url"
            required
            placeholder="https://"
            value={url}
            onChange={(event) => setUrl(event.target.value)}
          />
          <label htmlFor="page-needs">What it has to do for you</label>
          <input
            id="page-needs"
            className="input"
            maxLength={1000}
            placeholder="under 2 kg, quiet, ideally in green"
            value={needs}
            onChange={(event) => setNeeds(event.target.value)}
          />
          <button type="submit" className="btn primary">
            Check it
          </button>
          <p className="fine">Next you sign in with Google or carry on as a guest.</p>
        </form>
        <div className="limits">
          <h3>Before you rely on it</h3>
          <ul>
            <li>ANSME reads the page, not the product. If the page lies, it can't tell.</li>
            <li>It counts ratings and reviews. It doesn't read what reviewers wrote.</li>
            <li>Some shops block automated visits. When a page can't be read, it says so.</li>
            <li>
              The score follows fixed rules, not a chatbot. The same page and needs give the same
              verdict.
            </li>
          </ul>
        </div>
      </div>
    </section>
  );
}

export function LandingScreen() {
  const navigate = useNavigate();
  const { setOutcome } = useAnsme();

  function openSample(to: "/result" | "/comparison") {
    setOutcome(to === "/result" ? { ...SAMPLE, products: [marlo], pairs: [] } : SAMPLE);
    void navigate({ to });
  }

  return (
    <Shell nav={false}>
      <div className="landing light">
        <LampHero listing={LISTING} onOpenSample={() => openSample("/result")}>
          Give ANSME a product page and the things you need. It goes through the page line by line
          and shows you what meets them, what doesn't, and what the page never says.
        </LampHero>
        <Answers />
        <CrossOut />
        <Claims />
        <Versus onOpen={() => openSample("/comparison")} />
        <YourTurn />
      </div>
    </Shell>
  );
}
