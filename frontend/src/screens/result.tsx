import { Link } from "@tanstack/react-router";
import { ArrowLeft, Copy, Download, ExternalLink, Printer } from "lucide-react";
import { lazy, Suspense, useState } from "react";
import { AiEvidencePanel } from "@/components/ai-evidence-panel";
import {
  confidenceLabel,
  Empty,
  Notice,
  ProductShot,
  ScoreScale,
  Section,
  Verdict,
} from "@/components/primitives";
import { RequirementResults } from "@/components/requirement-results";
import { Shell } from "@/components/shell";
import type { SuccessfulProduct } from "@/lib/api";
import { useAnsme } from "@/lib/app-state";
import { decisionView, type DecisionView } from "@/lib/decision-view";
import { downloadFile, formatPrice, hostOf, isCurrencyCode, safeHref } from "@/lib/format";

const TrendChart = lazy(() => import("@/components/charts"));

const STOCK = {
  in_stock: "In stock",
  preorder: "Pre-order",
  out_of_stock: "Out of stock",
} as const;
const PROVENANCE: Record<string, string> = {
  normalized: "Converted from the page's format",
  inferred: "Inferred, not stated outright",
  conflicting: "The page states two values",
};

function Provenance({ view, field }: { view: DecisionView; field: string }) {
  const note = PROVENANCE[view.provenance[field]?.status ?? ""];
  return note ? <small>{note}</small> : null;
}

function Summary({ product, view }: { product: SuccessfulProduct; view: DecisionView }) {
  const { outcome } = useAnsme();
  const href = outcome?.origin === "sample" ? undefined : safeHref(product.url);
  return (
    <aside>
      <ProductShot product={product} />
      <div>
        <h1>{product.title || product.url}</h1>
        {href ? (
          <a className="link" href={href} target="_blank" rel="noopener noreferrer">
            {hostOf(product.url)} <ExternalLink aria-hidden="true" />
          </a>
        ) : (
          <span className="hint">Sample listing</span>
        )}
      </div>
      <dl className="facts">
        <div>
          <dt>Price</dt>
          <dd>
            {formatPrice(product.price, product.price_currency)}
            <Provenance view={view} field="price" />
          </dd>
        </div>
        <div>
          <dt>Rating</dt>
          <dd>
            {product.rating === null ? "Not found" : `${product.rating} of 5`}
            {product.rating !== null && (
              <small>
                {product.review_count === null
                  ? "Review count not stated"
                  : `${product.review_count.toLocaleString("en")} reviews`}
              </small>
            )}
            <Provenance view={view} field="rating" />
          </dd>
        </div>
        {view.availability && (
          <div>
            <dt>Availability</dt>
            <dd>{STOCK[view.availability]}</dd>
          </div>
        )}
        {view.variant && (
          <div>
            <dt>Variant</dt>
            <dd>{view.variant}</dd>
          </div>
        )}
        {product.brand && (
          <div>
            <dt>Brand</dt>
            <dd>{product.brand}</dd>
          </div>
        )}
      </dl>
    </aside>
  );
}

const METRICS = [
  { key: "value_score", label: "Price against budget", part: "Value contribution" },
  { key: "rating_score", label: "Rating", part: "Rating contribution" },
  {
    key: "confidence_score",
    label: "Price and rating both found",
    part: "Confidence contribution",
  },
];

function ScoreParts({ product, view }: { product: SuccessfulProduct; view: DecisionView }) {
  return (
    <div>
      {METRICS.map((metric) => {
        const score = product.metrics[metric.key];
        const part = product.score_breakdown[metric.part];
        return (
          <div className="dim" key={metric.key}>
            <h3>{metric.label}</h3>
            {typeof score === "number" ? (
              <div>
                <div className="bar">
                  <i style={{ width: `${Math.max(0, Math.min(100, score * 10))}%` }} />
                </div>
                <p className="hint">
                  {score.toFixed(1)} of 10
                  {typeof part === "number" && `, which adds ${part.toFixed(2)} to the score`}
                </p>
              </div>
            ) : (
              <p className="hint">Not found, so it was left out instead of guessed.</p>
            )}
          </div>
        );
      })}
      {view.scoreBeforeGates !== null && (
        <p className="sub">
          These parts were scaled down with the score, because the limits above apply.
        </p>
      )}
    </div>
  );
}

