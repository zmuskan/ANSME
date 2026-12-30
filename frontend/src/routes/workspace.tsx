import { createFileRoute } from "@tanstack/react-router";
import { pageMeta } from "@/lib/page-meta";
import { WorkspaceScreen } from "@/screens/workspace";

export const Route = createFileRoute("/workspace")({
  head: () =>
    pageMeta("Check a product | ANSME", "Say what you need and check up to three products."),
  component: WorkspaceScreen,
});
