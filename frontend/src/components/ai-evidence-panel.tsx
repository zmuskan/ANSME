import { buildAiPanel, type AiClaim, type AiQuote } from "@/lib/ai-evidence";
import { Notice, Quote, Section } from "@/components/primitives";

function Quotes({ quotes }: { quotes: AiQuote[] }) {
  return quotes.map((quote, index) => (
    <Quote key={`${quote.location}-${index}`} text={quote.text} source={quote.locationLabel} />
  ));
}

function Claims({ title, claims }: { title: string; claims: AiClaim[] }) {
  if (!claims.length) return null;
  return (
    <div>
      <h3>{title}</h3>
      <ul className="bullets">
        {claims.map((claim, index) => (
          <li key={`${claim.label}-${index}`}>
            <strong>{claim.label}:</strong> {claim.value}
            <Quotes quotes={claim.quotes} />
          </li>
        ))}
      </ul>
    </div>
  );
}

/**
 * Optional AI evidence for one analysis. Renders nothing when AI was disabled
 * or the response predates the AI layer. The verdict and score shown elsewhere
 * on the page always come from ANSME's deterministic engine.
 */
export function AiEvidencePanel({
  product,
  title = "AI evidence check",
}: {
  product: { ai_evidence?: unknown; ai_explanation?: unknown };
  title?: string;
}) {
  const panel = buildAiPanel(product);
  if (panel.kind === "absent") return null;
  if (panel.kind === "failed")
    return (
      <Section title={title}>
        <p className="sub" role="status">
          The AI evidence check did not produce usable results for this page. The verdict and score
          come from ANSME's deterministic analysis only.
        </p>
      </Section>
    );

  const { validation, claims, features, requirements, contradictions, conflicts, explanation } =
    panel;
  return (
    <Section
      title={title}
      sub="An AI model extracted these claims. Each was kept only if its quote appears word for word on the product page. The AI does not decide the verdict, score or winner."
    >
      <Notice tone={validation.passed ? "info" : "warn"}>
        {validation.outcomeLabel}
        {validation.removedClaims > 0 &&
          `. ${validation.removedClaims} unsupported claim${validation.removedClaims === 1 ? "" : "s"} removed`}
        {validation.quoteValidity !== null &&
          `. ${Math.round(validation.quoteValidity * 100)}% of quotes matched the page`}
        .
      </Notice>

      {explanation && (
        <div className="stack">
          <h3>AI-written explanation</h3>
          <p className="sub">{explanation.text}</p>
          {explanation.sentences.some((s) => s.evidence.length > 0) && (
            <details>
              <summary>Evidence behind each sentence</summary>
              <ol className="stack">
                {explanation.sentences.map((sentence, index) => (
                  <li key={index}>
                    <p>{sentence.text}</p>
                    <ul className="bullets">
                      {sentence.evidence.map((item, i) => (
                        <li key={i}>
                          {item.fact} {item.quote && <q className="quote">{item.quote}</q>}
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
        <Notice tone="warn">
          {conflicts.map((c) => (
            <p key={c.field}>
              The AI read {c.field} as {c.aiValue}. ANSME kept the extracted value {c.keptValue}.
            </p>
          ))}
        </Notice>
      )}

      {contradictions.length > 0 && (
        <div>
          <h3>Contradictions on the page</h3>
          <ul className="bullets">
            {contradictions.map((c, index) => (
              <li key={index}>
                <strong>{c.topic}:</strong> {c.description}
                <Quotes quotes={c.quotes} />
              </li>
            ))}
          </ul>
        </div>
      )}

      {requirements.length > 0 && (
        <div>
          <h3>Requirements, as the AI read them</h3>
          <ul className="bullets">
            {requirements.map((r) => (
              <li key={r.requirement}>
                <strong>{r.requirement}:</strong> {r.statusLabel}
                {r.rationale && <p className="hint">{r.rationale}</p>}
                <Quotes quotes={r.quotes} />
              </li>
            ))}
          </ul>
        </div>
      )}

      <Claims title="Extracted facts" claims={claims} />
      <Claims title="Features" claims={[...features.present, ...features.absent]} />

      {!claims.length &&
        !requirements.length &&
        !features.present.length &&
        !features.absent.length &&
        !explanation && <p className="sub">No claims could be verified against the page text.</p>}
    </Section>
  );
}
