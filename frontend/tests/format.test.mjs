import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { formatPrice } from "../src/lib/format.ts";

const sample = readFileSync(new URL("../src/data/sample-decision.json", import.meta.url), "utf8");
const state = readFileSync(new URL("../src/lib/app-state.tsx", import.meta.url), "utf8");

test("rupees use the Indian digit grouping", () => {
  assert.equal(formatPrice(5499, "INR"), "₹5,499");
  assert.equal(formatPrice(150000, "INR"), "₹1,50,000");
  assert.equal(formatPrice(12345678.5, "inr"), "₹1,23,45,678.50");
});

test("other currencies keep their own symbol and are never converted", () => {
  assert.equal(formatPrice(1499.99, "USD"), "$1,499.99");
  assert.equal(formatPrice(150000, "GBP"), "£150,000");
  assert.match(formatPrice(1499.5, "EUR"), /^1\.499,50\s€$/);
  assert.equal(formatPrice(150000, null), "150,000 (currency unknown)");
  assert.equal(formatPrice(null, "INR"), "Price not found");
});

test("the landing sample is priced in rupees throughout", () => {
  const { request, products, comparison } = JSON.parse(sample);
  assert.deepEqual([request.budget, request.budget_currency], [7500, "INR"]);
  assert.deepEqual(
    products.map((product) => formatPrice(product.price, product.price_currency)),
    ["₹5,499", "₹6,799"],
  );
  assert.equal(comparison.decision.currency_a, "INR");
  assert.doesNotMatch(sample, /\$|USD/);
});

test("the workspace starts in rupees", () => {
  assert.match(state, /budgetCurrency: "INR"/);
});
