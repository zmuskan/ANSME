/**
 * AI evidence for each product on the comparison screen.
 *
 * `/analytics/compare` returns `ai_evidence.product_a` / `product_b`: the
 * server's schema-checked copy of the evidence `/analyze` produced (with the
 * explanation nested). That copy is preferred. A product with no successful
 * pairwise comparison (for example when the compare call failed) falls back to
 * its own `/analyze` result, which the server validated when it was produced.
 * Either way the panel is built by `buildAiPanel`, which only shows claims that
 * carry a supporting quote.
 */

export interface PairwiseEvidence {
  productAIndex: number;
  productBIndex: number;
  result: { ai_evidence?: { product_a?: unknown; product_b?: unknown } | null };
}

export interface EvidenceSource {
  ai_evidence?: unknown;
  ai_explanation?: unknown;
}

export function comparisonEvidenceFor(
  index: number,
  product: EvidenceSource,
  pairwise: readonly PairwiseEvidence[],
): EvidenceSource {
  for (const pair of pairwise) {
    const carried = pair.result.ai_evidence;
    if (!carried || typeof carried !== "object") continue;
    const key =
      pair.productAIndex === index
        ? "product_a"
        : pair.productBIndex === index
          ? "product_b"
          : null;
    if (!key || !(key in carried)) continue;
    const value = carried[key];
    // The server answered for this product: use its copy, including an
    // explicit null (absent or rejected as malformed).
    return value === null || value === undefined ? {} : { ai_evidence: value };
  }
  return { ai_evidence: product.ai_evidence, ai_explanation: product.ai_explanation };
}
