import type { ProductComparison, SuccessfulProduct } from "@/lib/api";
import type { Outcome } from "@/lib/app-state";
import raw from "./sample-decision.json";

/**
 * The worked example. The listings are fictional; the decision is unedited
 * engine output, written by `python -m eval.export_examples` in the backend.
 * Only the images are added here: renders of our own 3D model.
 */
const IMAGES = ["/media/headphones-graphite.webp", "/media/headphones-pale.webp"];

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
