import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  decisionView,
  pairView,
  rankProducts,
  strongerThanLeader,
} from "../src/lib/decision-view.ts";

const sample = JSON.parse(
  readFileSync(new URL("../src/data/sample-decision.json", import.meta.url), "utf8"),
);
const pair = (a, b, winner) => ({
  productAIndex: a,
  productBIndex: b,
  result: { winning_key: winner },
});

test("reads real engine output: limits, confidence and checks", () => {
  const view = decisionView(sample.products[0]);
  assert.deepEqual(
    view.gates.map((gate) => gate.code),
    ["requirement_not_met"],
  );
  assert.ok(view.scoreBeforeGates > sample.products[0].overall_score);
  assert.equal(view.confidence.level, "high");
  assert.ok(view.checks.length > 0);
  assert.equal(view.availability, "in_stock");
});

test("saved and malformed analyses show nothing rather than an invented value", () => {
  const empty = {
    gates: [],
    scoreBeforeGates: null,
    confidence: null,
    checks: [],
    scenarios: [],
    availability: null,
    variant: null,
    conflicts: [],
    provenance: {},
  };
  assert.deepEqual(decisionView({ overall_score: 8 }), empty);
  assert.deepEqual(
    decisionView({
      overall_score: 8,
      score_before_gates: 8,
      decision_gates: "x",
      decision_confidence: { level: "certain" },
      checks_before_buying: [null, {}],
      scenarios: [{ change: "a" }],
      availability: "maybe",
      data_conflicts: [{ field: "price" }],
    }),
    empty,
  );
});

test("reads real comparison output and uses product names", () => {
  const view = pairView(sample.comparison, "Marlo", "Pell");
  assert.equal(view.winner, "product_b");
  assert.match(view.reason, /^Pell is the only one that fits/);
  assert.deepEqual(
    view.dimensions.map((dimension) => dimension.key),
    ["value", "quality", "requirements"],
  );
  assert.equal(view.matrix.length, 5);
  assert.equal(view.matrix[0].a.status, "not_met");
  assert.equal(view.robustness.byPriority.length, 3);
});

test("a comparison without the new fields still has a winner and nothing else", () => {
  const view = pairView({ winning_key: "product_b" }, "A", "B");
  assert.equal(view.winner, "product_b");
  assert.deepEqual(
    [view.reason, view.confidence, view.robustness, view.matrix, view.dimensions],
    [null, null, null, [], []],
  );
  assert.equal(pairView({}, "A", "B").winner, "tie");
});

test("the leader is the product the engine picks against every other", () => {
  const two = rankProducts([9, 5], [pair(0, 1, "product_b")]);
  assert.deepEqual([two.leader, two.order], [1, [1, 0]]);
  const three = [pair(0, 1, "product_a"), pair(0, 2, "product_b"), pair(1, 2, "product_b")];
  assert.equal(rankProducts([9, 8, 7], three).leader, 2);
});

test("no leader is named for a tie, a cycle or a missing comparison", () => {
  assert.equal(rankProducts([9, 5], [pair(0, 1, "tie")]).leader, null);
  const cycle = [pair(0, 1, "product_a"), pair(1, 2, "product_a"), pair(0, 2, "product_b")];
  assert.equal(rankProducts([9, 8, 7], cycle).leader, null);
  const partial = rankProducts([5, 9], []);
  assert.deepEqual([partial.leader, partial.complete, partial.order], [null, false, [1, 0]]);
});

test("flags a product whose own verdict is stronger than the leader's", () => {
  assert.equal(strongerThanLeader(["WORTH IT", "SKIP", "CONSIDER"], 2), 0);
  assert.equal(strongerThanLeader(["WORTH IT", "WORTH IT"], 1), null);
  assert.equal(strongerThanLeader(["SKIP", "CONSIDER"], 1), null);
});

test("the sample has a verdict for every list of needs, and the full list matches", () => {
  const needs = sample.request.requirements.split(", ").map((_, index) => index);
  sample.products.forEach((product, index) => {
    const verdicts = sample.what_if[index];
    assert.equal(Object.keys(verdicts).length, 2 ** needs.length);
    const full = verdicts[needs.join(",")];
    assert.deepEqual([full.verdict, full.overall_score], [product.verdict, product.overall_score]);
  });
});
