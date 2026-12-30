import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  Outlet,
  Link,
  createRootRouteWithContext,
  HeadContent,
  Scripts,
} from "@tanstack/react-router";
import { lazy, type ReactNode } from "react";

import appCss from "../styles.css?url";
import { Empty } from "../components/primitives";
import { Shell } from "../components/shell";
import { AppProvider } from "../lib/app-state";

const LazyErrorComponent = lazy(() => import("../lib/root-error"));

function NotFoundComponent() {
  return (
    <Shell nav={false}>
      <div className="wrap page">
        <Empty title="There's no page here">
          <p className="sub">The link may be old, or the address may have a typo.</p>
          <Link to="/" className="btn primary">
            Go to the start page
          </Link>
        </Empty>
      </div>
    </Shell>
  );
}

/** Runs before the first paint, so a light theme does not flash dark. */
const THEME_SCRIPT = `try{var t=(JSON.parse(localStorage.getItem("ansme.settings"))||{}).theme;if(t==="light"||(t==="system"&&!matchMedia("(prefers-color-scheme: dark)").matches))document.documentElement.className="light"}catch(e){}`;

export const Route = createRootRouteWithContext<{ queryClient: QueryClient }>()({
  head: () => ({
    meta: [
      { charSet: "utf-8" },
      { name: "viewport", content: "width=device-width, initial-scale=1" },
      { title: "ANSME" },
      {
        name: "description",
        content: "Check a product against what you need, with the evidence from its own page.",
      },
      { name: "author", content: "ANSME" },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
    links: [
      {
        rel: "stylesheet",
        href: appCss,
      },
      { rel: "icon", href: "/favicon.ico", type: "image/x-icon" },
    ],
  }),
  shellComponent: RootShell,
  component: RootComponent,
  notFoundComponent: NotFoundComponent,
  errorComponent: LazyErrorComponent,
});

function RootShell({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className="dark" suppressHydrationWarning>
      <head>
        <HeadContent />
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body>
        {children}
        <Scripts />
      </body>
    </html>
  );
}

function RootComponent() {
  const { queryClient } = Route.useRouteContext();

  return (
    <QueryClientProvider client={queryClient}>
      <AppProvider>
        <Outlet />
      </AppProvider>
    </QueryClientProvider>
  );
}
