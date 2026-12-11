import { ListChecks } from "lucide-react";
import {
  buildRequirementView,
  requirementScoreParts,
  type RequirementView,
} from "@/lib/requirement-results";
import type { ProductAnalysis } from "@/lib/api";

/**
 * The requirement score with its evidence coverage on the line beneath it.
 * Used everywhere the score is shown, so a 10/10 from one checkable
 * requirement is never displayed without "from 1 of N requirements".
 */
export function RequirementScore({ view }: { view: RequirementView }) {
  const parts = requirementScoreParts(view);
  return (
    <span className="requirement-score-value">
      <strong>{parts.score}</strong>
      {parts.coverage && (
        <span className={`requirement-coverage${parts.limited ? " limited" : ""}`}>
          {parts.coverage}
        </span>
      )}
    </span>
  );
}

/**
 * Each stated requirement with its status (MET / NOT MET / UNKNOWN) and the
 * listing text that supports it. Renders nothing when no requirements were
 * given. Older history records without per-requirement detail show the score
 * they were saved with.
 */
export function RequirementResults({ analysis }: { analysis: ProductAnalysis }) {
  const view = buildRequirementView(analysis);
  if (view.kind === "not_requested") return null;
  return (
    <section className="result-section requirement-results" aria-label="Your requirements">
      <h2>
        <ListChecks /> Your requirements
      </h2>
      <p className="requirement-score">
        <RequirementScore view={view} />
      </p>
      {view.kind === "results" &&
        view.summary.status === "assessed" &&
        requirementScoreParts(view).limited && (
          <p className="requirement-coverage-note" role="note">
            This score covers only the {requirementScoreParts(view).checked} of {view.summary.total}{" "}
            requirements the listing confirms or rules out. The other{" "}
            {view.summary.total - requirementScoreParts(view).checked} could not be checked and are
            not reflected in it.
          </p>
        )}
      {view.kind === "legacy" ? (
        <p className="empty-state">
          Per-requirement detail was not stored for this analysis. This score was computed when it
          was saved and may count unverified requirements as unmet.
        </p>
      ) : (
        <>
          {view.summary.status === "insufficient_evidence" && (
            <p className="empty-state" role="status">
              None of the stated requirements could be confirmed or ruled out from this listing, so
              no requirement score is given.
            </p>
          )}
          <ul className="requirement-list">
            {view.rows.map((row, index) => (
              <li
                key={`${row.requirement}-${index}`}
                className={`requirement-row status-${row.status}`}
              >
                <div className="requirement-head">
                  <span className={`requirement-status status-${row.status}`}>
                    {row.statusLabel}
                  </span>
                  <strong>{row.requirement}</strong>
                </div>
                {row.note && <p className="requirement-note">{row.note}</p>}
                {row.decidedBy && <p className="requirement-note">Decided by: {row.decidedBy}</p>}
                {row.evidence.length > 0 && (
                  <ul className="requirement-evidence">
                    {row.evidence.map((item, i) => (
                      <li key={`${item.sourceLabel}-${i}`}>
                        <q>{item.text}</q> <small>{item.sourceLabel}</small>
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ul>
          <p className="empty-state">
            Score = met ÷ (met + not met) × 10. Unknown requirements are listed but not counted for
            or against the product.
          </p>
        </>
      )}
    </section>
  );
}
