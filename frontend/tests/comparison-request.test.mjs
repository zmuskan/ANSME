import assert from "node:assert/strict";
import test from "node:test";

import { buildCompareRequestBody } from "../src/lib/comparison-request.ts";

test("sends the user's budget and currency as comparison context", () => {
  const body = buildCompareRequestBody(
    { title: "A" },
    { title: "B" },
    {
      budget: 5000,
      budget_currency: "INR",
    },
  );
  assert.deepEqual(body, {
    product_a: { title: "A" },
    product_b: { title: "B" },
    context: { budget: 5000, budget_currency: "INR" },
  });
});

test("omits context when no usable budget was given", () => {
  for (const budget of [undefined, 0, -1, Number.NaN]) {
    const body = buildCompareRequestBody(
      { title: "A" },
      { title: "B" },
      { budget, budget_currency: "INR" },
    );
    assert.equal("context" in body, false, `budget=${budget}`);
  }
  assert.equal("context" in buildCompareRequestBody({}, {}), false);
});

test("a missing currency is sent as null, never guessed", () => {
  const body = buildCompareRequestBody({}, {}, { budget: 10 });
  assert.deepEqual(body.context, { budget: 10, budget_currency: null });
});

test("sends a chosen priority, with or without a budget", () => {
  assert.deepEqual(buildCompareRequestBody({}, {}, { priority: "quality" }).context, {
    priority: "quality",
  });
  assert.deepEqual(
    buildCompareRequestBody({}, {}, { budget: 10, budget_currency: "USD", priority: "value" })
      .context,
    { budget: 10, budget_currency: "USD", priority: "value" },
  );
  assert.equal("context" in buildCompareRequestBody({}, {}, { priority: "balanced" }), false);
});
