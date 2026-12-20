import { Tabs } from "../components/bits";
import { NAV } from "../nav";
import { go } from "../router";
import { Activity } from "./Activity";
import { Analytics } from "./Analytics";

/** Stats hosts Analytics and Run log. Charts and The log stay. */
export function StatsScreen({ view }: { view: "analytics" | "activity" }) {
  return (
    <>
      <header className="page-head with-tabs">
        <h1>{NAV.stats}</h1>
        <Tabs label="Stats views" active={view} onPick={(id) => go(id)} items={[
          { id: "analytics", label: NAV.statsAnalytics },
          { id: "activity", label: NAV.statsActivity },
        ]} />
      </header>
      <hr className="character" style={{ marginBottom: 32 }} />
      {view === "activity" ? <Activity /> : <Analytics />}
    </>
  );
}
