import {
  createContext,
  type Dispatch,
  type ReactNode,
  type SetStateAction,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  analyzeProduct,
  compareProducts,
  type FailedProduct,
  type HistoryAnalysis,
  type ProductComparison,
  type SuccessfulProduct,
} from "@/lib/api";
import type { Priority } from "@/lib/comparison-request";
import { parseBudget } from "@/lib/format";
import { requirementFieldsFromHistory } from "@/lib/requirement-results";

export interface AnalysisRequest {
  urls: string[];
  budget: string;
  budgetCurrency: string;
  requirements: string;
  priority: Priority;
}

export interface Pair {
  productAIndex: number;
  productBIndex: number;
  result: ProductComparison;
}

export interface Outcome {
  request: AnalysisRequest;
  products: SuccessfulProduct[];
  failed: FailedProduct[];
  pairs: Pair[];
  comparisonError?: string;
  /** Where it came from. Saved analyses hold less detail than live ones. */
  origin: "live" | "saved" | "sample";
}

/** Only steps the browser can observe. The backend reports no finer progress. */
export type Job =
  | { stage: "reading"; startedAt: number }
  | { stage: "comparing"; startedAt: number; done: number; total: number }
  | { stage: "failed"; message: string; failed: FailedProduct[] };

export interface UserSettings {
  saveHistory: boolean;
  shareToLeaderboard: boolean;
  theme: "system" | "dark" | "light";
}

interface AppState {
  request: AnalysisRequest;
  setRequest: Dispatch<SetStateAction<AnalysisRequest>>;
  /** Fills the form and keeps it through a sign-in redirect. */
  startDraft: (urls: string[], requirements: string) => void;
  outcome: Outcome | null;
  setOutcome: (outcome: Outcome | null) => void;
  job: Job | null;
  /** Resolves to the route that shows the result, or null when it failed. */
  runAnalysis: (request: AnalysisRequest) => Promise<"/result" | "/comparison" | null>;
  settings: UserSettings;
  setSettings: Dispatch<SetStateAction<UserSettings>>;
}

export const EMPTY_REQUEST: AnalysisRequest = {
  urls: [],
  budget: "",
  budgetCurrency: "INR",
  requirements: "",
  priority: "balanced",
};
const DEFAULT_SETTINGS: UserSettings = {
  saveHistory: true,
  shareToLeaderboard: false,
  theme: "dark",
};
const OUTCOME_KEY = "ansme.outcome";
const SETTINGS_KEY = "ansme.settings";
const DRAFT_KEY = "ansme.draft";

const AppContext = createContext<AppState | undefined>(undefined);

function readStored<T>(storage: () => Storage, key: string): T | null {
  try {
    const raw = storage().getItem(key);
    return raw ? (JSON.parse(raw) as T) : null;
  } catch {
    return null;
  }
}

