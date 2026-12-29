import { Link, useNavigate } from "@tanstack/react-router";
import { ArrowRight } from "lucide-react";
import { ProductStage } from "@/components/product-stage";
import { Letter, ProductShot, Quote, ScoreScale, Status, Verdict } from "@/components/primitives";
import { Shell } from "@/components/shell";
import { SAMPLE } from "@/data/sample";
import type { SuccessfulProduct } from "@/lib/api";
import { useAnsme } from "@/lib/app-state";
import { formatPrice } from "@/lib/format";
import { buildRequirementView, type RequirementRow } from "@/lib/requirement-results";

const STEPS = [
  {
    title: "Read the page",
    body: "Price, rating, review count, stock and specifications come from the page's own data. If two parts of the page disagree, you see both values.",
  },
  {
    title: "Split up what you asked for",
    body: "“Under 300 g, USB-C, ideally foldable” becomes three checks. Two are required, and one is nice to have.",
  },
  {
    title: "Find the words that settle it",
    body: "Each check is met, not met or unverified. A match needs a sentence or specification from the listing, and you see that text.",
  },
  {
    title: "Decide by fixed rules",
    body: "The same page and request always get the same verdict. No AI model sets the score, and missing information is never scored as bad.",
  },
];

function rowsOf(index: number): RequirementRow[] {
  const view = buildRequirementView(SAMPLE.products[index]!.analysis);
  return view.kind === "results" ? view.rows : [];
}

function Callout({ row }: { row: RequirementRow }) {
  const text = row.evidence[0]?.text ?? row.closestText;
  return (
    <>
      <Status status={row.status} />
      <p>{row.requirement}</p>
      {text && row.status !== "unknown" && <q className="quote">{text}</q>}
    </>
  );
}

const [winner, loser] = SAMPLE.products as [SuccessfulProduct, SuccessfulProduct];
const saving = formatPrice(winner.price! - loser.price!, loser.price_currency);
const headline = `${loser.rating} stars and ${saving} cheaper. It still loses.`;

export function LandingScreen() {
  const navigate = useNavigate();
  const { setOutcome } = useAnsme();
  const rows = rowsOf(0);
  const callouts = [rows[0], rows[1], rows[3]].filter((row) => row !== undefined);

  function openSample(to: "/result" | "/comparison") {
    setOutcome(SAMPLE);
    void navigate({ to });
  }

  return (
    <Shell nav={false}>
      <section className="hero">
        <div className="wrap">
          <div className="hero-copy">
            <h1>Don't buy dumb stuff.</h1>
            <p>
              Paste a product page and say what you need. ANSME checks each need against what the
              listing really says, then gives you a verdict you can trace back to the page.
            </p>
            <div className="btn-row">
              <Link to="/workspace" className="btn primary">
                Check a product
              </Link>
              <button type="button" className="btn" onClick={() => openSample("/comparison")}>
                Open a sample decision
              </button>
            </div>
          </div>
          <ProductStage
            callouts={callouts.map((row) => (
              <Callout key={row.requirement} row={row} />
            ))}
          />
        </div>
      </section>

      <section className="band alt">
        <div className="wrap">
          <h2 className="big">{headline}</h2>
          <p className="lead">
            The buyer has {formatPrice(SAMPLE.budgetValue, SAMPLE.request.budgetCurrency)} and wants{" "}
            {SAMPLE.request.requirements.charAt(0).toLowerCase() +
              SAMPLE.request.requirements.slice(1)}
            . We wrote these two listings for the example. The verdicts, scores and quotes are
            ANSME's real output.
          </p>
          <div className="sample">
            {SAMPLE.products.map((product, index) => (
              <article className={`product-${index}`} key={product.url}>
                <ProductShot product={product} />
                <div className="stack" style={{ marginTop: "1.25rem" }}>
                  <h3 style={{ display: "flex", gap: ".6rem", fontSize: "1.25rem" }}>
                    <Letter index={index} />
                    {product.title}
                  </h3>
                  <p className="sub">
                    {formatPrice(product.price, product.price_currency)} · {product.rating} stars
                    from {product.review_count?.toLocaleString("en")} reviews
                  </p>
                  <Verdict verdict={product.verdict} />
                  <ScoreScale score={product.overall_score} verdict={product.verdict} compact />
                  <ul>
                    {rowsOf(index)
                      .filter((_, i) => i === 0 || i === 3)
                      .map((row) => (
                        <li className="req" key={row.requirement}>
                          <Status status={row.status} />
                          <div className="what">{row.requirement}</div>
                          <div className="why">
                            {row.evidence[0] ? (
                              <Quote
                                text={row.evidence[0].text}
                                source={row.evidence[0].sourceLabel}
                              />
                            ) : (
                              "The listing doesn't settle this, so it isn't counted either way."
                            )}
                          </div>
                        </li>
                      ))}
                  </ul>
                </div>
              </article>
            ))}
          </div>
          <p style={{ marginTop: "2rem" }}>
            <button type="button" className="link" onClick={() => openSample("/comparison")}>
              See the full comparison <ArrowRight aria-hidden="true" />
            </button>
          </p>
        </div>
      </section>

      <section className="band">
        <div className="wrap">
          <h2 className="big">From page to verdict</h2>
          <ol className="process">
            {STEPS.map((step) => (
              <li key={step.title}>
                <h3>{step.title}</h3>
                <p>{step.body}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="band alt">
        <div className="wrap two">
          <h2 className="big">What it can't tell you</h2>
          <ul className="bullets sub">
            <li>It reads the listing, not the product. A false claim on the page stays a claim.</li>
            <li>
              It doesn't read review text, so it reports star ratings and review counts, not
              opinions.
            </li>
            <li>
              Some shops block automated reading or load prices with scripts. ANSME tells you when a
              page can't be read.
            </li>
            <li>Prices in different currencies are never compared.</li>
          </ul>
        </div>
      </section>

      <section className="band">
        <div className="wrap">
          <h2 className="big">Got a product tab open?</h2>
          <p className="lead">Check it before you pay. You can use a guest session.</p>
          <p style={{ marginTop: "1.75rem" }}>
            <Link to="/workspace" className="btn primary">
              Check a product
            </Link>
          </p>
        </div>
      </section>
    </Shell>
  );
}
