import { Activity } from "./Activity";
import { Analytics } from "./Analytics";

/** Analytics is a place in the sidebar; the run log is under Companies › Activity. */
export function StatsScreen({ view }: { view: "analytics" | "activity" }) {
  return view === "activity" ? <Activity /> : <Analytics />;
}
