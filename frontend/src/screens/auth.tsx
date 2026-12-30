import { useNavigate } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { Notice } from "@/components/primitives";
import { Shell } from "@/components/shell";
import { signInAsGuest, signInWithGoogle, useAuth } from "@/lib/auth";

export function AuthScreen() {
  const navigate = useNavigate();
  const { status, error: authError } = useAuth();
  const [method, setMethod] = useState<"google" | "guest" | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (status === "authenticated") void navigate({ to: "/workspace", replace: true });
  }, [navigate, status]);

  async function signIn(next: "google" | "guest") {
    setMethod(next);
    setError(null);
    try {
      if (next === "google") {
        await signInWithGoogle();
      } else {
        await signInAsGuest();
        await navigate({ to: "/workspace" });
      }
    } catch (reason) {
      console.error(reason);
      setError(reason instanceof Error ? reason.message : "Sign-in failed. Please try again.");
      setMethod(null);
    }
  }

  const message = error ?? authError?.message;
  return (
    <Shell nav={false}>
      <div className="signin">
        <div className="form">
          <h1>Sign in to ANSME</h1>
          <p className="sub" style={{ marginBottom: "1rem" }}>
            An account keeps your past decisions. A guest session works the same way, but only in
            this browser.
          </p>
          <button
            type="button"
            className="btn primary"
            disabled={method !== null}
            onClick={() => void signIn("google")}
          >
            {method === "google" ? "Opening Google…" : "Continue with Google"}
          </button>
          <button
            type="button"
            className="btn"
            disabled={method !== null}
            onClick={() => void signIn("guest")}
          >
            {method === "guest" ? "Starting a guest session…" : "Continue as guest"}
          </button>
          {message && <Notice tone="bad">{message}</Notice>}
        </div>
        <div className="scene">
          <img src="/media/lamp-marlo.webp" width={960} height={960} alt="" />
        </div>
      </div>
    </Shell>
  );
}
