import {
  buildRequirementView,
  requirementScoreParts,
  type RequirementView,
} from "@/lib/requirement-results";
import type { ProductAnalysis } from "@/lib/api";
import { Quote, Section, Status } from "@/components/primitives";

/**
 * The requirement score with its evidence coverage beneath it. Used everywhere
 * the score is shown, so a 10/10 from one checkable requirement is never
 * displayed without "from 1 of N requirements".
 */
export function RequirementScore({ view }: { view: RequirementView }) {
  const parts = requirementScoreParts(view);
  return (
    <span>
      <strong>{parts.score}</strong>
      {parts.coverage && <span className="hint"> {parts.coverage}</span>}
    </span>
  );
}

/** Each stated requirement with its status and the listing text behind it. */
export function RequirementResults({ analysis }: { analysis: ProductAnalysis }) {
  const view = buildRequirementView(analysis);
  if (view.kind === "not_requested") return null;
  if (view.kind === "legacy")
    return (
      <Section title="Your requirements" sub={<RequirementScore view={view} />}>
        <p className="hint">
          Per-requirement detail was not stored for this analysis. This score was computed when it
          was saved and may count unverified requirements as unmet.
        </p>
      </Section>
    );
  return (
    <Section title="Your requirements" sub={<RequirementScore view={view} />}>
      <ul>
        {view.rows.map((row, index) => (
          <li className="req" key={`${row.requirement}-${index}`}>
            <Status status={row.status} />
            <div className="what">
              {row.requirement}
              {row.preferred && <span className="tag">nice to have</span>}
              {row.avoid && <span className="tag">to avoid</span>}
            </div>
            <div className="why stack">
              {row.evidence.map((item, i) => (
                <Quote key={i} text={item.text} source={item.sourceLabel} />
              ))}
              {row.note && <p>{row.note}</p>}
              {row.closestText && (
                <div>
                  <p>The closest text on the page, for you to judge:</p>
                  <q className="quote">{row.closestText}</q>
                </div>
              )}
              {row.decidedBy && <p className="hint">Decided by: {row.decidedBy}</p>}
            </div>
          </li>
        ))}
      </ul>
      <p className="hint">
        Score = met ÷ (met + not met) × 10. A nice-to-have counts half. Unverified requirements are
        listed but not counted for or against the product.
      </p>
    </Section>
  );
}
