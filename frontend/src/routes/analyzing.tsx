import { createFileRoute } from "@tanstack/react-router";
import { pageMeta } from "@/lib/page-meta";
import { AnalyzingScreen } from "@/screens/analyzing";

export const Route = createFileRoute("/analyzing")({
  head: () => pageMeta("Reading the page | ANSME", "ANSME is reading the product pages."),
  component: AnalyzingScreen,
});
