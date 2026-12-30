import { Link } from "@tanstack/react-router";
import { Download, Trash2 } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import { Notice, Section } from "@/components/primitives";
import { Shell } from "@/components/shell";
import {
  deleteHistoryItem,
  getAllHistory,
  getHistoryItem,
  getLeaderboardParticipation,
  type HistoryAnalysis,
  setLeaderboardParticipation,
} from "@/lib/api";
import { useAnsme, type UserSettings } from "@/lib/app-state";
import { useAuth } from "@/lib/auth";
import { downloadFile } from "@/lib/format";
import { deleteHistoryRecords } from "@/lib/history-actions";

export type SettingsTab = "settings" | "privacy";

const LEGAL = [
  {
    title: "Privacy",
    body: "Your product links and preferences are used only to create your analysis. You control whether analysis history is saved. We collect only what the experience needs, and never sell personal information.",
  },
  {
    title: "Terms",
    body: "ANSME provides research-based guidance, not a guarantee. Prices, availability, and product details may change.",
  },
  {
    title: "Disclaimer",
    body: "Verdicts are informational and should be one input in your decision. Always review current seller terms and safety guidance.",
  },
];

function Toggle({
  label,
  value,
  onChange,
  disabled = false,
  children,
}: {
  label: string;
  value: boolean;
  onChange: (value: boolean) => void;
  disabled?: boolean;
  children: ReactNode;
}) {
  return (
    <div className="switch-row">
      <div>
        <strong>{label}</strong>
        <p>{children}</p>
      </div>
      <button
        type="button"
        role="switch"
        className="switch"
        aria-checked={value}
        aria-label={label}
        disabled={disabled}
        onClick={() => onChange(!value)}
      >
        <span />
      </button>
    </div>
  );
}

function AccountData() {
  const { settings, setSettings } = useAnsme();
  const [sharing, setSharing] = useState<"loading" | "ready" | "saving" | "failed">("loading");
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState<number | null>(null);
  const [message, setMessage] = useState<{ tone: "info" | "bad"; text: string } | null>(null);

  useEffect(() => {
    let cancelled = false;
    getLeaderboardParticipation()
      .then((enabled) => {
        if (cancelled) return;
        setSettings((current) => ({ ...current, shareToLeaderboard: enabled }));
        setSharing("ready");
      })
      .catch((error: unknown) => {
        console.error(error);
        if (!cancelled) setSharing("failed");
      });
    return () => {
      cancelled = true;
    };
  }, [setSettings]);

  async function changeSharing(enabled: boolean) {
    setSharing("saving");
    setMessage(null);
    try {
      await setLeaderboardParticipation(enabled);
      setSettings((current) => ({ ...current, shareToLeaderboard: enabled }));
      setMessage({
        tone: "info",
        text: enabled
          ? "Your saved checks now appear on the leaderboard."
          : "Your saved checks were removed from the leaderboard.",
      });
    } catch (error) {
      console.error(error);
      setMessage({ tone: "bad", text: "The sharing setting could not be changed." });
    } finally {
      setSharing("ready");
    }
  }

  async function work(action: () => Promise<string>, failure: string) {
    setBusy(true);
    setMessage(null);
    try {
      setMessage({ tone: "info", text: await action() });
    } catch (error) {
      console.error(error);
      setMessage({ tone: "bad", text: failure });
    } finally {
      setBusy(false);
    }
  }

  async function exportAll(): Promise<string> {
    const records = await getAllHistory();
    const analyses: HistoryAnalysis[] = [];
    for (let index = 0; index < records.length; index += 10) {
      const page = records.slice(index, index + 10);
      analyses.push(...(await Promise.all(page.map((record) => getHistoryItem(record.id)))));
    }
    downloadFile(
      JSON.stringify(analyses, null, 2),
      "application/json",
      "ansme-analysis-history.json",
    );
    return `Exported ${analyses.length} saved checks.`;
  }

  async function countBeforeDelete(): Promise<string> {
    const { length } = await getAllHistory();
    if (!length) return "There are no saved checks to delete.";
    setConfirming(length);
    return "";
  }

  async function deleteAll(): Promise<string> {
    setConfirming(null);
    const { deletedIds, failures } = await deleteHistoryRecords(
      await getAllHistory(),
      (id) => deleteHistoryItem(id),
      (index, total) => setMessage({ tone: "info", text: `Deleting ${index} of ${total}…` }),
    );
    if (failures.length)
      throw new Error(`Deleted ${deletedIds.length}; ${failures.length} failed.`);
    return `Deleted all ${deletedIds.length} saved checks.`;
  }

  return (
    <>
      <Section title="Sharing">
        <Toggle
          label="Share my checks on the leaderboard"
          value={settings.shareToLeaderboard}
          disabled={sharing !== "ready"}
          onChange={(value) => void changeSharing(value)}
        >
          Makes the product title, a cleaned link, the score, verdict and category of your saved
          checks public. Your name and account are never shown.
        </Toggle>
        {sharing === "failed" && (
          <Notice tone="warn">Your sharing setting could not be loaded.</Notice>
        )}
      </Section>
      <Section title="Your data" sub="Deleting your history does not delete your account.">
        <div className="btn-row">
          <button
            type="button"
            className="btn"
            disabled={busy}
            onClick={() => void work(exportAll, "Your history could not be exported.")}
          >
            <Download /> Export my history
          </button>
          <button
            type="button"
            className="btn danger"
            disabled={busy}
            onClick={() => void work(countBeforeDelete, "Your history could not be loaded.")}
          >
            <Trash2 /> Delete my history
          </button>
        </div>
        {confirming !== null && (
          <Notice tone="bad">
            <p>Delete all {confirming} saved checks? You can't undo this.</p>
            <div className="btn-row" style={{ marginTop: ".75rem" }}>
              <button
                type="button"
                className="btn danger"
                autoFocus
                onClick={() =>
                  void work(deleteAll, "Some checks could not be deleted. Please try again.")
                }
              >
                Delete {confirming} checks
              </button>
              <button type="button" className="btn" onClick={() => setConfirming(null)}>
                Keep them
              </button>
            </div>
          </Notice>
        )}
        {message?.text && <Notice tone={message.tone}>{message.text}</Notice>}
      </Section>
    </>
  );
}

