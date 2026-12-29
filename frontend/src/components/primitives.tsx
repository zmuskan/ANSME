import {
  Ban,
  Check,
  CircleAlert,
  CircleCheck,
  CircleHelp,
  Info,
  TriangleAlert,
  X,
} from "lucide-react";
import type { ReactNode } from "react";
import type { SuccessfulProduct } from "@/lib/api";
import { type CellStatus, type ConfidenceLevel, verdictKind } from "@/lib/decision-view";

const VERDICTS = {
  worth: { label: "Worth it", Icon: CircleCheck },
  consider: { label: "Consider", Icon: CircleAlert },
  skip: { label: "Skip", Icon: Ban },
} as const;

export function Verdict({ verdict }: { verdict: string }) {
  const kind = verdictKind(verdict);
  const { label, Icon } = VERDICTS[kind];
  return (
    <span className={`verdict ${kind}`}>
      <Icon aria-hidden="true" />
      {label}
    </span>
  );
}

const STATUSES = {
  met: { label: "Met", Icon: Check },
  not_met: { label: "Not met", Icon: X },
  unknown: { label: "Unverified", Icon: CircleHelp },
} as const;

export function Status({ status }: { status: CellStatus }) {
  const { label, Icon } = STATUSES[status];
  return (
    <span className={`status ${status}`}>
      <Icon aria-hidden="true" />
      {label}
    </span>
  );
}

/**
 * Where a score sits on the verdict scale. `before` is the score without the
 * limits that lowered it, drawn as a second, struck-through mark.
 */
export function ScoreScale({
  score,
  verdict,
  before = null,
  compact = false,
}: {
  score: number;
  verdict: string;
  before?: number | null;
  compact?: boolean;
}) {
  const kind = verdictKind(verdict);
  const place = (value: number) => `${Math.max(1, Math.min(99, value * 10))}%`;
  const label = `Score ${score.toFixed(1)} out of 10${before === null ? "" : `, limited from ${before.toFixed(1)}`}`;
  return (
    <div className={`scale${compact ? " compact" : ""}`} role="img" aria-label={label}>
      <div className="track">
        {(["skip", "consider", "worth"] as const).map((zone) => (
          <span key={zone} className={`zone ${zone}${zone === kind ? " on" : ""}`} />
        ))}
        {before !== null && (
          <span className="mark before" style={{ left: place(before) }}>
            <b>{before.toFixed(1)}</b>
          </span>
        )}
        <span className="mark" style={{ left: place(score) }}>
          <b>{score.toFixed(1)}</b>
        </span>
      </div>
      <div className="legend" aria-hidden="true">
        <span className={kind === "skip" ? "on" : ""}>Skip</span>
        <span className={kind === "consider" ? "on" : ""}>Consider</span>
        <span className={kind === "worth" ? "on" : ""}>Worth it</span>
      </div>
    </div>
  );
}

const CONFIDENCE = {
  high: "High confidence",
  medium: "Medium confidence",
  low: "Low confidence",
} as const;

export function confidenceLabel(level: ConfidenceLevel): string {
  return CONFIDENCE[level];
}

export function Section({
  title,
  sub,
  children,
  id,
}: {
  title: string;
  sub?: ReactNode;
  children: ReactNode;
  id?: string;
}) {
  return (
    <section className="section" aria-label={title} id={id}>
      <h2>{title}</h2>
      {sub && <p className="sub">{sub}</p>}
      {children}
    </section>
  );
}

export function Notice({
  tone = "info",
  children,
}: {
  tone?: "info" | "warn" | "bad";
  children: ReactNode;
}) {
  const Icon = tone === "info" ? Info : TriangleAlert;
  return (
    <div className={`notice ${tone}`} role={tone === "bad" ? "alert" : "status"}>
      <Icon aria-hidden="true" />
      <div>{children}</div>
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <h2>{title}</h2>
      {children}
    </div>
  );
}

/** Text taken word for word from the listing, with where it was found. */
export function Quote({ text, source }: { text: string; source: string }) {
  return (
    <p>
      <q className="quote">{text}</q>
      <span className="src">{source}</span>
    </p>
  );
}

export function ProductShot({ product }: { product: SuccessfulProduct }) {
  if (!product.image_url) return <div className="shot none">No image on the listing</div>;
  const render = product.image_url.startsWith("/media/");
  return (
    <div className={`shot${render ? " render" : ""}`}>
      <img
        src={product.image_url}
        alt={product.title}
        referrerPolicy="no-referrer"
        loading="lazy"
      />
    </div>
  );
}

export function Letter({ index }: { index: number }) {
  return (
    <span className={`letter product-${index}`} aria-hidden="true">
      {"ABC"[index] ?? index + 1}
    </span>
  );
}
