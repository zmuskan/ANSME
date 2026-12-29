import { createFileRoute } from "@tanstack/react-router";
import { pageMeta } from "@/lib/page-meta";
import { SettingsScreen } from "@/screens/settings";

export const Route = createFileRoute("/settings")({
  validateSearch: (search: Record<string, unknown>): { tab?: "privacy" } =>
    search["tab"] === "privacy" ? { tab: "privacy" } : {},
  head: () => pageMeta("Settings | ANSME", "Your preferences, data and privacy."),
  component: SettingsRoute,
});

function SettingsRoute() {
  return <SettingsScreen tab={Route.useSearch().tab ?? "settings"} />;
}