function readSettings(): UserSettings {
  const saved = readStored<Partial<UserSettings>>(() => window.localStorage, SETTINGS_KEY);
  const theme = saved?.theme;
  return {
    saveHistory: saved?.saveHistory !== false,
    shareToLeaderboard: saved?.shareToLeaderboard === true,
    theme: theme === "light" || theme === "system" ? theme : "dark",
  };
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [request, setRequest] = useState(EMPTY_REQUEST);
  const [outcome, setOutcomeState] = useState<Outcome | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [settings, setSettings] = useState(DEFAULT_SETTINGS);
  const [ready, setReady] = useState(false);
  const run = useRef(0);

  // Browser storage is read after hydration, so the server and the first
  // client render agree.
  useEffect(() => {
    setSettings(readSettings());
    const stored = readStored<Outcome>(() => window.sessionStorage, OUTCOME_KEY);
    if (stored?.products?.length) {
      setOutcomeState((current) => current ?? stored);
      if (stored.origin === "live") setRequest({ ...stored.request, urls: [] });
    }
    const draft = readStored<Partial<AnalysisRequest>>(() => window.sessionStorage, DRAFT_KEY);
    if (draft) setRequest((current) => ({ ...current, ...draft }));
    setReady(true);
  }, []);

  useEffect(() => {
    if (!ready) return;
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      const dark = settings.theme === "dark" || (settings.theme === "system" && media.matches);
      document.documentElement.classList.toggle("dark", dark);
      document.documentElement.classList.toggle("light", !dark);
    };
    apply();
    media.addEventListener("change", apply);
    try {
      window.localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
    } catch (error) {
      console.error("Unable to save settings.", error);
    }
    return () => media.removeEventListener("change", apply);
  }, [ready, settings]);

  // A reload keeps the open result for this tab only.
  const setOutcome = useCallback((next: Outcome | null) => {
    setOutcomeState(next);
    try {
      if (next) window.sessionStorage.setItem(OUTCOME_KEY, JSON.stringify(next));
      else window.sessionStorage.removeItem(OUTCOME_KEY);
    } catch (error) {
      console.error("Unable to keep this result for a reload.", error);
    }
  }, []);

  const startDraft = useCallback((urls: string[], requirements: string) => {
    setRequest((current) => ({ ...current, urls, requirements }));
    try {
      window.sessionStorage.setItem(DRAFT_KEY, JSON.stringify({ urls, requirements }));
    } catch (error) {
      console.error("Unable to keep the draft through sign-in.", error);
    }
  }, []);

  const saveHistory = settings.saveHistory;
  const runAnalysis = useCallback(
    async (next: AnalysisRequest) => {
      const id = ++run.current;
      const startedAt = Date.now();
      setRequest(next);
      try {
        window.sessionStorage.removeItem(DRAFT_KEY);
      } catch {
        // Storage is blocked, so there is no draft either.
      }
      setJob({ stage: "reading", startedAt });
      try {
        const budget = parseBudget(next.budget);
        const response = await analyzeProduct(
          next.urls,
          budget,
          next.requirements,
          saveHistory,
          next.budgetCurrency,
        );
        if (id !== run.current) return null;
        const products = response.products.filter((p) => p.status === "success");
        const failed = response.products.filter((p) => p.status === "error");
        if (!products.length) {
          setJob({
            stage: "failed",
            message: "None of the pages could be read, so there is nothing to judge.",
            failed,
          });
          return null;
        }

        const pairs: Pair[] = [];
        let comparisonError: string | undefined;
        const total = (products.length * (products.length - 1)) / 2;
        if (total) {
          setJob({ stage: "comparing", startedAt, done: 0, total });
          try {
            for (let a = 0; a < products.length; a++) {
              for (let b = a + 1; b < products.length; b++) {
                const result = await compareProducts(products[a]!, products[b]!, {
                  ...(budget !== undefined ? { budget } : {}),
                  budget_currency: next.budgetCurrency,
                  priority: next.priority,
                });
                if (id !== run.current) return null;
                pairs.push({ productAIndex: a, productBIndex: b, result });
                setJob({ stage: "comparing", startedAt, done: pairs.length, total });
              }
            }
          } catch (error) {
            console.error(error);
            comparisonError =
              "The head-to-head comparison failed, so no winner is named. Each product's own verdict is still valid.";
          }
        }
        if (id !== run.current) return null;
        setOutcome({
          request: next,
          products,
          failed,
          pairs,
          ...(comparisonError ? { comparisonError } : {}),
          origin: "live",
        });
        // The links are used up. The needs and budget often apply to the next check.
        setRequest({ ...next, urls: [] });
        setJob(null);
        return products.length > 1 ? "/comparison" : "/result";
      } catch (error) {
        console.error(error);
        if (id === run.current) {
          setJob({
            stage: "failed",
            message:
              error instanceof TypeError
                ? "The analysis service could not be reached. Check your connection and try again."
                : error instanceof Error
                  ? error.message
                  : "The analysis failed. Please try again.",
            failed: [],
          });
        }
        return null;
      }
    },
    [saveHistory, setOutcome],
  );

  const value = useMemo(
    () => ({
      request,
      setRequest,
      startDraft,
      outcome,
      setOutcome,
      job,
      runAnalysis,
      settings,
      setSettings,
    }),
    [request, startDraft, outcome, setOutcome, job, runAnalysis, settings],
  );
  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useAnsme(): AppState {
  const value = useContext(AppContext);
  if (!value) throw new Error("ANSME provider missing");
  return value;
}

/** A saved analysis in the shape of a live one. Fields that were never saved stay absent. */
export function outcomeFromHistory(saved: HistoryAnalysis): Outcome {
  return {
    request: EMPTY_REQUEST,
    failed: [],
    pairs: [],
    origin: "saved",
    products: [
      {
        status: "success",
        url: saved.url,
        title: saved.title ?? saved.url,
        brand: saved.brand,
        price: saved.price,
        price_raw: saved.price_raw ?? null,
        price_currency: saved.price_currency ?? null,
        rating: saved.rating,
        image_url: saved.image_url,
        description: saved.description,
        overall_score: saved.overall_score,
        verdict: saved.verdict,
        metrics: saved.metrics ?? {},
        score_breakdown: saved.score_breakdown ?? {},
        processing_time_ms: saved.processing_time_ms,
        sources_analyzed: saved.sources_analyzed ?? 0,
        evidence: saved.evidence ?? [],
        ...(saved.evidence_completeness
          ? { evidence_completeness: saved.evidence_completeness }
          : {}),
        category: saved.category,
        review_count: saved.review_count,
        price_history: saved.price_history,
        similar_products: saved.similar_products,
        ...(saved.ai_evidence ? { ai_evidence: saved.ai_evidence } : {}),
        analysis: {
          ...(saved.review_sentiment ? { review_sentiment: saved.review_sentiment } : {}),
          requirement_match: saved.requirement_match ?? null,
          ...requirementFieldsFromHistory(saved),
          pros: saved.pros ?? [],
          cons: saved.cons ?? [],
          risk_flags: saved.risk_flags ?? [],
          explanation: saved.explanation ?? "",
        },
      },
    ],
  };
}
