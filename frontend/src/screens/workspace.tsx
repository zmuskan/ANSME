import { useNavigate } from "@tanstack/react-router";
import { Plus, X } from "lucide-react";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { Notice } from "@/components/primitives";
import { AccountPage } from "@/components/shell";
import { previewRequirements, type RequirementPreview } from "@/lib/api";
import { useAnsme } from "@/lib/app-state";
import type { Priority } from "@/lib/comparison-request";
import { parseBudget } from "@/lib/format";

const MAX_PRODUCTS = 3;
const MAX_REQUIREMENTS = 1000;
const CURRENCIES = [
  ["INR", "₹ INR"],
  ["USD", "$ USD"],
  ["GBP", "£ GBP"],
  ["EUR", "€ EUR"],
] as const;
const PRIORITIES: { value: Priority; label: string; note: string }[] = [
  { value: "balanced", label: "Balanced", note: "Standard weights for this kind of product" },
  { value: "value", label: "Price", note: "Price and budget fit count double" },
  { value: "quality", label: "Rating", note: "Rating and review count count double" },
  { value: "requirements", label: "Requirements", note: "Your list counts double" },
];

/** Shows how the backend reads the request, so a misread can be fixed first. */
function Reading({ text }: { text: string }) {
  const [items, setItems] = useState<RequirementPreview[] | null>(null);
  const [failed, setFailed] = useState(false);
  const trimmed = text.trim();

  useEffect(() => {
    if (!trimmed) {
      setItems(null);
      setFailed(false);
      return;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      previewRequirements(trimmed, controller.signal)
        .then((next) => {
          setItems(next);
          setFailed(false);
        })
        .catch((error: unknown) => {
          if (controller.signal.aborted) return;
          console.warn("The requirement preview is unavailable.", error);
          setFailed(true);
        });
    }, 600);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [trimmed]);

  if (!trimmed)
    return (
      <p className="hint">
        Say it in your own words. Use “ideally” for anything you could live without, and “no” for
        things to avoid.
      </p>
    );
  if (failed)
    return (
      <p className="hint">
        The preview isn't available right now. Your requirements will still be checked.
      </p>
    );
  if (!items) return <p className="hint">Reading your list…</p>;
  if (!items.length) return <p className="hint">Nothing to check was found in this text yet.</p>;
  return (
    <div aria-live="polite">
      <p className="hint">ANSME will check these separately:</p>
      <ul className="bullets">
        {items.map((item, index) => (
          <li key={`${item.label}-${index}`}>
            {item.label}{" "}
            {item.priority === "preferred" && <span className="tag">nice to have</span>}{" "}
            {item.avoid && <span className="tag">to avoid</span>}
            {!item.checkable && (
              <p className="hint">{item.note ?? "A listing can't settle this one."}</p>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

function RequestForm() {
  const navigate = useNavigate();
  const { request, setRequest, runAnalysis } = useAnsme();
  const [urls, setUrls] = useState<string[]>(request.urls.length ? request.urls : [""]);
  const [error, setError] = useState<string | null>(null);
  const lastInput = useRef<HTMLInputElement>(null);
  const comparing = urls.filter((url) => url.trim()).length > 1;

  function submit(event: FormEvent) {
    event.preventDefault();
    const cleaned = urls.map((url) => url.trim()).filter(Boolean);
    if (new Set(cleaned).size !== cleaned.length) {
      setError("The same link is listed twice. Remove one of them.");
      return;
    }
    try {
      parseBudget(request.budget);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Check the budget.");
      return;
    }
    setError(null);
    void runAnalysis({ ...request, urls: cleaned }).then((to) => {
      if (to) void navigate({ to, replace: true });
    });
    void navigate({ to: "/analyzing" });
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>What are you thinking of buying?</h1>
          <p>Add one product for a verdict, or up to three to compare them.</p>
        </div>
      </div>
      <form className="workspace" onSubmit={submit}>
        <fieldset className="field">
          <legend>Product pages</legend>
          <div className="stack">
            {urls.map((url, index) => (
              <div key={index} style={{ display: "flex", gap: ".5rem" }}>
                <input
                  ref={index === urls.length - 1 ? lastInput : undefined}
                  className="input"
                  type="url"
                  inputMode="url"
                  required
                  value={url}
                  placeholder="https://"
                  aria-label={`Link to product ${index + 1}`}
                  onChange={(event) =>
                    setUrls(urls.map((item, i) => (i === index ? event.target.value : item)))
                  }
                />
                {urls.length > 1 && (
                  <button
                    type="button"
                    className="btn icon quiet"
                    aria-label={`Remove product ${index + 1}`}
                    onClick={() => setUrls(urls.filter((_, i) => i !== index))}
                  >
                    <X />
                  </button>
                )}
              </div>
            ))}
            {urls.length < MAX_PRODUCTS && (
              <div>
                <button
                  type="button"
                  className="btn"
                  onClick={() => {
                    setUrls([...urls, ""]);
                    requestAnimationFrame(() => lastInput.current?.focus());
                  }}
                >
                  <Plus /> Add a product to compare
                </button>
              </div>
            )}
          </div>
        </fieldset>

        <div className="asking">
          <div className="field">
            <label htmlFor="requirements">What does it need to do?</label>
            <textarea
              id="requirements"
              className="input"
              maxLength={MAX_REQUIREMENTS}
              value={request.requirements}
              placeholder="At least 30 hours of battery, under 300 g, no leather, ideally foldable"
              onChange={(event) => setRequest({ ...request, requirements: event.target.value })}
            />
          </div>
          <div className="reading">
            <Reading text={request.requirements} />
          </div>
        </div>

        <div className="field">
          <label htmlFor="budget">Most you want to pay</label>
          <div style={{ display: "flex", gap: ".5rem", maxWidth: "22rem" }}>
            <input
              id="budget"
              className="input"
              inputMode="decimal"
              value={request.budget}
              placeholder="Optional"
              onChange={(event) => setRequest({ ...request, budget: event.target.value })}
            />
            <select
              className="input"
              style={{ width: "7.5rem" }}
              aria-label="Currency"
              value={request.budgetCurrency}
              onChange={(event) => setRequest({ ...request, budgetCurrency: event.target.value })}
            >
              {CURRENCIES.map(([code, label]) => (
                <option key={code} value={code}>
                  {label}
                </option>
              ))}
            </select>
          </div>
          <p className="hint">The budget is only applied to prices in the same currency.</p>
        </div>

        {comparing && (
          <fieldset className="field">
            <legend>What should decide a close call?</legend>
            <div className="choices">
              {PRIORITIES.map((priority) => (
                <label key={priority.value}>
                  <input
                    type="radio"
                    name="priority"
                    value={priority.value}
                    checked={request.priority === priority.value}
                    onChange={() => setRequest({ ...request, priority: priority.value })}
                  />
                  <strong>{priority.label}</strong>
                  <small>{priority.note}</small>
                </label>
              ))}
            </div>
          </fieldset>
        )}

        {error && <Notice tone="bad">{error}</Notice>}
        <div>
          <button type="submit" className="btn primary">
            {comparing ? "Compare these products" : "Check this product"}
          </button>
        </div>
      </form>
    </>
  );
}

export function WorkspaceScreen() {
  return (
    <AccountPage>
      <RequestForm />
    </AccountPage>
  );
}
