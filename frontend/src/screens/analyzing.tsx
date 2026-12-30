import { Link, useNavigate } from "@tanstack/react-router";
import { Check, Circle, LoaderCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { Notice } from "@/components/primitives";
import { AccountPage } from "@/components/shell";
import { useAnsme } from "@/lib/app-state";
import { hostOf } from "@/lib/format";

type StepState = "waiting" | "now" | "done";
const ICONS = { waiting: Circle, now: LoaderCircle, done: Check };

function Step({
  state,
  title,
  detail,
  time,
}: {
  state: StepState;
  title: string;
  detail: string;
  time?: string | undefined;
}) {
  const Icon = ICONS[state];
  return (
    <li data-state={state}>
      <Icon aria-hidden="true" />
      <div>
        <strong>{title}</strong>
        <p>{detail}</p>
      </div>
      {time && <time>{time}</time>}
    </li>
  );
}

/**
 * Progress of the running analysis. The backend answers once per request, so
 * this shows the two steps the browser really observes and the time passed.
 */
export function AnalyzingScreen() {
  const navigate = useNavigate();
  const { job, request, outcome, runAnalysis } = useAnsme();
  const [now, setNow] = useState(() => Date.now());
  const running = job?.stage === "reading" || job?.stage === "comparing";

  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1_000);
    return () => window.clearInterval(timer);
  }, [running]);

  useEffect(() => {
    // Opened directly, or reloaded: there is no running analysis to show.
    if (!job && !outcome) void navigate({ to: "/workspace", replace: true });
  }, [job, outcome, navigate]);

  if (job?.stage === "failed")
    return (
      <AccountPage>
        <div className="page-head">
          <h1>That didn't work</h1>
        </div>
        <div className="stack" style={{ maxWidth: "44rem", gap: "1.5rem" }}>
          <Notice tone="bad">
            <p>{job.message}</p>
            {job.failed.length > 0 && (
              <ul>
                {job.failed.map((failure) => (
                  <li key={failure.url}>
                    <strong>{hostOf(failure.url)}:</strong> {failure.error}
                  </li>
                ))}
              </ul>
            )}
          </Notice>
          <div className="btn-row">
            <Link to="/workspace" className="btn primary">
              Edit the request
            </Link>
            <button
              type="button"
              className="btn"
              onClick={() =>
                void runAnalysis(request).then((to) => {
                  if (to) void navigate({ to, replace: true });
                })
              }
            >
              Try again
            </button>
          </div>
        </div>
      </AccountPage>
    );

  const seconds = running ? Math.max(0, Math.round((now - job.startedAt) / 1_000)) : 0;
  const count = request.urls.length;
  const comparing = job?.stage === "comparing";
  return (
    <AccountPage>
      <div className="page-head">
        <div>
          <h1>{comparing ? "Comparing them" : `Reading the ${count > 1 ? "pages" : "page"}`}</h1>
          <p>Most pages take a few seconds. A slow shop can take up to half a minute.</p>
        </div>
      </div>
      <ol className="steps" aria-live="polite">
        <Step
          state={comparing ? "done" : "now"}
          title={count > 1 ? `Read and check ${count} listings` : "Read and check the listing"}
          detail={request.urls.map(hostOf).join(", ")}
          time={comparing ? undefined : `${seconds} s`}
        />
        {count > 1 && (
          <Step
            state={comparing ? "now" : "waiting"}
            title="Compare them head to head"
            detail={
              comparing
                ? `${job.done} of ${job.total} ${job.total === 1 ? "pair" : "pairs"} compared`
                : "Starts when every listing has been read"
            }
            time={comparing ? `${seconds} s` : undefined}
          />
        )}
      </ol>
    </AccountPage>
  );
}
