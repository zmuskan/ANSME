/**
 * Per-requirement results for display.
 *
 * Two shapes reach the UI:
 * - deterministic items: `{ requirement, method, status, sources, evidence }`;
 * - rows merged with validated AI assessments, which add `decided_by` and
 *   tag each evidence excerpt with `origin: "deterministic" | "ai"`.
 * Both are rendered the same way. Analyses saved before per-requirement
 * results were stored only have `requirement_match`; they show that score
 * as it was computed at the time.
 *
 * Scoring (backend, see SCORING.md): met / (met + not_met) * 10. Unknown and
 * contradicted requirements are "unverified" and excluded; when nothing is
 * verifiable the result is "Insufficient evidence", never 0/10.
 */

export type RequirementStatus = "met" | "not_met" | "unknown";

export interface RequirementEvidence {
  sourceLabel: string;
  text: string;
  origin: "deterministic" | "ai";
}

export interface RequirementRow {
  requirement: string;
  status: RequirementStatus;
  statusLabel: "MET" | "NOT MET" | "UNKNOWN";
  note: string | null;
  decidedBy: string | null;
  evidence: RequirementEvidence[];
  /** "ideally ...": counts half and never rules a product out. */
  preferred: boolean;
  /** Something the buyer wants to avoid ("no leather"). */
  avoid: boolean;
  /** Nearest page text for an unverified item. A pointer, not evidence. */
  closestText: string | null;
}

export interface RequirementSummaryView {
  status: "assessed" | "insufficient_evidence";
  met: number;
  notMet: number;
  unverified: number;
  total: number;
  score: number | null;
}

export type RequirementView =
  | { kind: "not_requested" }
  | { kind: "legacy"; score: number }
  | { kind: "results"; summary: RequirementSummaryView; rows: RequirementRow[] };

type Key =
  | "requirement"
  | "status"
  | "decided_by"
  | "evidence"
  | "text"
  | "source"
  | "origin"
  | "total"
  | "met"
  | "not_met"
  | "unverified"
  | "score"
  | "summary"
  | "assessments"
  | "note"
  | "priority"
  | "polarity"
  | "closest_text";
type Json = { [K in Key]?: unknown };

const SOURCE_LABELS: Record<string, string> = {
  title: "Title",
  description: "Description",
  specifications: "Specifications",
  page_text: "Page text (AI quote)",
  structured_data: "Structured data (AI quote)",
  specification_table: "Specification table (AI quote)",
};

const DECIDED_BY: Record<string, string> = {
  both: "Deterministic check and AI evidence agree",
  deterministic: "Deterministic check",
  ai: "Validated AI evidence",
  conflict: "Deterministic check and AI evidence disagree",
};

const STATUS_LABELS = { met: "MET", not_met: "NOT MET", unknown: "UNKNOWN" } as const;