export function SettingsScreen({ tab }: { tab: SettingsTab }) {
  const { settings, setSettings } = useAnsme();
  const { status } = useAuth();
  return (
    <Shell>
      <div className="wrap page">
        <div className="page-head">
          <h1>{tab === "privacy" ? "Privacy and terms" : "Settings"}</h1>
          <div className="nav-tabs">
            {(["settings", "privacy"] as const).map((name) => (
              <Link
                key={name}
                to="/settings"
                search={name === "settings" ? {} : { tab: name }}
                className={`btn${tab === name ? "" : " quiet"}`}
                aria-current={tab === name ? "page" : undefined}
              >
                {name === "settings" ? "Settings" : "Privacy and terms"}
              </Link>
            ))}
          </div>
        </div>
        {tab === "privacy" ? (
          <div className="prose">
            {LEGAL.map((item) => (
              <section key={item.title}>
                <h2>{item.title}</h2>
                <p>{item.body}</p>
              </section>
            ))}
          </div>
        ) : (
          <div style={{ maxWidth: "48rem" }}>
            <Section title="This browser">
              <Toggle
                label="Save my checks"
                value={settings.saveHistory}
                onChange={(saveHistory) => setSettings({ ...settings, saveHistory })}
              >
                Keeps each verdict and its evidence in your history. When this is off, a verdict is
                gone once you close the tab.
              </Toggle>
              <div className="switch-row">
                <label htmlFor="theme">
                  <strong>Theme</strong>
                </label>
                <select
                  id="theme"
                  className="input"
                  value={settings.theme}
                  onChange={(event) =>
                    setSettings({
                      ...settings,
                      theme: event.target.value as UserSettings["theme"],
                    })
                  }
                >
                  <option value="dark">Dark</option>
                  <option value="light">Light</option>
                  <option value="system">Match my device</option>
                </select>
              </div>
            </Section>
            {status === "authenticated" ? (
              <AccountData />
            ) : (
              status === "unauthenticated" && (
                <Section title="Your account">
                  <p className="sub">Sign in to manage sharing and your saved checks.</p>
                  <Link to="/auth" className="btn">
                    Sign in
                  </Link>
                </Section>
              )
            )}
          </div>
        )}
      </div>
    </Shell>
  );
}
