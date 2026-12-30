import { Link } from "@tanstack/react-router";
import { ArrowRight } from "lucide-react";
import { useState } from "react";
import { AiEvidencePanel } from "@/components/ai-evidence-panel";
import {
  confidenceLabel,
  Empty,
  Letter,
  Notice,
  ProductShot,
  Quote,
  ScoreScale,
  Section,
  Status,
  Verdict,
} from "@/components/primitives";
import { RequirementScore } from "@/components/requirement-results";
import { Shell } from "@/components/shell";
import type { SuccessfulProduct } from "@/lib/api";
import { type Pair, useAnsme } from "@/lib/app-state";
import { comparisonEvidenceFor } from "@/lib/comparison-evidence";
import {
  decisionState,
  type MatrixCell,
  type PairView,
  pairView,
  type PairWinner,
  rankProducts,
  strongerThanLeader,
  verdictKind,
} from "@/lib/decision-view";
import { formatPrice, hostOf } from "@/lib/format";
import { buildRequirementView, requirementCoverageDiffers } from "@/lib/requirement-results";

const nameOf = (product: SuccessfulProduct) => product.title || hostOf(product.url);
const SOURCES: Record<string, string> = {
  title: "Title",
  description: "Description",
  specifications: "Specifications",
};

function Cell({ cell }: { cell: MatrixCell }) {
  return (
    <td>
      <Status status={cell.status} />
      {cell.evidence.slice(0, 2).map((item, index) => (
        <Quote key={index} text={item.text} source={SOURCES[item.source] ?? "Page text"} />
      ))}
      {cell.note && <p className="hint">{cell.note}</p>}
    </td>
  );
}

function Dimensions({ view, a, b }: { view: PairView; a: number; b: number }) {
  return (
    <div>
      {view.dimensions.map((dimension) => (
        <div className="dim" key={dimension.key}>
          <div>
            <h3>{dimension.label}</h3>
            <p className="hint">
              {dimension.weight > 0
                ? `${Math.round(dimension.weight * 100)}% of the comparison`
                : "Not used"}
            </p>
          </div>
          {dimension.a !== null && dimension.b !== null ? (
            <div className="bars" title={dimension.note ?? undefined}>
              {(
                [
                  [a, dimension.a],
                  [b, dimension.b],
                ] as const
              ).map(([index, value]) => (
                <div key={index} className={`product-${index}`}>
                  <Letter index={index} />
                  <div className="bar">
                    <i style={{ width: `${Math.max(0.5, value * 100)}%` }} />
                  </div>
                  <span>{(value * 10).toFixed(1)}</span>
                </div>
              ))}
            </div>
          ) : (
            <p className="hint">
              Left out, because it isn't known for both products.
              {dimension.note && ` ${dimension.note}`}
            </p>
          )}
        </div>
      ))}
    </div>
  );
}

/** The headline when no product beats all the others. */
function undecided(pairs: readonly Pair[], count: number, complete: boolean): string {
  if (!complete) return "No winner can be named.";
  const states = pairs.map((pair) => decisionState(pair.result));
  if (states.every((state) => state === "no_fit"))
    return `${count > 2 ? "None of these fits" : "Neither one fits"} what you asked for.`;
  if (states.every((state) => state === "insufficient_evidence" || state === "no_fit"))
    return "There isn't enough evidence to pick one.";
  return "There's no clear winner.";
}

const FIRMNESS = {
  robust: "This result is firm",
  mostly_stable: "This result is mostly firm",
  sensitive: "This result depends on what you value",
  tie: "How firm is the tie?",
} as const;

