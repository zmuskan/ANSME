import { useEffect, useState } from "react";
import { Empty, Notice, Verdict } from "@/components/primitives";
import { Shell } from "@/components/shell";
import { getLeaderboard, type LeaderboardItem } from "@/lib/api";
import { hostOf, safeHref } from "@/lib/format";

function Entries({ title, entries }: { title: string; entries: LeaderboardItem[] }) {
  return (
    <section aria-label={title}>
      <h2 style={{ fontSize: "1.25rem", marginBottom: ".75rem" }}>{title}</h2>
      <ol className="rows">
        {entries.map((item, index) => {
          const href = safeHref(item.url);
          return (
            <li key={`${item.title}-${index}`}>
              <div className="name">
                {href ? (
                  <a href={href} target="_blank" rel="noopener noreferrer">
                    {item.title}
                  </a>
                ) : (
                  <span>{item.title}</span>
                )}
                <small>
                  {item.category}
                  {href && ` · ${hostOf(href)}`}
                </small>
              </div>
              <div className="score">
                <Verdict verdict={item.verdict} />
                <small>{item.overall_score.toFixed(1)} of 10</small>
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

export function LeaderboardScreen() {
  const [data, setData] = useState<{
    highest: LeaderboardItem[];
    lowest: LeaderboardItem[];
  } | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getLeaderboard()
      .then((next) => {
        if (!cancelled) setData(next);
      })
      .catch((error: unknown) => {
        console.error(error);
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <Shell>
      <div className="wrap page">
        <div className="page-head">
          <div>
            <h1>Community leaderboard</h1>
            <p>
              Products from people who chose to share their checks. A score reflects that person's
              budget and requirements, so yours may differ.
            </p>
          </div>
        </div>
        {failed && (
          <Notice tone="bad">The leaderboard could not be loaded. Reload to try again.</Notice>
        )}
        {!data && !failed && (
          <p className="sub" role="status">
            Loading the leaderboard…
          </p>
        )}
        {data && data.highest.length === 0 && (
          <Empty title="No shared checks yet">
            <p className="sub">You can share yours in Settings. Sharing is off by default.</p>
          </Empty>
        )}
        {data && data.highest.length > 0 && (
          <div className="two">
            <Entries title="Highest scores" entries={data.highest} />
            <Entries title="Lowest scores" entries={data.lowest} />
          </div>
        )}
      </div>
    </Shell>
  );
}
