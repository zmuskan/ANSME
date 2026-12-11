/**
 * View model for ANSME's optional AI evidence layer.
 *
 * The backend may attach `ai_evidence` (quote-validated claims) and
 * `ai_explanation` (a grounded explanation) to an analysis. History records
 * store the explanation inside `ai_evidence.explanation`. Older responses and
 * analyses run with AI disabled have neither.
 *
 * This module only *reads* those blocks. It never looks at or changes the
 * verdict, score or comparison winner: those always come from ANSME's
 * deterministic engine. Input is treated as untrusted JSON and parsed
 * defensively; malformed parts are dropped rather than thrown.
 *
 * Deliberately not surfaced: prompts, provider credentials, token counts,
 * costs, prompt versions and raw validation issue lists.
 */

export type QuoteLocation = "title" | "structured_data" | "specification_table" | "page_text";

export interface AiQuote {
  text: string;
  location: string;
  locationLabel: string;
}

export interface AiClaim {
  label: string;
  value: string;
  quotes: AiQuote[];
}

export interface AiRequirement {
  requirement: string;
  status: "met" | "not_met" | "contradicted" | "unknown";
  statusLabel: string;
  rationale: string;
  quotes: AiQuote[];
}

export interface AiContradiction {
  topic: string;
  description: string;
  quotes: AiQuote[];
}

export interface AiConflict {
  field: string;
  aiValue: string;
  keptValue: string;
}

export interface AiExplanationSentence {
  text: string;
  evidence: Array<{ fact: string; quote: string | null }>;
}

export interface AiExplanationView {
  text: string;
  sentences: AiExplanationSentence[];
}

export interface AiValidationView {
  /** Every claim shown passed quote validation (unsupported ones were removed). */
  passed: boolean;
  /** Share of the model's quotes found verbatim in the page, before removal (0-1), if reported. */
  quoteValidity: number | null;
  removedClaims: number;
  outcome: string;
  outcomeLabel: string;
}

export type AiPanel =
  /** AI disabled, not configured, skipped, or an older response: show nothing. */
  | { kind: "absent" }
  /** AI was attempted and produced no usable evidence; the analysis is deterministic only. */
  | { kind: "failed" }
  | {
      kind: "evidence";
      validation: AiValidationView;
      claims: AiClaim[];
      features: { present: AiClaim[]; absent: AiClaim[] };
      requirements: AiRequirement[];
      contradictions: AiContradiction[];
      conflicts: AiConflict[];
      explanation: AiExplanationView | null;
      model: string | null;
    };

const LOCATION_LABELS: Record<QuoteLocation, string> = {
  title: "Page title",
  structured_data: "Structured data",
  specification_table: "Specification table",
  page_text: "Page text",
};

const OUTCOME_LABELS: Record<string, string> = {
  validated: "Validated on the first attempt",
  repaired: "Validated after one correction round",
  sanitized: "Unsupported claims removed; remaining claims validated",
};

const REQUIREMENT_LABELS: Record<AiRequirement["status"], string> = {
  met: "Met",
  not_met: "Not met",
  contradicted: "Contradicted on the page",
  unknown: "Unknown",
};

/** Keys this module reads from the backend JSON (a closed set, so no index signature). */
type Key =
  | "text"
  | "location"
  | "status"
  | "quotes"
  | "value"
  | "amount"
  | "currency"
  | "sentences"
  | "evidence"
  | "fact"
  | "quote"
  | "outcome"
  | "validation"
  | "raw"
  | "quote_validity"
  | "title"
  | "brand"
  | "price"
  | "rating"
  | "review_count"
  | "specifications"
  | "name"
  | "unit"
  | "features"
  | "polarity"
  | "requirements"
  | "requirement"
  | "rationale"
  | "contradictions"
  | "topic"
  | "description"
  | "field_decisions"
  | "conflict"
  | "field"
  | "ai_value"
  | "deterministic_value"
  | "provenance"
  | "final_passed"
  | "removed_claims"
  | "explanation"
  | "model";
type Json = { [K in Key]?: unknown };

