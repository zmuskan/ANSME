import { createFileRoute } from "@tanstack/react-router";
import { pageMeta } from "@/lib/page-meta";
import { ComparisonScreen } from "@/screens/comparison";

export const Route = createFileRoute("/comparison")({
  head: () => pageMeta("Comparison | ANSME", "Which product fits you better, and why."),
  component: ComparisonScreen,
});
