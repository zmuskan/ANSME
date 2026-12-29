import { Link, useNavigate } from "@tanstack/react-router";
import { Download, Trash2 } from "lucide-react";
import { lazy, Suspense, useEffect, useState } from "react";
import { Empty, Notice, Section, Verdict } from "@/components/primitives";
import { AccountPage } from "@/components/shell";
import {
  type AnalyticsSummary,
  deleteHistoryItem,
  getAllHistory,
  getAnalytics,
  getHistoryItem,
  type HistoryRecord,
} from "@/lib/api";
import { outcomeFromHistory, useAnsme } from "@/lib/app-state";
import { downloadFile, formatPrice, hostOf } from "@/lib/format";

const TrendChart = lazy(() => import("@/components/charts"));

const day = (value: string) =>
  new Date(value).toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });

function csvCell(value: string): string {
  // A leading =, +, - or @ would run as a formula in a spreadsheet.
  const safe = /^[=+\-@\t\r]/.test(value) ? `'${value}` : value;
  return `"${safe.replaceAll('"', '""')}"`;
}

function exportCsv(records: HistoryRecord[]) {
  const rows = [
    ["title", "url", "price", "currency", "score", "verdict", "date"],
    ...records.map((item) => [
      item.title ?? "",
      item.url,
      item.price === null ? "" : String(item.price),
      item.price_currency ?? "",
      item.overall_score.toFixed(1),
      item.verdict,
      item.created_at,
    ]),
  ];
  downloadFile(
    rows.map((row) => row.map(csvCell).join(",")).join("\r\n"),
    "text/csv;charset=utf-8",
    "ansme-history.csv",
  );
}

