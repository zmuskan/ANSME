import { createFileRoute } from "@tanstack/react-router";
import { pageMeta } from "@/lib/page-meta";
import { LeaderboardScreen } from "@/screens/leaderboard";

export const Route = createFileRoute("/leaderboard")({
  head: () =>
    pageMeta("Leaderboard | ANSME", "The highest and lowest scores that people chose to share."),
  component: LeaderboardScreen,
});
