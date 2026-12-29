import assert from "node:assert/strict";
import test from "node:test";

import { buildAiPanel } from "../src/lib/ai-evidence.ts";
import { comparisonEvidenceFor } from "../src/lib/comparison-evidence.ts";

const q = (text, location = "page_text") => ({ text, location });

function summary(title, extra = {}) {
  return {
    outcome: "validated",
    evidence: {
      title: { value: title, status: "stated", quotes: [q(title, "title")] },
      brand: { value: null, status: "not_found", quotes: [] },
      price: { amount: 899, currency: "INR", status: "stated", quotes: [q("Price: ₹899.")] },
      rating: { value: null, status: "not_found", quotes: [] },
      review_count: { value: null, status: "not_found", quotes: [] },
      specifications: [],
      features: [],
      requirements: [],
      contradictions: [],
      uncertainties: [],
    },
    validation: {
      raw: { passed: true, quote_validity: 1 },
      final_passed: true,
      removed_claims: [],
    },
    provenance: { provider: "openai_compatible", model: "local-model" },
    ...extra,
  };
}

const products = [
  {
    ai_evidence: summary("Bottle A"),
    ai_explanation: { sentences: [{ text: "A live explanation.", evidence: [] }] },
  },
  { ai_evidence: summary("Bottle B") },
  { ai_evidence: summary("Bottle C") },
];

const pair = (a, b, carried) => ({
  productAIndex: a,
  productBIndex: b,
  result: { ai_evidence: carried },
});

test("each product takes the server's checked copy from the compare response", () => {
  const carriedA = summary("Bottle A (server copy)", {
    explanation: { text: "Nested.", sentences: [{ text: "Nested.", evidence: [] }] },
  });
  const pairs = [pair(0, 1, { product_a: carriedA, product_b: summary("Bottle B (server copy)") })];
  const a = buildAiPanel(comparisonEvidenceFor(0, products[0], pairs));
  const b = buildAiPanel(comparisonEvidenceFor(1, products[1], pairs));
  assert.equal(a.kind, "evidence");
  assert.equal(a.claims.find((c) => c.label === "Title").value, "Bottle A (server copy)");
  // History-style nested explanation is used, not the live one sent with the product.
  assert.equal(a.explanation.text, "Nested.");
  assert.equal(b.claims.find((c) => c.label === "Title").value, "Bottle B (server copy)");
});

test("a product's index is matched in either position of a pair", () => {
  const pairs = [pair(0, 2, { product_a: summary("A"), product_b: summary("C (as B)") })];
  const c = buildAiPanel(comparisonEvidenceFor(2, products[2], pairs));
  assert.equal(c.claims.find((x) => x.label === "Title").value, "C (as B)");
});

test("an explicit null from the server hides the panel instead of falling back", () => {
  const pairs = [pair(0, 1, { product_a: null, product_b: summary("B") })];
  assert.equal(buildAiPanel(comparisonEvidenceFor(0, products[0], pairs)).kind, "absent");
});

test("without compare data the product's own /analyze evidence is used", () => {
  const panel = buildAiPanel(comparisonEvidenceFor(1, products[1], []));
  assert.equal(panel.claims.find((c) => c.label === "Title").value, "Bottle B");
  // Older compare responses have no ai_evidence key: same fallback.
  const old = buildAiPanel(
    comparisonEvidenceFor(0, products[0], [{ productAIndex: 0, productBIndex: 1, result: {} }]),
  );
  assert.equal(old.explanation.text, "A live explanation.");
});

test("failed and absent evidence render as failed and absent", () => {
  const pairs = [pair(0, 1, { product_a: { outcome: "failed" }, product_b: undefined })];
  assert.equal(buildAiPanel(comparisonEvidenceFor(0, products[0], pairs)).kind, "failed");
  assert.equal(buildAiPanel(comparisonEvidenceFor(1, {}, pairs)).kind, "absent");
});

test("claims without a supporting quote are still not shown", () => {
  const unquoted = summary("X");
  unquoted.evidence.price = { amount: 1, currency: "INR", status: "stated", quotes: [] };
  const pairs = [pair(0, 1, { product_a: unquoted, product_b: null })];
  const panel = buildAiPanel(comparisonEvidenceFor(0, {}, pairs));
  assert.equal(
    panel.claims.some((c) => c.label === "Price"),
    false,
  );
});
