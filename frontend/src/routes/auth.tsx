import { createFileRoute } from "@tanstack/react-router";
import { pageMeta } from "@/lib/page-meta";
import { AuthScreen } from "@/screens/auth";

export const Route = createFileRoute("/auth")({
  head: () => pageMeta("Sign in | ANSME", "Sign in or continue as a guest."),
  component: AuthScreen,
});