function Overview() {
  const [days, setDays] = useState<number | undefined>(30);
  const [data, setData] = useState<AnalyticsSummary | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getAnalytics(days)
      .then((next) => {
        if (cancelled) return;
        setData(next);
        setFailed(false);
      })
      .catch((error: unknown) => {
        console.error(error);
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [days]);

  const verdicts = data
    ? ([
        ["WORTH IT", data.worth_it_count, "var(--good)"],
        ["CONSIDER", data.consider_count, "var(--warn)"],
        ["SKIP", data.skip_count, "var(--bad)"],
      ] as const)
    : [];
  return (
    <Section title="Overview">
      <label className="field" style={{ maxWidth: "12rem" }}>
        <span>Period</span>
        <select
          className="input"
          value={days ?? "all"}
          onChange={(event) =>
            setDays(event.target.value === "all" ? undefined : Number(event.target.value))
          }
        >
          <option value={7}>Last 7 days</option>
          <option value={30}>Last 30 days</option>
          <option value={90}>Last 90 days</option>
          <option value="all">All time</option>
        </select>
      </label>
      {failed && <Notice tone="warn">The overview could not be loaded.</Notice>}
      {data && data.total_analyses === 0 && <p className="sub">No checks in this period.</p>}
      {data && data.total_analyses > 0 && (
        <>
          <dl className="stats">
            <div>
              <dt>Products checked</dt>
              <dd>{data.total_analyses}</dd>
            </div>
            <div>
              <dt>Average score</dt>
              <dd>{Number(data.avg_score).toFixed(1)}</dd>
            </div>
            {data.most_analyzed_category && (
              <div>
                <dt>Most checked category</dt>
                <dd>{data.most_analyzed_category.category}</dd>
              </div>
            )}
          </dl>
          <div>
            <div className="split" aria-hidden="true">
              {verdicts.map(
                ([verdict, count, color]) =>
                  count > 0 && <i key={verdict} style={{ flex: count, background: color }} />,
              )}
            </div>
            <ul className="split-key">
              {verdicts.map(([verdict, count]) => (
                <li key={verdict}>
                  <Verdict verdict={verdict} /> {count}
                </li>
              ))}
            </ul>
          </div>
          {data.history.length > 1 && (
            <div>
              <h3>Average score by day</h3>
              <Suspense fallback={<div className="chart" />}>
                <TrendChart
                  name="Average score"
                  domain={[0, 10]}
                  format={(value) => value.toFixed(1)}
                  data={data.history.map((item) => ({ label: item.date, value: item.score }))}
                />
              </Suspense>
            </div>
          )}
          {data.top_sources.length > 0 && (
            <p className="hint">
              Shops: {data.top_sources.map((s) => `${s.domain} (${s.count})`).join(", ")}
            </p>
          )}
        </>
      )}
    </Section>
  );
}

function HistoryList() {
  const navigate = useNavigate();
  const { setOutcome } = useAnsme();
  const [records, setRecords] = useState<HistoryRecord[] | null>(null);
  const [search, setSearch] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    getAllHistory()
      .then((next) => {
        if (!cancelled) setRecords(next);
      })
      .catch((reason: unknown) => {
        console.error(reason);
        if (!cancelled) setError("Your history could not be loaded. Reload the page to try again.");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function open(id: number) {
    setError(null);
    try {
      setOutcome(outcomeFromHistory(await getHistoryItem(id)));
      await navigate({ to: "/result" });
    } catch (reason) {
      console.error(reason);
      setError("That decision could not be opened. Please try again.");
    }
  }

  async function remove(id: number) {
    setConfirming(null);
    setError(null);
    try {
      await deleteHistoryItem(id);
      setRecords((current) => current?.filter((item) => item.id !== id) ?? null);
    } catch (reason) {
      console.error(reason);
      setError("That decision could not be deleted. Please try again.");
    }
  }

  const query = search.trim().toLowerCase();
  const shown = (records ?? []).filter((item) =>
    [item.title ?? "", item.url, item.verdict].some((text) => text.toLowerCase().includes(query)),
  );
  return (
    <>
      <div className="page-head">
        <h1>Your past decisions</h1>
        {records && records.length > 0 && (
          <button type="button" className="btn" onClick={() => exportCsv(records)}>
            <Download /> Export as CSV
          </button>
        )}
      </div>
      {error && <Notice tone="bad">{error}</Notice>}
      {!records && !error && (
        <p className="sub" role="status">
          Loading your history…
        </p>
      )}
      {records?.length === 0 && (
        <Empty title="Nothing here yet">
          <p className="sub">Products you check are listed here, with the evidence behind them.</p>
          <Link to="/workspace" className="btn primary">
            Check a product
          </Link>
        </Empty>
      )}
      {records && records.length > 0 && (
        <>
          <section className="section" aria-label="Decisions">
            <input
              className="input"
              type="search"
              style={{ maxWidth: "24rem" }}
              value={search}
              placeholder="Search by product, shop or verdict"
              aria-label="Search your decisions"
              onChange={(event) => setSearch(event.target.value)}
            />
            {shown.length ? (
              <ul className="rows">
                {shown.map((item) => (
                  <li key={item.id}>
                    <div className="name">
                      <button type="button" className="link" onClick={() => void open(item.id)}>
                        {item.title ?? item.url}
                      </button>
                      <small>
                        {hostOf(item.url)} · {day(item.created_at)} ·{" "}
                        {formatPrice(item.price, item.price_currency)}
                      </small>
                    </div>
                    <div className="score">
                      <Verdict verdict={item.verdict} />
                      <small>{item.overall_score.toFixed(1)} of 10</small>
                    </div>
                    <div className="actions">
                      {confirming === item.id ? (
                        <div className="btn-row">
                          <button
                            type="button"
                            className="btn danger"
                            autoFocus
                            onClick={() => void remove(item.id)}
                          >
                            Delete
                          </button>
                          <button type="button" className="btn" onClick={() => setConfirming(null)}>
                            Keep
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          className="btn icon quiet"
                          aria-label={`Delete ${item.title ?? item.url}`}
                          onClick={() => setConfirming(item.id)}
                        >
                          <Trash2 />
                        </button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="sub">Nothing matches “{search}”.</p>
            )}
          </section>
          <Overview />
        </>
      )}
    </>
  );
}

export function HistoryScreen() {
  return (
    <AccountPage>
      <HistoryList />
    </AccountPage>
  );
}
