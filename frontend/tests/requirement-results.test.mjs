import assert from "node:assert/strict";
import test from "node:test";

import {
  buildRequirementView,
  requirementFieldsFromHistory,
  requirementCoverageDiffers,
  requirementScore,
  requirementScoreLabel,
  requirementScoreParts,
} from "../src/lib/requirement-results.ts";
import { readFileSync } from "node:fs";

const summary = (met, notMet, unverified, score) => ({
  status: met + notMet ? "assessed" : "insufficient_evidence",
  total: met + notMet + unverified,
  met,
  not_met: notMet,
  unverified,
  evaluated: met + notMet,
  score,
});

test("deterministic items show status, label and evidence with its source", () => {
  const view = buildRequirementView({
    requirement_match: 5,
    requirement_summary: summary(1, 1, 1, 5),
    requirement_assessments: [
      {
        requirement: "armrests",
        method: "keyword",
        status: "met",
        sources: ["description"],
        evidence: [{ source: "description", text: "Padded armrests." }],
      },
      {
        requirement: "minimum capacity 120 kg",
        method: "numeric",
        status: "not_met",
        sources: ["specifications"],
        evidence: [{ source: "specifications", text: "Capacity: 100 kg" }],
      },
      { requirement: "headrest", method: "keyword", status: "unknown", sources: [], evidence: [] },
    ],
  });
  assert.equal(view.kind, "results");
  assert.deepEqual(
    view.rows.map((r) => r.statusLabel),
    ["MET", "NOT MET", "UNKNOWN"],
  );
  assert.deepEqual(view.rows[0].evidence, [
    { sourceLabel: "Description", text: "Padded armrests.", origin: "deterministic" },
  ]);
  assert.equal(view.rows[1].evidence[0].sourceLabel, "Specifications");
  assert.match(view.rows[2].note, /not counted/);
  assert.equal(
    requirementScoreLabel(view),
    "5/10 from 2 of 3 requirements (1 met · 1 not met · 1 unverified)",
  );
  assert.equal(requirementScore(view), 5);
});

test("nothing verifiable shows Insufficient evidence, never 0/10", () => {
  const view = buildRequirementView({
    requirement_match: null,
    requirement_summary: summary(0, 0, 2, null),
    requirement_assessments: [
      { requirement: "under", status: "unknown", evidence: [] },
      { requirement: "1500", status: "unknown", evidence: [] },
    ],
  });
  assert.equal(
    requirementScoreLabel(view),
    "Insufficient evidence none of 2 requirements could be checked",
  );
  assert.equal(requirementScoreParts(view).score, "Insufficient evidence");
  assert.equal(requirementScore(view), null);
  assert.equal(view.rows.length, 2);
});

test("merged AI rows render the same way, with decision and AI quotes", () => {
  const view = buildRequirementView({
    requirement_summary: summary(1, 0, 2, 10),
    requirement_assessments: [
      {
        requirement: "lumbar support",
        status: "met",
        decided_by: "ai",
        method: "ai_validated",
        evidence: [{ source: "page_text", text: "Adjustable lumbar support.", origin: "ai" }],
      },
      {
        requirement: "supports at least 100 kg",
        status: "unknown",
        decided_by: "conflict",
        evidence: [
          { source: "specifications", text: "Capacity: 150 kg", origin: "deterministic" },
          { source: "page_text", text: "Max load 80 kg.", origin: "ai" },
        ],
      },
      { requirement: "waterproof", status: "contradicted", decided_by: "ai", evidence: [] },
    ],
  });
  const [ai, conflict, contradicted] = view.rows;
  assert.equal(ai.decidedBy, "Validated AI evidence");
  assert.deepEqual(ai.evidence[0], {
    sourceLabel: "Page text (AI quote)",
    text: "Adjustable lumbar support.",
    origin: "ai",
  });
  assert.equal(conflict.statusLabel, "UNKNOWN");
  assert.match(conflict.note, /disagree/);
  assert.deepEqual(
    conflict.evidence.map((e) => e.origin),
    ["deterministic", "ai"],
  );
  // "contradicted" is shown as UNKNOWN with an explanation.
  assert.equal(contradicted.statusLabel, "UNKNOWN");
  assert.match(contradicted.note, /contradicts itself/);
});

test("no requirements and legacy history records", () => {
  assert.equal(buildRequirementView({ requirement_match: null }).kind, "not_requested");
  assert.equal(buildRequirementView(undefined).kind, "not_requested");
  const legacy = buildRequirementView({ requirement_match: 3.3 });
  assert.deepEqual(legacy, { kind: "legacy", score: 3.3 });
  assert.equal(
    requirementScoreLabel(legacy),
    "3.3/10 coverage not recorded for this saved analysis",
  );
  assert.equal(
    requirementScoreParts(buildRequirementView({ requirement_match: null })).coverage,
    null,
  );
});

