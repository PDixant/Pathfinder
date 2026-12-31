import type { PlainSummary } from "../../api";

export const LABELS: Record<string, string> = {
  titles: "Job titles", skip_titles: "Skip titles with", must_mention: "Stack keywords", max_age_hours: "Posted within (hours)",
  onsite_cities: "On-site and hybrid cities", remote_regions: "Remote hiring regions", open_text_budget_mib: "Open descriptions budget (MiB)",
  region: "Regions", skip: "Skip places", enabled: "On", provider: "Search service", runs_per_day: "Searches per day",
  look_back: "Look back", sites: "Job sites", places: "Places", skip_words: "Leave out words", pages_per_query: "Pages per search", all_results: "All results",
  monthly_query_limit: "Monthly search limit", new_companies: "New companies",
  new_pages_per_site_per_run: "New pages per site per run", desktop_notifications: "Desktop pop-ups",
  since_last_check_by_default: "Always list since last check", check_all_companies_every_run: "Read every company every run",
  retry_board_search_hours: "Board guessing every (hours)", check_every_minutes: "Minutes between checks (--loop)",
  resume: "Resume file", about_me: "About-me file", contacts_per_company: "Contacts per company", departments: "Hunter departments",
  verify_emails: "Verify addresses", monthly_hunter_credit_limit: "Monthly Hunter limit", follow_up_after_days: "Follow up after (days)",
  find_after_runs: "Find recruiters after each run",
  model: "Model", times: "Run at", keep_in_tray: "Keep running after closing", score_new_matches: "Score new matches", monthly_limit: "Monthly AI limit",
  active_ai: "Active AI",
  resume_tex: "Base resume (.tex)", resume_rules: "Resume rules file", ntfy_topic: "ntfy topic", ntfy_server: "ntfy server",
  tailored_resumes_folder: "Tailored resumes folder", built_queries: "Built searches", my_queries: "Your own searches", same_titles_as_jobs: "Same titles as Search setup",
  remove_weak_searches: "Take out weak searches", judge_after_runs: "Runs before a search is judged",
  career_page_lookups_per_run: "Companies with no job board to look up each run",
  companies_added: "Tell me when a run adds companies",
  boards_per_run: "Boards per run", recheck_days: "Check again after (days)",
  good_title_words: "Title words that move a job up", poor_title_words: "Title words that move a job down",
  prefer_words: "Skills that move a job up", senior: "Senior and Lead roles", learn_from_choices: "Learn from Applied and Skipped",
  skills: "Your skills", min_skills: "Skills a job must mention", gap_list_beta: "Resume gap list (beta)",
  years_experience: "Your years of experience", years_over_ok: "Stretch allowance (years)", too_many_years: "Jobs asking for more",
  title_aliases: "Title aliases", reject_clearance: "Skip clearance jobs", citizenship_jobs: "Citizens-only jobs", citizen_of: "Citizen of", resident_of: "Permanent resident of",
  authorized_in: "Allowed to work in", citizenship_complete: "That's every country I'm a citizen or resident of", authorized_complete: "That's everywhere else I may work", reject_no_sponsorship: "Skip no-sponsorship jobs",
  reject_on_site: "Skip on-site jobs",
};
export const SWATCHES = ["C6EFCE", "DDEBF7", "D9F2F2", "FCE4D6", "E4DFEC", "FFF2CC", "F8CBAD", "EDEDED"];

export type TabId = "jobs" | "search" | "runs" | "connections" | "appearance" | "privacy" | "updates" | "advanced";
/** Phase 2 UX (Option B, Figma E10 "Settings, connections first"): Settings is one grouped list of categories, Connections
 *  first, so it opens on what unlocks features. Each category keeps its `?tab=` address. Search setup is its own place. */
export const TABS: { id: TabId; label: string; hint: string; sections: string[] }[] = [
  { id: "jobs", label: "Search setup", hint: "Which jobs, where, and your resume", sections: ["resume", "jobs", "eligibility", "places", "ranking"] },
  { id: "connections", label: "Connections", hint: "AI, web search, people lookup and keys", sections: ["ai", "outreach"] }, // was AI and email, plus Keys
  { id: "search", label: "Finding companies", hint: "Web searches and company lists", sections: ["search", "explore", "career_sites"] },
  { id: "runs", label: "Runs and alerts", hint: "When checks run and how you hear", sections: ["schedule", "tracker", "alerts", "advanced"] },
  { id: "appearance", label: "Appearance", hint: "Theme and density", sections: [] },
  { id: "privacy", label: "Privacy and usage", hint: "What stays on this computer", sections: [] },
  { id: "updates", label: "Updates", hint: "Version and release notes", sections: [] },
  // A6 (E10): low-frequency tools for the settings file itself. Usage this month sits at the top of Connections.
  { id: "advanced", label: "Advanced", hint: "The settings file and where it lives", sections: [] },
];

