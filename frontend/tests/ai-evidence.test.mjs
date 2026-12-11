import assert from "node:assert/strict";
import test from "node:test";

import { buildAiPanel } from "../src/lib/ai-evidence.ts";

const q = (text, location = "page_text") => ({ text, location });

function evidence(overrides = {}) {
  return {
    title: { value: "AquaMax Bottle", status: "stated", quotes: [q("AquaMax Bottle", "title")] },
    brand: {
      value: "AquaMax",
      status: "stated",
      quotes: [q("brand.name: AquaMax", "structured_data")],
    },
    price: { amount: 899, currency: "INR", status: "stated", quotes: [q("Price: ₹899.")] },
    rating: { value: null, status: "not_found", quotes: [] },
    review_count: { value: null, status: "not_found", quotes: [] },
    specifications: [
      {
        name: "Capacity",
        value: "750 ml",
        unit: null,
        quotes: [q("Capacity: 750 ml", "specification_table")],
      },
    ],
    features: [
      { text: "Leak-proof lid", polarity: "present", quotes: [q("Leak-proof lid.")] },
      {
        text: "dishwasher safe",
        polarity: "absent",
        quotes: [q("The bottle is not dishwasher safe.")],
      },
    ],
    requirements: [
      {
        requirement: "dishwasher safe",
        status: "not_met",
        quotes: [q("The bottle is not dishwasher safe.")],
        rationale: "Explicitly denied.",
      },
    ],
    contradictions: [],
    uncertainties: [],
    ...overrides,
  };
}

function aiEvidence(overrides = {}) {
  return {
    outcome: "validated",
    evidence: evidence(),
    validation: {
      raw: { passed: true, quote_validity: 1, unsupported_claim_rate: 0, issues: [] },
      final_passed: true,
      removed_claims: [],
    },
    field_decisions: [{ field: "brand", source: "ai_verified_quote" }],
    absent_features: ["dishwasher safe"],
    contradictions: [],
    provenance: {
      extractor: "llm",
      provider: "anthropic",
      model: "claude-opus-5-5",
      prompt_version: "evidence-v3",
      input_tokens: 1234,
      output_tokens: 321,
      estimated_cost_usd: 0.01,
      content_chars_sent: 900,
    },
    ...overrides,
  };
}

const explanation = {
  text: "This is a steel bottle. It is not dishwasher safe.",
  sentences: [
    {
      text: "This is a steel bottle.",
      evidence: [{ id: "E1", fact: "Product: AquaMax Bottle", quote: null }],
    },
    {
      text: "It is not dishwasher safe.",
      evidence: [
        {
          id: "E5",
          fact: "Listing explicitly denies: dishwasher safe",
          quote: "The bottle is not dishwasher safe.",
        },
      ],
    },
  ],
  model: "claude-opus-5-5",
  attempts: 1,
};

const deterministic = {
  status: "success",
  verdict: "CONSIDER",
  overall_score: 6.4,
  title: "AquaMax Bottle",
};

test("AI enabled with valid evidence: claims carry their source quotes", () => {
  const panel = buildAiPanel({
    ...deterministic,
    ai_evidence: aiEvidence(),
    ai_explanation: explanation,
  });
  assert.equal(panel.kind, "evidence");
  assert.equal(panel.validation.passed, true);
  assert.equal(panel.validation.quoteValidity, 1);
  assert.equal(panel.validation.outcomeLabel, "Validated on the first attempt");
  const labels = panel.claims.map((c) => `${c.label}=${c.value}`);
  assert.deepEqual(labels, [
    "Title=AquaMax Bottle",
    "Brand=AquaMax",
    "Price=899 INR",
    "Capacity=750 ml",
  ]);
  for (const claim of panel.claims) assert.ok(claim.quotes.length > 0, claim.label);
  assert.equal(panel.claims[1].quotes[0].locationLabel, "Structured data");
  assert.equal(panel.features.absent[0].value, "dishwasher safe");
  assert.equal(panel.requirements[0].statusLabel, "Not met");
  assert.equal(panel.explanation.text, explanation.text);
  assert.equal(
    panel.explanation.sentences[1].evidence[0].quote,
    "The bottle is not dishwasher safe.",
  );
});