function isObject(value: unknown): value is Json {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function str(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

function count(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 ? value : 0;
}

function row(item: unknown): RequirementRow | null {
  if (!isObject(item)) return null;
  const requirement = str(item.requirement);
  if (!requirement) return null;
  const raw = str(item.status);
  const status: RequirementStatus = raw === "met" || raw === "not_met" ? raw : "unknown";
  const decided = str(item.decided_by);
  const note =
    raw === "contradicted"
      ? "The listing contradicts itself on this point."
      : decided === "conflict"
        ? "The deterministic check and the AI evidence disagree, so it is not counted."
        : status === "unknown"
          ? (str(item.note) ??
            "Not confirmed by the listing; not counted for or against the product.")
          : null;
  const evidence = (Array.isArray(item.evidence) ? item.evidence : []).flatMap(
    (e): RequirementEvidence[] => {
      if (!isObject(e)) return [];
      const text = str(e.text);
      if (!text) return [];
      const source = str(e.source) ?? "page_text";
      return [
        {
          sourceLabel: SOURCE_LABELS[source] ?? source,
          text,
          origin: e.origin === "ai" ? "ai" : "deterministic",
        },
      ];
    },
  );
  return {
    requirement,
    status,
    statusLabel: STATUS_LABELS[status],
    note,
    decidedBy: decided ? (DECIDED_BY[decided] ?? null) : null,
    evidence,
    preferred: item.priority === "preferred",
    avoid: item.polarity === "avoid",
    closestText: status === "unknown" ? str(item.closest_text) : null,
  };
}

/**
 * Accepts a live `/analyze` analysis block, or a history record's
 * `requirement_results` (`{ summary, assessments }`) plus its
 * `requirement_match`.
 */
export function buildRequirementView(
  analysis:
    | {
        requirement_match?: number | null;
        requirement_summary?: unknown;
        requirement_assessments?: unknown;
      }
    | null
    | undefined,
): RequirementView {
  const summary = analysis?.requirement_summary;
  const rows = (
    Array.isArray(analysis?.requirement_assessments) ? analysis.requirement_assessments : []
  )
    .map(row)
    .filter((r): r is RequirementRow => r !== null);
  if (isObject(summary) && count(summary.total) > 0) {
    const met = count(summary.met);
    const notMet = count(summary.not_met);
    return {
      kind: "results",
      summary: {
        status: met + notMet > 0 ? "assessed" : "insufficient_evidence",
        met,
        notMet,
        unverified: count(summary.unverified),
        total: count(summary.total),
        score: met + notMet > 0 && typeof summary.score === "number" ? summary.score : null,
      },
      rows,
    };
  }
  const legacy = analysis?.requirement_match;
  if (typeof legacy === "number" && Number.isFinite(legacy))
    return { kind: "legacy", score: legacy };
  return { kind: "not_requested" };
}

/**
 * The score and the evidence coverage behind it, kept apart so the coverage
 * can be shown next to the score wherever the score appears.
 *
 * The score only counts requirements the listing confirms or rules out, so a
 * single checkable requirement that is met scores 10/10 even when the other
 * requirements could not be checked. `limited` marks that case: fewer
 * requirements were checked than were asked for.
 */
export interface RequirementScoreParts {
  /** "7.5/10", "Insufficient evidence", "Not assessed", or a legacy "3.3/10". */
  score: string;
  /** "from 1 of 4 requirements (1 met · 3 unverified)"; null when there is none. */
  coverage: string | null;
  /** Some requested requirements could not be checked. */
  limited: boolean;
  checked: number;
  total: number;
}

function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

export function requirementScoreParts(view: RequirementView): RequirementScoreParts {
  if (view.kind === "not_requested")
    return { score: "Not assessed", coverage: null, limited: false, checked: 0, total: 0 };
  if (view.kind === "legacy")
    return {
      score: `${view.score}/10`,
      coverage: "coverage not recorded for this saved analysis",
      limited: false,
      checked: 0,
      total: 0,
    };
  const { met, notMet, unverified, total } = view.summary;
  const checked = met + notMet;
  if (view.summary.status === "insufficient_evidence")
    return {
      score: "Insufficient evidence",
      coverage:
        total === 1
          ? "the requirement could not be checked"
          : `none of ${total} requirements could be checked`,
      limited: true,
      checked: 0,
      total,
    };
  const parts = [`${met} met`];
  if (notMet) parts.push(`${notMet} not met`);
  if (unverified) parts.push(`${unverified} unverified`);
  return {
    score: `${view.summary.score}/10`,
    coverage: `from ${checked} of ${plural(total, "requirement")} (${parts.join(" · ")})`,
    limited: checked < total,
    checked,
    total,
  };
}

/** One-line label for tables and summaries: the score with its coverage. */
export function requirementScoreLabel(view: RequirementView): string {
  const { score, coverage } = requirementScoreParts(view);
  return coverage ? `${score} ${coverage}` : score;
}

/**
 * True when compared products' requirement scores rest on different numbers
 * of checked requirements, so the scores are not like for like.
 */
export function requirementCoverageDiffers(views: RequirementView[]): boolean {
  const checked = views
    .filter((view) => view.kind === "results")
    .map((view) => requirementScoreParts(view).checked);
  return new Set(checked).size > 1;
}

/** The comparable 0-10 score, or null when there is none (never 0 for unknown). */
export function requirementScore(view: RequirementView): number | null {
  if (view.kind === "legacy") return view.score;
  if (view.kind === "results") return view.summary.score;
  return null;
}

/** Maps a stored history record onto the live analysis fields. */
export function requirementFieldsFromHistory(record: {
  requirement_match?: number | null;
  requirement_results?: unknown;
}): { requirement_summary?: unknown; requirement_assessments?: unknown } {
  const stored = record.requirement_results;
  if (!isObject(stored)) return {};
  return {
    ...(stored.summary !== undefined ? { requirement_summary: stored.summary } : {}),
    ...(Array.isArray(stored.assessments) ? { requirement_assessments: stored.assessments } : {}),
  };
}