function Robustness({
  view,
  winnerName,
}: {
  view: PairView;
  winnerName: (w: PairWinner) => string;
}) {
  const robust = view.robustness;
  if (!robust) return null;
  const price = robust.priceToChange;
  return (
    <Section
      title={FIRMNESS[robust.label]}
      sub={
        robust.label === "robust"
          ? `The result stayed the same in all ${robust.tested} tests, where one factor counted half, double or not at all.`
          : `The comparison was run again ${robust.tested} times, with one factor counting half, double or not at all.`
      }
    >
      {robust.changes.length > 0 && (
        <ul className="bullets">
          {robust.changes.map((change) => (
            <li key={change.condition}>
              If {change.condition}: {winnerName(change.winner)}
            </li>
          ))}
        </ul>
      )}
      <div className="scroll-x">
        <table className="table">
          <thead>
            <tr>
              <th scope="col">If you care most about</th>
              <th scope="col">Better choice</th>
            </tr>
          </thead>
          <tbody>
            {robust.byPriority.map((item) => (
              <tr key={item.priority}>
                <th scope="row">{item.priority}</th>
                <td>{winnerName(item.winner)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {price && (
        <p className="sub">
          {winnerName(price.product)} would win at {formatPrice(price.price, price.currency)}, which
          is {price.drop}% less than now.
        </p>
      )}
    </Section>
  );
}

function PairDetail({ pair, products }: { pair: Pair; products: SuccessfulProduct[] }) {
  const { productAIndex: a, productBIndex: b } = pair;
  const names = [nameOf(products[a]!), nameOf(products[b]!)] as const;
  const view = pairView(pair.result, names[0], names[1]);
  const winnerName = (winner: PairWinner) =>
    winner === "product_a" ? names[0] : winner === "product_b" ? names[1] : "Neither";
  const sides = [
    { index: a, name: names[0], items: view.tradeOffs.filter((t) => t.favours === "product_a") },
    { index: b, name: names[1], items: view.tradeOffs.filter((t) => t.favours === "product_b") },
  ];
  return (
    <>
      {view.warnings.length > 0 && (
        <div className="stack" style={{ marginBottom: "2rem" }}>
          {view.warnings.map((warning) => (
            <Notice tone="warn" key={warning}>
              {warning}
            </Notice>
          ))}
        </div>
      )}
      {view.matrix.length > 0 && (
        <Section title="Requirement by requirement">
          <div className="scroll-x">
            <table className="table matrix">
              <thead>
                <tr>
                  <th scope="col">You asked for</th>
                  {[a, b].map((index) => (
                    <th scope="col" key={index}>
                      <Letter index={index} /> {nameOf(products[index]!)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {view.matrix.map((row, index) => (
                  <tr key={`${row.requirement}-${index}`}>
                    <th scope="row">
                      {row.requirement} {row.preferred && <span className="tag">nice to have</span>}
                    </th>
                    <Cell cell={row.a} />
                    <Cell cell={row.b} />
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}
      {view.tradeOffs.length > 0 && (
        <Section title="What each one has over the other">
          <div className="two">
            {sides.map((side) => (
              <div key={side.index} className={`product-${side.index}`}>
                <h3 style={{ display: "flex", gap: ".6rem", alignItems: "center" }}>
                  <Letter index={side.index} />
                  {side.name}
                </h3>
                {side.items.length ? (
                  <ul className="bullets">
                    {side.items.map((item) => (
                      <li key={item.text}>{item.text}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="hint">No advantage found on the facts that could be compared.</p>
                )}
              </div>
            ))}
          </div>
        </Section>
      )}
      <Section title="How they score" sub="Out of 10. Only facts known for both products count.">
        <Dimensions view={view} a={a} b={b} />
      </Section>
      {(view.state === "winner" || view.state === "tie") && (
        <Robustness view={view} winnerName={winnerName} />
      )}
    </>
  );
}

export function ComparisonScreen() {
  const { outcome } = useAnsme();
  const [selected, setSelected] = useState<number | null>(null);
  if (!outcome || outcome.products.length < 2)
    return (
      <Shell>
        <div className="wrap page">
          <Empty title="No comparison is open">
            <p className="sub">Add two or three product pages to compare them.</p>
            <Link to="/workspace" className="btn primary">
              Compare products
            </Link>
          </Empty>
        </div>
      </Shell>
    );

  const { products, pairs } = outcome;
  const ranking = rankProducts(
    products.map((product) => product.overall_score),
    pairs,
  );
  const leader = ranking.leader === null ? null : products[ranking.leader]!;
  const [first, second] = ranking.order as [number, number];
  const mainPair = pairs.findIndex(
    (pair) =>
      [pair.productAIndex, pair.productBIndex].includes(first) &&
      [pair.productAIndex, pair.productBIndex].includes(second),
  );
  const shown = pairs[selected ?? mainPair];
  const main = pairs[mainPair];
  const mainView = main
    ? pairView(
        main.result,
        nameOf(products[main.productAIndex]!),
        nameOf(products[main.productBIndex]!),
      )
    : null;
  const rival =
    ranking.leader === null
      ? null
      : strongerThanLeader(
          products.map((product) => product.verdict),
          ranking.leader,
        );
  const missing = leader
    ? [leader.rating === null && "rating", leader.price === null && "price"].filter(Boolean)
    : [];
  const requirementViews = products.map((product) => buildRequirementView(product.analysis));
  const hasRequirements = requirementViews.some((view) => view.kind !== "not_requested");
  const evidence = products.map((product, index) => comparisonEvidenceFor(index, product, pairs));
  const budgetUnverified = products.some((product) => product.budget_status === "unverified");

  return (
    <Shell>
      <div className="wrap page">
        <div className="winner">
          <h1>
            {leader
              ? verdictKind(leader.verdict) === "skip"
                ? products.length > 2
                  ? "None of these is a good buy."
                  : "Neither is a good buy."
                : `${nameOf(leader)} ${rival !== null ? "comes out ahead, with a catch" : products.length > 2 ? "is the best buy" : "is the better buy"}.`
              : undecided(pairs, products.length, ranking.complete)}
          </h1>
          {leader && verdictKind(leader.verdict) === "skip" && (
            <p>{nameOf(leader)} comes out ahead, but ANSME would skip it on its own merits too.</p>
          )}
          {!leader && ranking.complete && products.length > 2 && (
            <p>No product beats all the others. Compare them pair by pair below.</p>
          )}
          {leader && rival !== null && (
            <p>
              On its own, {nameOf(products[rival]!)} has the stronger verdict.
              {missing.length > 0 &&
                ` No ${missing.join(" or ")} was found for ${nameOf(leader)}, and a comparison only uses facts known for both.`}
            </p>
          )}
          {mainView?.reason && <p>{mainView.reason}</p>}
          {mainView && !leader && mainView.state !== "winner" && mainView.state !== "tie" && (
            <div className="standalone">
              <h2>What can still be compared</h2>
              <ul className="bullets">
                {mainView.standalone.map((text) => (
                  <li key={text}>{text}</li>
                ))}
              </ul>
            </div>
          )}
          {mainView?.confidence && leader && (
            <p>
              {confidenceLabel(mainView.confidence)}
              {mainView.closeCall && ". It was a close call"}.
            </p>
          )}
        </div>

        <div className="stack" style={{ marginBottom: "1.5rem" }}>
          {outcome.origin === "sample" && (
            <Notice>
              This is a sample. We wrote both listings. The decision and quotes are ANSME's real
              output for them.
            </Notice>
          )}
          {outcome.comparisonError && <Notice tone="bad">{outcome.comparisonError}</Notice>}
          {products.some((product) => product.history_save_error) && (
            <Notice tone="warn">At least one of these checks was not saved to your history.</Notice>
          )}
          {budgetUnverified && (
            <Notice tone="warn">
              Your budget was not applied to every product, because its currency (
              {outcome.request.budgetCurrency}) could not be matched to every price.
            </Notice>
          )}
          {outcome.failed.map((failure) => (
            <Notice tone="warn" key={failure.url}>
              <strong>{hostOf(failure.url)} could not be read.</strong> {failure.error}
            </Notice>
          ))}
        </div>

        <div className="duel" style={{ "--n": products.length } as React.CSSProperties}>
          {products.map((product, index) => (
            <article key={`${product.url}-${index}`} className={`product-${index}`}>
              {products.some((item) => item.image_url) && <ProductShot product={product} />}
              <h2>
                <Letter index={index} />
                {nameOf(product)}
              </h2>
              <div>
                <Verdict verdict={product.verdict} />
                <ScoreScale score={product.overall_score} verdict={product.verdict} compact />
              </div>
              <dl className="facts">
                <div>
                  <dt>Price</dt>
                  <dd>{formatPrice(product.price, product.price_currency)}</dd>
                </div>
                <div>
                  <dt>Rating</dt>
                  <dd>
                    {product.rating === null ? "Not found" : `${product.rating} of 5`}
                    {product.rating !== null && product.review_count !== null && (
                      <small>{product.review_count.toLocaleString("en")} reviews</small>
                    )}
                  </dd>
                </div>
                {hasRequirements && (
                  <div>
                    <dt>Requirements</dt>
                    <dd>
                      <RequirementScore view={requirementViews[index]!} />
                    </dd>
                  </div>
                )}
              </dl>
              <Link to="/result" search={{ product: index }} className="link">
                Full verdict <ArrowRight aria-hidden="true" />
              </Link>
            </article>
          ))}
        </div>
        {hasRequirements && requirementCoverageDiffers(requirementViews) && (
          <p className="hint" role="note" style={{ marginBottom: "1.5rem" }}>
            The requirement scores rest on different numbers of checked requirements, so they are
            not like for like. The comparison allows for that.
          </p>
        )}

        {products.length > 2 && shown && (
          <fieldset className="field" style={{ marginBlock: "1.5rem 2rem" }}>
            <legend>Look closer at</legend>
            <div className="choices">
              {pairs.map((pair, index) => (
                <label key={index}>
                  <input
                    type="radio"
                    name="pair"
                    checked={pair === shown}
                    onChange={() => setSelected(index)}
                  />
                  <strong>
                    <Letter index={pair.productAIndex} /> and <Letter index={pair.productBIndex} />
                  </strong>
                </label>
              ))}
            </div>
          </fieldset>
        )}

        {shown && <PairDetail key={pairs.indexOf(shown)} pair={shown} products={products} />}

        {products.map((product, index) => (
          <AiEvidencePanel
            key={`${product.url}-ai-${index}`}
            product={evidence[index]!}
            title={`AI evidence: ${nameOf(product)}`}
          />
        ))}
        <div className="btn-row">
          <Link to="/workspace" className="btn primary">
            Check something else
          </Link>
        </div>
      </div>
    </Shell>
  );
}
