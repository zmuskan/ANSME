import { createFileRoute } from "@tanstack/react-router";
import { pageMeta } from "@/lib/page-meta";
import { ResultScreen } from "@/screens/result";

export const Route = createFileRoute("/result")({
  validateSearch: (search: Record<string, unknown>): { product?: number } => {
    const index = Number(search["product"]);
    return Number.isInteger(index) && index > 0 ? { product: index } : {};
  },
  head: () => pageMeta("Verdict | ANSME", "A purchase verdict with the evidence behind it."),
  component: ResultRoute,
});

function ResultRoute() {
  return <ResultScreen index={Route.useSearch().product ?? 0} />;
}