function PriceHistory({ product }: { product: SuccessfulProduct }) {
  const history = product.price_history?.history ?? [];
  if (history.length < 2) return null;
  const currency = history[0]?.price_currency;
  const comparable =
    isCurrencyCode(currency) &&
    history.every((item) => item.price_currency?.toUpperCase() === currency.toUpperCase());
  return (
    <Section title="Price each time you checked" sub="Only your own checks of this page.">
      {comparable ? (
        <Suspense fallback={<div className="chart" />}>
          <TrendChart
            name="Price"
            format={(value) => formatPrice(value, currency)}
            data={history.map((item) => ({
              label: item.captured_at
                ? new Date(item.captured_at).toLocaleDateString(undefined, {
                    month: "short",
                    day: "numeric",
                  })
                : "Now",
              value: item.price,
            }))}
          />
        </Suspense>
      ) : (
        <p className="hint">
          The recorded prices use different or unknown currencies, so a chart would mislead.
        </p>
      )}
    </Section>
  );
}

function Actions({ product }: { product: SuccessfulProduct }) {
  const [message, setMessage] = useState("");
  const json = () => JSON.stringify(product, null, 2);
  return (
    <div>
      <div className="btn-row">
        <button
          type="button"
          className="btn"
          onClick={() => {
            navigator.clipboard
              .writeText(json())
              .then(() => setMessage("Copied the full analysis as JSON."))
              .catch((error: unknown) => {
                console.error(error);
                setMessage("Copying failed. Check the clipboard permission.");
              });
          }}
        >
          <Copy /> Copy data
        </button>
        <button
          type="button"
          className="btn"
          onClick={() => downloadFile(json(), "application/json", "ansme-analysis.json")}
        >
          <Download /> Download data
        </button>
        <button type="button" className="btn" onClick={() => window.print()}>
          <Printer /> Print
        </button>
      </div>
      <p className="hint" role="status">
        {message}
      </p>
    </div>
  );
}