function isObject(value: unknown): value is Json {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function str(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

function list(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function quotes(value: unknown): AiQuote[] {
  return list(value).flatMap((item) => {
    if (!isObject(item)) return [];
    const text = str(item.text);
    if (!text) return [];
    const location = str(item.location) ?? "page_text";
    return [
      { text, location, locationLabel: LOCATION_LABELS[location as QuoteLocation] ?? "Page" },
    ];
  });
}

function scalarClaim(label: string, claim: unknown, format: (c: Json) => string | null): AiClaim[] {
  if (!isObject(claim) || claim.status !== "stated") return [];
  const value = format(claim);
  const q = quotes(claim.quotes);
  // A claim is only displayed with the quote that supports it.
  return value && q.length ? [{ label, value, quotes: q }] : [];
}

function display(value: unknown): string {
  if (value === null || value === undefined) return "unknown";
  return typeof value === "number" ? String(value) : String(value);
}

function explanationView(value: unknown): AiExplanationView | null {
  if (!isObject(value)) return null;
  const sentences = list(value.sentences).flatMap((s) => {
    if (!isObject(s)) return [];
    const text = str(s.text);
    if (!text) return [];
    const evidence = list(s.evidence).flatMap((e) => {
      if (!isObject(e)) return [];
      const fact = str(e.fact);
      return fact ? [{ fact, quote: str(e.quote) }] : [];
    });
    return [{ text, evidence }];
  });
  const text = str(value.text) ?? sentences.map((s) => s.text).join(" ");
  return text ? { text, sentences } : null;
}

/**
 * Build the AI panel for an analysis. Accepts either a live `/analyze` result
 * (`ai_evidence` + `ai_explanation`) or a history record (`ai_evidence` with
 * a nested `explanation`).
 */
export function buildAiPanel(
  product: { ai_evidence?: unknown; ai_explanation?: unknown } | null | undefined,
): AiPanel {
  const summary = product?.ai_evidence;
  if (!isObject(summary)) return { kind: "absent" };
  const outcome = str(summary.outcome) ?? "unknown";
  if (outcome === "skipped") return { kind: "absent" };
  const evidence = summary.evidence;
  if (outcome === "failed" || !isObject(evidence)) return { kind: "failed" };

  const validation = isObject(summary.validation) ? summary.validation : {};
  const raw = isObject(validation.raw) ? validation.raw : {};
  const quoteValidity = typeof raw.quote_validity === "number" ? raw.quote_validity : null;

  const claims = [
    ...scalarClaim("Title", evidence.title, (c) => str(c.value)),
    ...scalarClaim("Brand", evidence.brand, (c) => str(c.value)),
    ...scalarClaim("Price", evidence.price, (c) =>
      typeof c.amount === "number"
        ? `${c.amount}${str(c.currency) ? ` ${str(c.currency)}` : ""}`
        : null,
    ),
    ...scalarClaim("Rating", evidence.rating, (c) =>
      typeof c.value === "number" ? `${c.value} / 5` : null,
    ),
    ...scalarClaim("Review count", evidence.review_count, (c) =>
      typeof c.value === "number" ? String(c.value) : null,
    ),
    ...list(evidence.specifications).flatMap((s) => {
      if (!isObject(s)) return [];
      const name = str(s.name);
      const value = str(s.value);
      const q = quotes(s.quotes);
      if (!name || !value || !q.length) return [];
      return [
        {
          label: name,
          value: str(s.unit) && !value.endsWith(String(s.unit)) ? `${value} ${s.unit}` : value,
          quotes: q,
        },
      ];
    }),
  ];

  const features = { present: [] as AiClaim[], absent: [] as AiClaim[] };
  for (const f of list(evidence.features)) {
    if (!isObject(f)) continue;
    const text = str(f.text);
    const q = quotes(f.quotes);
    if (!text || !q.length) continue;
    (f.polarity === "absent" ? features.absent : features.present).push({
      label: f.polarity === "absent" ? "Explicitly not offered" : "Stated feature",
      value: text,
      quotes: q,
    });
  }

  const requirements = list(evidence.requirements).flatMap((r): AiRequirement[] => {
    if (!isObject(r)) return [];
    const requirement = str(r.requirement);
    const status = r.status as AiRequirement["status"];
    if (!requirement || !(status in REQUIREMENT_LABELS)) return [];
    return [
      {
        requirement,
        status,
        statusLabel: REQUIREMENT_LABELS[status],
        rationale: str(r.rationale) ?? "",
        quotes: quotes(r.quotes),
      },
    ];
  });

  const contradictions = list(evidence.contradictions).flatMap((c): AiContradiction[] => {
    if (!isObject(c)) return [];
    const topic = str(c.topic);
    return topic
      ? [{ topic, description: str(c.description) ?? "", quotes: quotes(c.quotes) }]
      : [];
  });

  const conflicts = list(summary.field_decisions).flatMap((d): AiConflict[] => {
    if (!isObject(d) || !isObject(d.conflict)) return [];
    return [
      {
        field: str(d.field) ?? "field",
        aiValue: display(d.conflict.ai_value),
        keptValue: display(d.conflict.deterministic_value),
      },
    ];
  });

  const provenance = isObject(summary.provenance) ? summary.provenance : {};
  return {
    kind: "evidence",
    validation: {
      passed: validation.final_passed === true,
      quoteValidity,
      removedClaims: list(validation.removed_claims).length,
      outcome,
      outcomeLabel: OUTCOME_LABELS[outcome] ?? "Validation status unavailable",
    },
    claims,
    features,
    requirements,
    contradictions,
    conflicts,
    explanation: explanationView(product?.ai_explanation ?? summary.explanation),
    model: str(provenance.model),
  };
}
