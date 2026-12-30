import { createFileRoute } from "@tanstack/react-router";
import { pageMeta } from "@/lib/page-meta";
import { HistoryScreen } from "@/screens/history";

export const Route = createFileRoute("/history")({
  head: () => pageMeta("History | ANSME", "Your past decisions and the evidence behind them."),
  component: HistoryScreen,
});
