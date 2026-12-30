import { Link } from "@tanstack/react-router";
import { History, LogOut, Search, Settings, Trophy } from "lucide-react";
import { type ReactNode, useState } from "react";
import { signOut, useAuth } from "@/lib/auth";
import { Empty, Notice } from "@/components/primitives";

const LINKS = [
  { to: "/workspace", label: "Check", Icon: Search },
  { to: "/history", label: "History", Icon: History },
  { to: "/leaderboard", label: "Leaderboard", Icon: Trophy },
  { to: "/settings", label: "Settings", Icon: Settings },
] as const;

function Account() {
  const { status, profile } = useAuth();
  const [error, setError] = useState(false);
  if (status === "loading") return null;
  if (status === "unauthenticated")
    return (
      <Link to="/auth" className="btn">
        Sign in
      </Link>
    );
  return (
    <>
      <span className="who">
        {error
          ? "Sign-out failed"
          : profile?.isAnonymous
            ? "Guest"
            : (profile?.fullName ?? profile?.email ?? "Signed in")}
      </span>
      <button
        type="button"
        className="btn icon quiet"
        aria-label="Sign out"
        title="Sign out"
        onClick={() => {
          setError(false);
          signOut().catch((reason: unknown) => {
            console.error("Sign-out failed.", reason);
            setError(true);
          });
        }}
      >
        <LogOut />
      </button>
    </>
  );
}

export function TopBar({ nav = true }: { nav?: boolean }) {
  return (
    <header className="topbar">
      <div className="wrap">
        <Link to="/" className="brand" aria-label="ANSME home">
          <img src="/media/mark.webp" alt="" />
          ANSME
        </Link>
        {nav && (
          <nav className="nav" aria-label="Main">
            {LINKS.map(({ to, label, Icon }) => (
              <Link key={to} to={to} activeProps={{ "aria-current": "page" }}>
                <Icon aria-hidden="true" />
                {label}
              </Link>
            ))}
          </nav>
        )}
        <div className="end">
          <Account />
        </div>
      </div>
    </header>
  );
}

/** `bar={false}` is for a page that places the top bar itself. */
export function Shell({
  children,
  nav = true,
  bar = true,
}: {
  children: ReactNode;
  nav?: boolean;
  bar?: boolean;
}) {
  return (
    <div className={nav ? "has-nav" : undefined}>
      {bar && <TopBar nav={nav} />}
      <main>{children}</main>
      <footer className="foot">
        <div className="wrap">
          <span>Verdicts are guidance. Check the seller's current terms before you buy.</span>
          <Link to="/settings" search={{ tab: "privacy" }}>
            Privacy and terms
          </Link>
        </div>
      </footer>
    </div>
  );
}

/** A page that needs a session. The backend checks every request again. */
export function AccountPage({ children }: { children: ReactNode }) {
  const { status, error } = useAuth();
  return (
    <Shell>
      <div className="wrap page">
        {status === "authenticated" ? (
          children
        ) : status === "loading" ? (
          <p role="status" className="sub">
            Checking your sign-in…
          </p>
        ) : (
          <Empty title="Sign in to continue">
            <p className="sub">
              Your analyses are tied to an account. You can also continue as a guest, without an
              email address.
            </p>
            {error && <Notice tone="bad">{error.message}</Notice>}
            <Link to="/auth" className="btn primary">
              Sign in or continue as guest
            </Link>
          </Empty>
        )}
      </div>
    </Shell>
  );
}
