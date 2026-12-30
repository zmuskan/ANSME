import type { ProductComparison, SuccessfulProduct } from "@/lib/api";
import type { Outcome } from "@/lib/app-state";
import raw from "./sample-decision.json";

/**
 * The worked example. The listings are fictional; the decision is unedited
 * engine output, written by `python -m eval.export_examples` in the backend.
 * Only the images are added here: renders of the lamp model.
 */
const IMAGES = ["/media/lamp-marlo.webp", "/media/lamp-pell.webp"];

export const SAMPLE: Outcome & { budgetValue: number } = {
  origin: "sample",
  budgetValue: raw.request.budget,
  request: {
    urls: raw.products.map((product) => product.url),
    budget: String(raw.request.budget),
    budgetCurrency: raw.request.budget_currency,
    requirements: raw.request.requirements,
    priority: "balanced",
  },
  products: (raw.products as unknown as SuccessfulProduct[]).map((product, index) => ({
    ...product,
    image_url: IMAGES[index] ?? null,
  })),
  failed: [],
  pairs: [
    {
      productAIndex: 0,
      productBIndex: 1,
      result: raw.comparison as unknown as ProductComparison,
    },
  ],
};

/** The needs in the order they were written. Each has one result per product. */
export const SAMPLE_NEEDS = raw.request.requirements.split(", ");

export interface WhatIf {
  verdict: string;
  overall_score: number;
  limits: string[];
}

/** The engine's verdict for a product when the buyer keeps only these needs. */
export function verdictFor(product: number, kept: readonly number[]): WhatIf {
  const all = raw.what_if[product] as Record<string, WhatIf>;
  return all[[...kept].sort((a, b) => a - b).join(",")]!;
}
