import { createFileRoute } from "@tanstack/react-router";
import { pageMeta } from "@/lib/page-meta";
import { LandingScreen } from "@/screens/landing";

export const Route = createFileRoute("/")({
  head: () =>
    pageMeta(
      "ANSME: don't buy dumb stuff",
      "Check a product against what you need, with the evidence from its own page.",
    ),
  component: LandingScreen,
});