export function ResultScreen({ index }: { index: number }) {
  const { outcome } = useAnsme();
  const product = outcome?.products[index] ?? outcome?.products[0];
  if (!outcome || !product)
    return (
      <Shell>
        <div className="wrap page">
          <Empty title="No verdict is open">
            <p className="sub">Check a product, or reopen a past decision.</p>
            <div className="btn-row">
              <Link to="/workspace" className="btn primary">
                Check a product
              </Link>
              <Link to="/history" className="btn">
                Open history
              </Link>
            </div>
          </Empty>
        </div>
      </Shell>
    );

  const view = decisionView(product);
  const completeness = product.evidence_completeness;
  const specifications = Object.entries(product.specifications ?? {});
  return (
    <Shell>
      <div className="wrap page">
        {outcome.products.length > 1 && (
          <p style={{ marginBottom: "1.5rem" }}>
            <Link to="/comparison" className="link">
              <ArrowLeft aria-hidden="true" /> Back to the comparison
            </Link>
          </p>
        )}
        <div className="result">
          <Summary product={product} view={view} />
          <div>
            <section className="section call" aria-label="Verdict">
              <Verdict verdict={product.verdict} />
              <ScoreScale
                score={product.overall_score}
                verdict={product.verdict}
                before={view.scoreBeforeGates}
              />
              {view.gates.length > 0 && (
                <div>
                  <h3>What holds it back</h3>
                  <ul className="bullets sub">
                    {view.gates.map((gate) => (
                      <li key={gate.code}>{gate.reason}</li>
                    ))}
                  </ul>
                </div>
              )}
              <p className="sub">
                {view.gates.length > 0
                  ? product.analysis.explanation.split(" The verdict is limited:")[0]
                  : product.analysis.explanation}
              </p>
              <div className="stack">
                {outcome.origin === "sample" && (
                  <Notice>
                    This is a sample. We wrote the listing. The verdict, score and quotes are
                    ANSME's real output for it.
                  </Notice>
                )}
                {outcome.origin === "saved" && (
                  <Notice>
                    This is a saved decision. Prices and stock may have changed, and some detail is
                    only kept for new checks.
                  </Notice>
                )}
                {product.history_save_error && (
                  <Notice tone="warn">{product.history_save_error}</Notice>
                )}
                {product.budget_status === "unverified" && (
                  <Notice tone="warn">
                    Your budget was not applied. Its currency could not be matched to this price.
                  </Notice>
                )}
                {outcome.failed.map((failure) => (
                  <Notice tone="warn" key={failure.url}>
                    <strong>{hostOf(failure.url)} could not be read.</strong> {failure.error}
                  </Notice>
                ))}
              </div>
            </section>

            <RequirementResults analysis={product.analysis} />

            {(view.checks.length > 0 || view.conflicts.length > 0) && (
              <Section
                title="Check before you buy"
                sub="Open questions the listing leaves, most important first."
              >
                <ul className="bullets">
                  {view.checks.map((check) => (
                    <li key={check.text}>{check.text}</li>
                  ))}
                </ul>
              </Section>
            )}

            {view.confidence && (
              <Section
                title={confidenceLabel(view.confidence.level)}
                sub="How complete and consistent the evidence is. It says nothing about how good the product is."
              >
                {view.confidence.reasons.length > 0 ? (
                  <ul className="bullets">
                    {view.confidence.reasons.map((reason) => (
                      <li key={reason}>{reason}</li>
                    ))}
                  </ul>
                ) : (
                  <p>Price, currency, rating and review count were all found, without conflicts.</p>
                )}
              </Section>
            )}

            {view.scenarios.length > 0 && (
              <Section
                title="What would change the verdict"
                sub="The same rules, run again with one thing changed."
              >
                <div className="scroll-x">
                  <table className="table">
                    <thead>
                      <tr>
                        <th scope="col">If</th>
                        <th scope="col">Verdict</th>
                        <th scope="col" className="num">
                          Score
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {view.scenarios.map((scenario) => (
                        <tr key={scenario.change}>
                          <td>{scenario.change}</td>
                          <td>
                            <Verdict verdict={scenario.verdict} />
                          </td>
                          <td className="num">{scenario.score.toFixed(1)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Section>
            )}

            <Section title="How the score adds up">
              <ScoreParts product={product} view={view} />
            </Section>

            <AiEvidencePanel product={product} />

            <PriceHistory product={product} />

            <Section title="What the listing says">
              {specifications.length > 0 && (
                <table className="table">
                  <tbody>
                    {specifications.map(([name, value]) => (
                      <tr key={name}>
                        <th scope="row">{name}</th>
                        <td>{String(value)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              {product.description && <p className="sub">{product.description}</p>}
              <p className="hint">
                {completeness &&
                  `${Math.round(completeness.score * 100)}% of the key listing fields were found${
                    completeness.missing.length
                      ? `. Missing: ${completeness.missing.join(", ").replaceAll("_", " ")}`
                      : ""
                  }. `}
                Category: {product.category || "unknown"}. Review text is not collected, so there is
                no opinion summary.
              </p>
            </Section>

            {product.similar_products && product.similar_products.length > 0 && (
              <Section title="Similar products you checked before">
                <ul className="rows">
                  {product.similar_products.map((item) => (
                    <li key={item.id}>
                      <div className="name">
                        <a href={safeHref(item.url)} target="_blank" rel="noopener noreferrer">
                          {item.title || item.url}
                        </a>
                        <small>{hostOf(item.url)}</small>
                      </div>
                      <div className="score">
                        <Verdict verdict={item.verdict} />
                        <small>{item.overall_score.toFixed(1)} of 10</small>
                      </div>
                    </li>
                  ))}
                </ul>
              </Section>
            )}

            <section className="section" aria-label="Actions">
              <Actions product={product} />
            </section>
          </div>
        </div>
      </div>
    </Shell>
  );
}
