import { Tabs } from "./bits";
import { n } from "../format";
import { NAV } from "../nav";
import { go } from "../router";
import { useSummary } from "../queries";

/** One header per place (Dec 2026 redesign). Screens that became tabs render below it without their own h1. */
export type CompaniesTab = "watching" | "find" | "searches" | "activity";

export function CompaniesHead({ tab, actions }: { tab: CompaniesTab; actions?: React.ReactNode }) {
  const summary = useSummary();
  const issues = summary.data?.companies.issues ?? 0;
  return (
    <header className="page-head with-tabs">
      <h1>{NAV.companies}</h1>
      {actions && <div className="head-actions">{actions}</div>}
      <Tabs label="Companies views" active={tab} onPick={(id) => go("companies", id === "watching" ? {} : { tab: id })} items={[
        { id: "watching", label: NAV.watching, count: issues ? `${n(issues)} need you` : "" },
        { id: "find", label: NAV.findMore },
        { id: "searches", label: NAV.searches },
        { id: "activity", label: NAV.activity },
      ]} />
    </header>
  );
}

export type ApplicationsView = "list" | "interested" | "board" | "followups" | "outreach" | "stats";

export function ApplicationsTabs({ view, pick, counts = {} }: {
  view: ApplicationsView; pick?: (view: ApplicationsView) => void; counts?: Partial<Record<ApplicationsView, string>>;
}) {
  const summary = useSummary();
  const interested = summary.data?.jobs.interested ?? 0;
  const choose = pick ?? ((next: ApplicationsView) => go("applications", applicationsParams(next)));
  return (
    <Tabs label="Applications views" active={view} onPick={choose} items={[
      { id: "list", label: "List", count: counts.list ?? "" },
      { id: "interested", label: "Interested", count: interested ? n(interested) : "" },
      { id: "board", label: "Board" },
      { id: "followups", label: "Follow-ups", count: counts.followups ?? "" },
      { id: "outreach", label: NAV.outreach },
      { id: "stats", label: NAV.stats, short: "Stats" }, // the full name where the row has room (Phase 2 UX, H-02)
    ]} />
  );
}

export function applicationsParams(view: ApplicationsView): Record<string, string> {
  if (view === "followups") return { view: "list", group: "needs-you" };
  if (view === "interested") return { view: "list", group: "interested" };
  if (view === "list" || view === "board") {
    try { localStorage.setItem("pf.applicationsView", view); } catch { /* private window */ }
  }
  return { view };
}
