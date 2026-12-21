import { Activity } from "./Activity";
import { Analytics } from "./Analytics";

/** Analytics lives under Applications › Stats and the run log under Companies › Activity (Dec 2026 redesign). */
export function StatsScreen({ view }: { view: "analytics" | "activity" }) {
  return view === "activity" ? <Activity /> : <Analytics />;
}
