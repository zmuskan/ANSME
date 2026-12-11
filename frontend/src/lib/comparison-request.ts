/**
 * Builds the body for POST /analytics/compare.
 *
 * The user's budget is sent as comparison context so the backend can weigh
 * budget fit; without it, price differences carry reduced weight.
 */
export interface ComparisonContext {
  budget?: number;
  budget_currency?: string | null;
}

export function buildCompareRequestBody<T>(
  productA: T,
  productB: T,
  context?: ComparisonContext,
): { product_a: T; product_b: T; context?: { budget: number; budget_currency: string | null } } {
  const budget = context?.budget;
  const hasBudget = typeof budget === "number" && Number.isFinite(budget) && budget > 0;
  return {
    product_a: productA,
    product_b: productB,
    ...(hasBudget
      ? { context: { budget, budget_currency: context?.budget_currency ?? null } }
      : {}),
  };
}
