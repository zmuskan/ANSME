export function parseBudget(value: string): number | undefined {
  const normalized = value.trim().toLowerCase().replace(/,/g, "");
  if (!normalized) return undefined;
  const match = normalized.match(/(\d+(?:\.\d+)?)(k|m)?/);
  if (!match) throw new Error("Enter a numeric budget, such as 10000 or 10k.");
  const multiplier = match[2] === "k" ? 1_000 : match[2] === "m" ? 1_000_000 : 1;
  const budget = Number(match[1]) * multiplier;
  if (!Number.isFinite(budget) || budget <= 0) throw new Error("Budget must be greater than zero.");
  return budget;
}

export function isCurrencyCode(currency?: string | null): currency is string {
  return typeof currency === "string" && /^[A-Za-z]{3}$/.test(currency.trim());
}

const LOCALES: Record<string, string> = { INR: "en-IN", USD: "en-US", GBP: "en-GB", EUR: "de-DE" };

export function formatPrice(price: number | null, currency?: string | null): string {
  if (price === null) return "Price not found";
  if (!isCurrencyCode(currency)) {
    const amount = new Intl.NumberFormat("en", { maximumFractionDigits: 2 }).format(price);
    return `${amount} (currency unknown)`;
  }
  return new Intl.NumberFormat(LOCALES[currency.toUpperCase()] ?? "en", {
    style: "currency",
    currency,
    minimumFractionDigits: Number.isInteger(price) ? 0 : 2,
    maximumFractionDigits: 2,
  }).format(price);
}

export function hostOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

/** Only http(s) links are followed. Everything else renders as text. */
export function safeHref(url: string | null | undefined): string | undefined {
  if (!url) return undefined;
  try {
    return ["http:", "https:"].includes(new URL(url).protocol) ? url : undefined;
  } catch {
    return undefined;
  }
}

export function downloadFile(content: string, type: string, name: string): void {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = name;
  anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1_000);
}
