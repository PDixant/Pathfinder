import { send } from "./api";
import { ago } from "./format";
import { toast } from "./live";
import { openWebUrl } from "./weblinks";

export type GoogleCheck = {
  id: string;
  title: string;
  url: string;
  group: string;
  label?: string;
  query?: string;
  last_opened?: string | null;
};

export type GoogleChecksData = { source: "saved" | "searches"; checks: GoogleCheck[] };

export function checkLabel(check: GoogleCheck) {
  return check.label || check.title;
}

export function checkQuery(check: GoogleCheck) {
  return check.query || check.title;
}

export function openedLabel(iso: string | null | undefined) {
  if (!iso) return "not opened";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "not opened";
  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(today.getDate() - 1);
  if (date.toDateString() === today.toDateString()) return "opened today";
  if (date.toDateString() === yesterday.toDateString()) return "opened yesterday";
  const days = Math.round((Date.now() - date.getTime()) / 86_400_000);
  if (days > 1 && days < 14) return `opened ${days} d ago`;
  return `opened ${ago(iso)}`;
}

/** Open up to 12 saved searches in the system browser. Falls back to a tab when the app cannot. */
export async function openGoogleChecks(ids: string[], checks: GoogleCheck[]) {
  const unique = [...new Set(ids)].slice(0, 12);
  if (!unique.length) return 0;
  try {
    const result = await send<{ opened: number }>("search/open", "POST", { ids: unique });
    toast(result.opened === 1 ? "Opened in your browser." : `Opened ${result.opened} searches in your browser.`, "good");
    return result.opened;
  } catch (e) {
    const message = e instanceof Error ? e.message : "Couldn't open your browser.";
    const url = unique.length === 1 ? checks.find((c) => c.id === unique[0])?.url : undefined;
    if (url && message.startsWith("Couldn't open your browser")) {
      openWebUrl(url);
      toast("Opened in a new tab.", "good");
      return 1;
    }
    toast(message, "bad");
    return 0;
  }
}