test("AI disabled or an older response: nothing is shown", () => {
  for (const product of [
    deterministic,
    { ...deterministic, ai_evidence: null },
    { ...deterministic, ai_evidence: undefined },
    null,
    undefined,
  ]) {
    assert.deepEqual(buildAiPanel(product), { kind: "absent" });
  }
  assert.deepEqual(buildAiPanel({ ai_evidence: { outcome: "skipped" } }), { kind: "absent" });
});

test("missing evidence block is reported as a failed check, not shown as empty success", () => {
  assert.deepEqual(buildAiPanel({ ai_evidence: { outcome: "validated" } }), { kind: "failed" });
  assert.deepEqual(buildAiPanel({ ai_evidence: { outcome: "validated", evidence: "garbage" } }), {
    kind: "failed",
  });
});

test("failed AI analysis", () => {
  assert.deepEqual(buildAiPanel({ ...deterministic, ai_evidence: { outcome: "failed" } }), {
    kind: "failed",
  });
});

test("missing explanation keeps the evidence and shows no explanation", () => {
  const panel = buildAiPanel({ ai_evidence: aiEvidence() });
  assert.equal(panel.kind, "evidence");
  assert.equal(panel.explanation, null);
  assert.ok(panel.claims.length > 0);
  assert.equal(
    buildAiPanel({ ai_evidence: aiEvidence(), ai_explanation: { sentences: [] } }).explanation,
    null,
  );
});

test("history records: explanation is read from ai_evidence.explanation", () => {
  const panel = buildAiPanel({ ai_evidence: { ...aiEvidence(), explanation } });
  assert.equal(panel.explanation.text, explanation.text);
});

test("deterministic verdict and score are never read or changed", () => {
  const product = { ...deterministic, ai_evidence: aiEvidence(), ai_explanation: explanation };
  const before = structuredClone(product);
  const panel = buildAiPanel(product);
  assert.deepEqual(product, before, "input must not be mutated");
  assert.equal(product.verdict, "CONSIDER");
  assert.equal(product.overall_score, 6.4);
  const serialized = JSON.stringify(panel);
  assert.ok(
    !/"verdict"|overall_score|"winner"/.test(serialized),
    "the AI panel carries no verdict, score or winner",
  );
});

test("claims without a supporting quote are not displayed", () => {
  const panel = buildAiPanel({
    ai_evidence: aiEvidence({
      evidence: evidence({
        brand: { value: "Unquoted", status: "stated", quotes: [] },
        specifications: [{ name: "Weight", value: "1 kg", unit: null, quotes: [] }],
      }),
    }),
  });
  assert.ok(!panel.claims.some((c) => c.value === "Unquoted" || c.label === "Weight"));
});

test("partial validation and field conflicts are surfaced", () => {
  const panel = buildAiPanel({
    ai_evidence: aiEvidence({
      outcome: "sanitized",
      validation: {
        raw: { quote_validity: 0.5 },
        final_passed: true,
        removed_claims: ["brand", "specifications[1]"],
      },
      field_decisions: [
        {
          field: "price",
          source: "deterministic",
          conflict: { ai_value: 999, deterministic_value: 899 },
        },
      ],
    }),
  });
  assert.equal(panel.validation.removedClaims, 2);
  assert.equal(panel.validation.quoteValidity, 0.5);
  assert.match(panel.validation.outcomeLabel, /removed/);
  assert.deepEqual(panel.conflicts, [{ field: "price", aiValue: "999", keptValue: "899" }]);
});

test("no prompts, token counts, costs or prompt versions are exposed", () => {
  const serialized = JSON.stringify(
    buildAiPanel({ ai_evidence: aiEvidence(), ai_explanation: explanation }),
  );
  for (const secret of [
    "prompt_version",
    "evidence-v3",
    "input_tokens",
    "1234",
    "estimated_cost",
    "content_chars",
  ]) {
    assert.ok(!serialized.includes(secret), secret);
  }
});

test("malformed input never throws", () => {
  for (const bad of [
    { ai_evidence: [] },
    { ai_evidence: "x" },
    {
      ai_evidence: {
        outcome: 5,
        evidence: { title: 1, specifications: "no", features: [null, 3] },
      },
    },
    {
      ai_evidence: aiEvidence({
        evidence: evidence({ requirements: [{ requirement: "x", status: "bogus" }] }),
      }),
    },
  ]) {
    assert.doesNotThrow(() => buildAiPanel(bad));
  }
});
