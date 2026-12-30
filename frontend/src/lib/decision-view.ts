/**
 * Reads the decision fields of `/analyze` and `/analytics/compare` for display.
 *
 * Saved analyses and older backends do not have these fields, so each reader
 * returns null or an empty list instead of inventing a value. Nothing here
 * decides anything: the verdict and the pairwise winners come from the backend.
 */

type Json = Record<string, unknown>;

function isObject(value: unknown): value is Json {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
function text(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value.trim() : null;
}
function number(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}
function objects(value: unknown): Json[] {
  return Array.isArray(value) ? value.filter(isObject) : [];
}

export type VerdictKind = "worth" | "consider" | "skip";

export function verdictKind(verdict: string): VerdictKind {
  const name = verdict.trim().toUpperCase();
  return name === "WORTH IT" ? "worth" : name === "SKIP" ? "skip" : "consider";
}

export type ConfidenceLevel = "high" | "medium" | "low";

export interface DecisionView {
  gates: { code: string; reason: string; maxScore: number | null }[];
  /** Only when a limit lowered the score. */
  scoreBeforeGates: number | null;
  confidence: { level: ConfidenceLevel; reasons: string[] } | null;
  checks: { topic: string; text: string }[];
  scenarios: { change: string; verdict: string; score: number }[];
  availability: "in_stock" | "preorder" | "out_of_stock" | null;
  variant: string | null;
  conflicts: { field: string; used: string; other: string }[];
  /** How each shown value was obtained: "extracted", "inferred" and so on. */
  provenance: Record<string, { status: string; source: string | null }>;
}

function level(value: unknown): ConfidenceLevel | null {
  return value === "high" || value === "medium" || value === "low" ? value : null;
}

export function decisionView(product: object): DecisionView {
  const p = product as Json;
  const overall = number(p["overall_score"]);
  const before = number(p["score_before_gates"]);
  const confidence = isObject(p["decision_confidence"]) ? p["decision_confidence"] : null;
  const confidenceLevel = level(confidence?.["level"]);
  const variant = isObject(p["variant"]) ? p["variant"] : null;
  const availability = p["availability"];
  const provenance: DecisionView["provenance"] = {};
  if (isObject(p["field_provenance"])) {
    for (const [field, entry] of Object.entries(p["field_provenance"])) {
      const status = isObject(entry) ? text(entry["status"]) : null;
      if (isObject(entry) && status) provenance[field] = { status, source: text(entry["source"]) };
    }
  }
  return {
    gates: objects(p["decision_gates"]).flatMap((gate) => {
      const reason = text(gate["reason"]);
      return reason
        ? [{ code: text(gate["code"]) ?? "", reason, maxScore: number(gate["max_score"]) }]
        : [];
    }),
    scoreBeforeGates: before !== null && overall !== null && before > overall ? before : null,
    confidence: confidenceLevel
      ? {
          level: confidenceLevel,
          reasons: Array.isArray(confidence?.["reasons"])
            ? confidence["reasons"].flatMap((r) => text(r) ?? [])
            : [],
        }
      : null,
    checks: objects(p["checks_before_buying"]).flatMap((check) => {
      const body = text(check["text"]);
      return body ? [{ topic: text(check["topic"]) ?? "", text: body }] : [];
    }),
    scenarios: objects(p["scenarios"]).flatMap((scenario) => {
      const change = text(scenario["change"]);
      const verdict = text(scenario["verdict"]);
      const score = number(scenario["overall_score"]);
      return change && verdict && score !== null ? [{ change, verdict, score }] : [];
    }),
    availability:
      availability === "in_stock" || availability === "preorder" || availability === "out_of_stock"
        ? availability
        : null,
    variant: variant ? text(variant["name"]) : null,
    conflicts: objects(p["data_conflicts"]).flatMap((conflict) => {
      const field = text(conflict["field"]);
      return field && conflict["used"] != null && conflict["other"] != null
        ? [
            {
              field: field.replace(/^specifications\./, "").replaceAll("_", " "),
              used: String(conflict["used"]),
              other: String(conflict["other"]),
            },
          ]
        : [];
    }),
    provenance,
  };
}

// --------------------------------------------------------------------------
// Comparison
// --------------------------------------------------------------------------

export type Side = "product_a" | "product_b";
export type PairWinner = Side | "tie";

/**
 * What a comparison concluded. The last two are not ties: the listings don't
 * back up either product, or both break something the buyer asked for.
 */
export type DecisionState = "winner" | "tie" | "insufficient_evidence" | "no_fit";

/** Backends from before the state existed only send `winning_key`. */
export function decisionState(result: object): DecisionState {
  const r = result as Json;
  const state = r["decision_state"];
  if (state === "insufficient_evidence" || state === "no_fit") return state;
  return side(r["winning_key"]) ? "winner" : "tie";
}

export interface PairResult {
  productAIndex: number;
  productBIndex: number;
  result: { winning_key: PairWinner };
}

export interface Ranking {
  /** Product indexes, best first. */
  order: number[];
  /** The product that beats every other one, or null when none does. */
  leader: number | null;
  wins: number[];
  /** Every pair was compared. Without that, no leader is named. */
  complete: boolean;
}

export function rankProducts(scores: readonly number[], pairs: readonly PairResult[]): Ranking {
  const wins = scores.map(() => 0);
  for (const pair of pairs) {
    const key = pair.result.winning_key;
    const index =
      key === "product_a" ? pair.productAIndex : key === "product_b" ? pair.productBIndex : -1;
    if (index in wins) wins[index]! += 1;
  }
  const complete = scores.length > 1 && pairs.length === (scores.length * (scores.length - 1)) / 2;
  const order = scores
    .map((_, index) => index)
    .sort((a, b) => (complete ? wins[b]! - wins[a]! : 0) || scores[b]! - scores[a]! || a - b);
  const leader = complete ? wins.indexOf(scores.length - 1) : -1;
  return { order, leader: leader === -1 ? null : leader, wins, complete };
}

const VERDICT_ORDER = { skip: 0, consider: 1, worth: 2 } as const;

/**
 * A product whose own verdict is stronger than the leader's. It happens when
 * the leader lacks a fact, such as a rating: missing facts are left out of a
 * comparison but cap a verdict. The page has to say so.
 */
export function strongerThanLeader(verdicts: readonly string[], leader: number): number | null {
  const rank = (index: number) => VERDICT_ORDER[verdictKind(verdicts[index]!)];
  const best = verdicts.reduce((top, _, index) => (rank(index) > rank(top) ? index : top), leader);
  return best === leader ? null : best;
}

export type CellStatus = "met" | "not_met" | "unknown";

export interface MatrixCell {
  status: CellStatus;
  evidence: { text: string; source: string }[];
  note: string | null;
}

export interface Dimension {
  key: string;
  label: string;
  /** 0 to 1, or null when it could not be compared. */
  a: number | null;
  b: number | null;
  /** Share of the decision, 0 to 1. */
  weight: number;
  note: string | null;
}

export interface PairView {
  winner: PairWinner;
  state: DecisionState;
  /** Price and rating on their own, which hold even when no winner is named. */
  standalone: string[];
  reason: string | null;
  closeCall: boolean;
  confidence: ConfidenceLevel | null;
  warnings: string[];
  dimensions: Dimension[];
  matrix: { requirement: string; preferred: boolean; a: MatrixCell; b: MatrixCell }[];
  tradeOffs: { favours: Side | null; text: string }[];
  robustness: {
    label: "robust" | "mostly_stable" | "sensitive" | "tie";
    tested: number;
    changes: { condition: string; winner: PairWinner }[];
    byPriority: { priority: string; winner: PairWinner }[];
    priceToChange: { product: Side; price: number; currency: string | null; drop: number } | null;
  } | null;
}

const DIMENSION_LABELS: Record<string, string> = {
  value: "Price and value",
  quality: "Rating, allowing for review count",
  requirements: "Your requirements",
};
const PRIORITY_LABELS: Record<string, string> = {
  value: "Price and value",
  quality: "Rating quality",
  requirements: "Meeting requirements",
};
/** Always-true notes that belong in the method section, not in a warning. */
const STANDING_NOTES = [
  /customer-review sentiment is unavailable/i,
  /^Lexical requirement matches/i,
];

function side(value: unknown): Side | null {
  return value === "product_a" || value === "product_b" ? value : null;
}
function pairWinner(value: unknown): PairWinner | null {
  return value === "tie" ? "tie" : side(value);
}

function cell(value: unknown): MatrixCell {
  const item = isObject(value) ? value : {};
  const status = item["status"];
  return {
    status: status === "met" || status === "not_met" ? status : "unknown",
    evidence: objects(item["evidence"]).flatMap((e) => {
      const body = text(e["text"]);
      return body ? [{ text: body, source: text(e["source"]) ?? "page" }] : [];
    }),
    note: text(item["note"]),
  };
}

/** The engine writes "Product A"; people read product names. */
export function nameProducts(message: string, a: string, b: string): string {
  return message.replace(/\bProduct ([AB])\b/g, (_, key: string) => (key === "A" ? a : b));
}

export function pairView(result: object, nameA: string, nameB: string): PairView {
  const r = result as Json;
  const decision = isObject(r["decision"]) ? r["decision"] : {};
  const named = (value: unknown) => {
    const message = text(value);
    return message ? nameProducts(message, nameA, nameB) : null;
  };
  const scores = isObject(decision["dimension_scores"]) ? decision["dimension_scores"] : {};
  const robust = isObject(r["robustness"]) ? r["robustness"] : null;
  const label = robust?.["label"];
  const price = isObject(robust?.["price_to_change"]) ? robust["price_to_change"] : null;
  const priceSide = side(price?.["product"]);
  const priceValue = number(price?.["price"]);
  const priorities = isObject(robust?.["winner_by_priority"]) ? robust["winner_by_priority"] : {};
  const state = decisionState(result);
  const compared = isObject(r["comparison"]) ? r["comparison"] : {};
  return {
    winner: state === "winner" ? (pairWinner(r["winning_key"]) ?? "tie") : "tie",
    state,
    standalone: ["price", "rating"].flatMap((key) => named(compared[key]) ?? []),
    reason: named(decision["reason"]),
    closeCall: decision["close_call"] === true,
    confidence: level(isObject(decision["confidence"]) ? decision["confidence"]["label"] : null),
    warnings: (Array.isArray(decision["warnings"]) ? decision["warnings"] : [])
      .flatMap((w) => named(w) ?? [])
      .filter((w) => !STANDING_NOTES.some((note) => note.test(w))),
    dimensions: Object.keys(DIMENSION_LABELS).flatMap((key) => {
      const item = scores[key];
      if (!isObject(item)) return [];
      const compared = item["status"] === "compared";
      return [
        {
          key,
          label: DIMENSION_LABELS[key]!,
          a: compared ? number(item["product_a"]) : null,
          b: compared ? number(item["product_b"]) : null,
          weight: number(item["weight"]) ?? 0,
          note: text(item["note"]),
        },
      ];
    }),
    matrix: objects(r["requirement_matrix"]).flatMap((row) => {
      const requirement = text(row["requirement"]);
      return requirement
        ? [
            {
              requirement,
              preferred: row["priority"] === "preferred",
              a: cell(row["product_a"]),
              b: cell(row["product_b"]),
            },
          ]
        : [];
    }),
    tradeOffs: objects(r["trade_offs"]).flatMap((item) => {
      const body = named(item["text"]);
      return body ? [{ favours: side(item["favours"]), text: body }] : [];
    }),
    robustness:
      robust &&
      (label === "robust" || label === "mostly_stable" || label === "sensitive" || label === "tie")
        ? {
            label,
            tested: number(robust["variations_tested"]) ?? 0,
            changes: objects(robust["changes_winner"]).flatMap((item) => {
              const condition = text(item["if"]);
              const winner = pairWinner(item["winner"]);
              return condition && winner ? [{ condition, winner }] : [];
            }),
            byPriority: Object.keys(PRIORITY_LABELS).flatMap((key) => {
              const winner = pairWinner(priorities[key]);
              return winner ? [{ priority: PRIORITY_LABELS[key]!, winner }] : [];
            }),
            priceToChange:
              priceSide && priceValue !== null
                ? {
                    product: priceSide,
                    price: priceValue,
                    currency: text(price?.["currency"]),
                    drop: number(price?.["drop_percent"]) ?? 0,
                  }
                : null,
          }
        : null,
  };
}
