import { Button } from "../../components/ui/button";
import { Tabs, TabsList, TabsTab } from "../../components/ui/tabs";
import { send } from "../../api";
import { toast } from "../../live";
import { n } from "../../format";
import { go } from "../../router";
import { useMeta } from "../../queries";
import { TABS, type TabId } from "./catalog";

export function railItems(tab: TabId, querying: boolean): { id: string; label: string }[] {
  if (querying) return [];
  if (tab === "jobs") return [
    { id: "sec-resume", label: "Titles and skills" },
    { id: "sec-jobs", label: "Job titles" },
    { id: "sec-places", label: "Places" },
    { id: "f-max_age_hours", label: "Posted within" },
    { id: "order-extras", label: "Order and extras" },
  ];
  if (tab === "search") return [
    { id: "sec-search", label: "Web search" },
    { id: "search-builder", label: "Search builder" },
    { id: "search-list", label: "Your searches" },
    { id: "sec-explore", label: "Open company lists" },
    { id: "sec-career_sites", label: "Careers websites" },
  ];
  if (tab === "runs") return [
    { id: "sec-schedule", label: "Automatic runs" },
    { id: "sec-tracker", label: "Runs and alerts" },
    { id: "sec-background", label: "Background" },
    { id: "sec-alerts", label: "Phone alerts" },
  ];
  if (tab === "claude") return [
    { id: "sec-claude", label: "AI help" },
    { id: "sec-ai", label: "Models" },
    { id: "sec-outreach", label: "Recruiter emails" },
    { id: "sec-connections", label: "People you know" },
  ];
  if (tab === "keys") return [{ id: "sec-keys", label: "Keys and accounts" }];
  if (tab === "appearance") return [{ id: "sec-appearance", label: "Appearance" }];
  if (tab === "privacy") return [{ id: "sec-privacy", label: "Privacy" }];
  if (tab === "updates") return [{ id: "sec-updates", label: "Updates" }];
  return [];
}

export function SettingsTabs({ tab, querying, hitsByTab, changedIn }: {
  tab: TabId; querying: boolean; hitsByTab: Record<TabId, number>;
  changedIn: (t: (typeof TABS)[number]) => number;
}) {
  return (
    <div className="settings-tabs">
      <nav aria-label="Settings">
        <Tabs value={tab} onValueChange={(next) => go("settings", { tab: String(next) })}>
          <div className="settings-tab-scroll">
          <TabsList variant="underline" className="settings-tab-list tabs">
            {TABS.map((t) => {
              const count = querying
                ? (hitsByTab[t.id] ? n(hitsByTab[t.id]) : undefined)
                : (changedIn(t) ? `${changedIn(t)} changed` : undefined);
              return (
                <TabsTab key={t.id} value={t.id} className="tab">
                  {t.label}{count != null && count !== "" && <span className="num">{count}</span>}
                </TabsTab>
              );
            })}
          </TabsList>
          </div>
        </Tabs>
      </nav>
    </div>
  );
}

/** The settings file, by name. The folder path stays on the tooltip of Open folder. */
export function SettingsTools({ onCopy, copying }: { onCopy: () => void; copying: boolean }) {
  const meta = useMeta();
  const folder = meta.data?.folder;
  async function open() {
    try {
      await send("folder/open", "POST");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Couldn't open the folder.", "bad");
    }
  }
  return (
    <div className="head-actions">
      <span className="file-pill" title={folder}>my_settings.toml</span>
      {folder && (
        <Button type="button" variant="ghost" size="sm" title={folder} onClick={open}>
          Open folder
        </Button>
      )}
      <Button type="button" variant="outline" size="sm" onClick={onCopy} disabled={copying}>
        {copying ? "Copying" : "Copy TOML"}
      </Button>
    </div>
  );
}

