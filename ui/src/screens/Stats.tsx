import { Tabs } from "../components/bits";
import { NAV } from "../nav";
import { go } from "../router";
import { Activity } from "./Activity";
import { Analytics } from "./Analytics";

/** Stats hosts the current Analytics and Activity screens. Charts and the run log stay as they are. */
export function StatsScreen({ view }: { view: "analytics" | "activity" }) {
  return (
    <>
      <Tabs label="Stats views" active={view} onPick={(id) => go(id)} items={[
        { id: "analytics", label: NAV.statsAnalytics },
        { id: "activity", label: NAV.statsActivity },
      ]} />
      {view === "activity" ? <Activity /> : <Analytics />}
    </>
  );
}
