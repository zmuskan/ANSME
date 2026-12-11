import { ShieldCheck, Sparkles, TriangleAlert } from "lucide-react";
import { buildAiPanel, type AiClaim, type AiQuote } from "@/lib/ai-evidence";

function Quotes({ quotes }: { quotes: AiQuote[] }) {
  if (!quotes.length) return null;
  return (
    <ul className="ai-quotes">
      {quotes.map((quote, index) => (
        <li key={`${quote.location}-${index}`}>
          <q>{quote.text}</q> <small>{quote.locationLabel}</small>
        </li>
      ))}
    </ul>
  );
}

function ClaimCard({ claim }: { claim: AiClaim }) {
  return (
    <article>
      <strong>
        {claim.label}: {claim.value}
      </strong>
      <Quotes quotes={claim.quotes} />
    </article>
  );
}

/**
 * Optional AI evidence for one analysis. Renders nothing when AI was disabled
 * or the response predates the AI layer. The verdict and score shown elsewhere
 * on the page always come from ANSME's deterministic engine.
 */
export function AiEvidencePanel({
  product,
}: {
  product: { ai_evidence?: unknown; ai_explanation?: unknown };
}) {
  const panel = buildAiPanel(product);
  if (panel.kind === "absent") return null;
  if (panel.kind === "failed") {
    return (
      <section className="result-section ai-panel" aria-label="AI evidence check">
        <h2>
          <Sparkles /> AI evidence check
        </h2>
        <p className="empty-state" role="status">
          The AI evidence check did not produce usable results for this page. The verdict and score
          above come from ANSME's deterministic analysis only.
        </p>
      </section>
    );
  }

  const { validation, claims, features, requirements, contradictions, conflicts, explanation } =
    panel;
  return (
    <section className="result-section ai-panel" aria-label="AI evidence check">
      <h2>
        <Sparkles /> AI evidence check
      </h2>
      <p className="ai-disclaimer">
        Claims below were extracted by an AI model and kept only if each quote appears verbatim on
        the product page. The AI does not decide the verdict, score or comparison winner.
      </p>
      <p className={`ai-validation ${validation.passed ? "passed" : "partial"}`} role="status">
        {validation.passed ? <ShieldCheck /> : <TriangleAlert />}
        {validation.outcomeLabel}
        {validation.removedClaims > 0 &&
          ` · ${validation.removedClaims} unsupported claim${validation.removedClaims === 1 ? "" : "s"} removed`}
        {validation.quoteValidity !== null &&
          ` · ${Math.round(validation.quoteValidity * 100)}% of quotes matched the page`}
      </p>

      {explanation && (
        <div className="ai-explanation">
          <h3>
            AI-written explanation <small>(grounded in the evidence below; not the verdict)</small>
          </h3>
          <p>{explanation.text}</p>
          {explanation.sentences.some((s) => s.evidence.length > 0) && (
            <details>
              <summary>Show the evidence each sentence cites</summary>
              <ol>
                {explanation.sentences.map((sentence, index) => (
                  <li key={index}>
                    <p>{sentence.text}</p>
                    <ul>
                      {sentence.evidence.map((item, i) => (
                        <li key={i}>
                          {item.fact}
                          {item.quote && (
                            <>
                              {" "}
                              — <q>{item.quote}</q>
                            </>
                          )}
                        </li>
                      ))}
                    </ul>
                  </li>
                ))}
              </ol>
            </details>
          )}
        </div>
      )}

      {conflicts.length > 0 && (
        <div className="analysis-error" role="status">
          {conflicts.map((c) => (
            <p key={c.field}>
              The AI read {c.field} as {c.aiValue}; ANSME kept the extracted value {c.keptValue}.
            </p>
          ))}
        </div>
      )}

      {contradictions.length > 0 && (
        <section className="evidence-group">
          <h3>Contradictions on the page</h3>
          <div className="evidence-grid">
            {contradictions.map((c, index) => (
              <article key={index}>
                <strong>{c.topic}</strong>
                <p>{c.description}</p>
                <Quotes quotes={c.quotes} />
              </article>
            ))}
          </div>
        </section>
      )}

      {requirements.length > 0 && (
        <section className="evidence-group">
          <h3>Your requirements</h3>
          <div className="evidence-grid">
            {requirements.map((r) => (
              <article key={r.requirement}>
                <strong>
                  {r.requirement}: {r.statusLabel}
                </strong>
                {r.rationale && <p>{r.rationale}</p>}
                <Quotes quotes={r.quotes} />
              </article>
            ))}
          </div>
        </section>
      )}

      {claims.length > 0 && (
        <section className="evidence-group">
          <h3>Extracted facts</h3>
          <div className="evidence-grid">
            {claims.map((claim, index) => (
              <ClaimCard key={`${claim.label}-${index}`} claim={claim} />
            ))}
          </div>
        </section>
      )}

      {(features.present.length > 0 || features.absent.length > 0) && (
        <section className="evidence-group">
          <h3>Features</h3>
          <div className="evidence-grid">
            {[...features.present, ...features.absent].map((claim, index) => (
              <ClaimCard key={index} claim={claim} />
            ))}
          </div>
        </section>
      )}

      {!claims.length &&
        !requirements.length &&
        !features.present.length &&
        !features.absent.length &&
        !explanation && (
          <p className="empty-state">No claims could be verified against the page text.</p>
        )}
    </section>
  );
}