test("history requirement_results map onto the live fields", () => {
  const stored = {
    summary: summary(1, 0, 0, 10),
    assessments: [{ requirement: "x", status: "met", evidence: [] }],
  };
  const fields = requirementFieldsFromHistory({
    requirement_match: 10,
    requirement_results: stored,
  });
  assert.deepEqual(fields, {
    requirement_summary: stored.summary,
    requirement_assessments: stored.assessments,
  });
  assert.deepEqual(
    requirementFieldsFromHistory({ requirement_match: 4, requirement_results: null }),
    {},
  );
  const view = buildRequirementView({ requirement_match: 10, ...fields });
  assert.equal(view.kind, "results");
});

test("malformed entries are skipped, not shown", () => {
  const view = buildRequirementView({
    requirement_summary: summary(1, 0, 0, 10),
    requirement_assessments: [
      null,
      "met",
      { status: "met" },
      {
        requirement: "ok",
        status: "met",
        evidence: [{ text: "" }, { source: "title", text: "OK Shoe" }, 5],
      },
    ],
  });
  assert.equal(view.rows.length, 1);
  assert.deepEqual(view.rows[0].evidence, [
    { sourceLabel: "Title", text: "OK Shoe", origin: "deterministic" },
  ]);
});

test("one checkable requirement scoring 10/10 always carries its limited coverage", () => {
  const view = buildRequirementView({ requirement_summary: summary(1, 0, 3, 10) });
  const parts = requirementScoreParts(view);
  assert.deepEqual(parts, {
    score: "10/10",
    coverage: "from 1 of 4 requirements (1 met · 3 unverified)",
    limited: true,
    checked: 1,
    total: 4,
  });
  assert.equal(
    requirementScoreLabel(view),
    "10/10 from 1 of 4 requirements (1 met · 3 unverified)",
  );
});

test("full coverage is not flagged as limited", () => {
  const parts = requirementScoreParts(
    buildRequirementView({ requirement_summary: summary(3, 1, 0, 7.5) }),
  );
  assert.equal(parts.coverage, "from 4 of 4 requirements (3 met · 1 not met)");
  assert.equal(parts.limited, false);
  const one = requirementScoreParts(
    buildRequirementView({ requirement_summary: summary(1, 0, 0, 10) }),
  );
  assert.equal(one.coverage, "from 1 of 1 requirement (1 met)");
});

test("comparison flags scores that rest on different numbers of checked requirements", () => {
  const narrow = buildRequirementView({ requirement_summary: summary(1, 0, 3, 10) });
  const broad = buildRequirementView({ requirement_summary: summary(3, 1, 0, 7.5) });
  const broad2 = buildRequirementView({ requirement_summary: summary(2, 2, 0, 5) });
  assert.equal(requirementCoverageDiffers([narrow, broad]), true);
  assert.equal(requirementCoverageDiffers([broad, broad2]), false);
  // Products without per-requirement results are left out of the check.
  assert.equal(
    requirementCoverageDiffers([broad, { kind: "legacy", score: 4 }, { kind: "not_requested" }]),
    false,
  );
});

test("every requirement score on screen is rendered with its coverage", () => {
  // Static guard: the score only reaches the page through RequirementScore,
  // which adds the coverage. No screen prints the bare number.
  const read = (path) => readFileSync(new URL(`../src/${path}`, import.meta.url), "utf8");
  const comparison = read("screens/comparison.tsx");
  const component = read("components/requirement-results.tsx");
  assert.match(comparison, /<RequirementScore view=\{requirementViews\[index\]!\} \/>/);
  assert.match(comparison, /requirementCoverageDiffers\(requirementViews\)/);
  assert.match(component, /parts\.coverage &&/);
  for (const source of [comparison, component, read("screens/result.tsx")]) {
    assert.doesNotMatch(source, /requirement_match|requirementScore\(/);
  }
});

test("carries preferences, avoided items, parser notes and the closest page text", () => {
  const view = buildRequirementView({
    requirement_summary: { total: 3, met: 0, not_met: 0, unverified: 3 },
    requirement_assessments: [
      { requirement: "foldable", status: "unknown", priority: "preferred", closest_text: "Folds." },
      { requirement: "no leather", status: "met", polarity: "avoid", closest_text: "ignored" },
      { requirement: "lighter than my old one", status: "unknown", note: "Compares." },
    ],
  });
  const [fold, leather, lighter] = view.rows;
  assert.deepEqual([fold.preferred, fold.avoid, fold.closestText], [true, false, "Folds."]);
  // Text is only offered as a pointer while the item is unverified.
  assert.deepEqual([leather.preferred, leather.avoid, leather.closestText], [false, true, null]);
  assert.equal(lighter.note, "Compares.");
});