/** Extra Settings cards that are not rows in the config field catalog. */
export type PanelId =
  | "claude_help" | "connections" | "phone_alerts" | "background"
  | "keys" | "appearance" | "privacy" | "updates"
  | "search_list" | "resume_upload" | "query_help" | "status" | "usage" | "settings_file";

/** Search setup is its own place; Settings holds the rest (Dec 2026 redesign). */
export const placeTabs = (place: "setup" | "settings") => TABS.filter((t) => (place === "setup") === (t.id === "jobs"));

export const PANELS: { id: PanelId; tab: TabId; section?: string; hay: string }[] = [
  { id: "resume_upload", tab: "jobs", section: "resume",
    hay: "resume upload pdf latex base resume about me" },
  { id: "query_help", tab: "search", section: "search",
    hay: "how searches work google query sites pages monthly limit" },
  { id: "search_list", tab: "search", section: "search",
    hay: "searches each run sends built searches your own searches bring back remove" },
  { id: "phone_alerts", tab: "runs", section: "alerts",
    hay: "alerts on your phone ntfy topic private test alert" },
  { id: "background", tab: "runs",
    hay: "running in the background start when you sign in pause automatic runs tray keep running" },
  { id: "status", tab: "connections",
    hay: "connections status web search people lookup hunter ai latex gmail set up not set up key saved" },
  { id: "usage", tab: "connections",
    hay: "usage this month quota limit searches credits ai requests" },
  { id: "settings_file", tab: "advanced",
    hay: "advanced settings file my_settings.toml toml copy open folder" },
  { id: "claude_help", tab: "connections",
    hay: "what claude can see and use anthropic scoring resume latex tailored drafts automatic scoring" },
  { id: "connections", tab: "connections",
    hay: "people you know linkedin connections csv import" },
  { id: "keys", tab: "connections",
    hay: "keys and accounts password store serper brave serpapi hunter anthropic gemini openai ollama local free install download google claude gmail ntfy api key set active remove ai providers" },
  { id: "appearance", tab: "appearance",
    hay: "appearance light dark theme density comfortable compact kanso sandhya dhruva utthana community themes match my computer" },
  { id: "privacy", tab: "privacy",
    hay: "privacy usage local usage log share weekly summary install id telemetry analytics amplitude" },
  { id: "updates", tab: "updates",
    hay: "updates check for updates whats new version release notes update history changelog previous updates github" },
];

export function matchesWords(hay: string, text: string) {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean);
  return !words.length || words.every((w) => hay.includes(w));
}

export const JOB_DAILY = new Set(["titles", "skip_titles", "must_mention", "max_age_hours"]);
export const id = (section: string, key: string) => `${section}.${key}`;
export const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
export type SearchPreview = { searches: { site: string | null; query: string; mine: boolean; removed?: boolean; retired?: string }[]; pages_per_query: number; all_results: boolean; queries: number; too_long: string[] };
/** D7: the draft against postings already read. */
export type PreviewCounts = {
  complete: boolean; before: number; after: number; leaving: number; appearing: number; postings_read: number;
  leaving_sample: { key: string; title: string; company: string; why: string }[];
  appearing_sample: { key: string; title: string; company: string; why: string }[];
};
export type SettingsPreview = { summary: PlainSummary; counts?: PreviewCounts | null } & SearchPreview;
export const tidy = (q: string) => q.split(/\s+/).filter(Boolean).join(" ");
export const skillNames = (value: unknown): string[] => Array.isArray(value)
  ? value.filter((s): s is string => typeof s === "string" && s.trim() !== "") : [];

/** Skills that were in the saved list and are absent from the list being saved. */
export function droppedSkills(before: unknown, after: unknown): string[] {
  const kept = new Set(skillNames(after).map((s) => s.toLowerCase()));
  return skillNames(before).filter((s) => !kept.has(s.toLowerCase()));
}

export function removedSkillNote(names: string[]): string {
  const list = names.length === 1 ? names[0]
    : names.length === 2 ? `${names[0]} and ${names[1]}`
    : `${names.slice(0, -1).join(", ")}, and ${names[names.length - 1]}`;
  return `Removed ${list}.`;
}
