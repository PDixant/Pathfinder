import type { Job, Pay, Verdict } from "../api";
import { formatCompactPay } from "../format";
import { Icon } from "./bits";

const VERDICT: Record<Verdict, { label: string; tone: string }> = {
  APPLY: { label: "Apply", tone: "good" },
  STRETCH: { label: "Stretch", tone: "warn" },
  SKIP: { label: "Skip", tone: "bad" },
};

/** Claude's verdict as the row's one badge, with the score beside it in tabular figures. */
export function FitBadge({ fit, score = true }: { fit: Job["fit"]; score?: boolean }) {
  if (!fit) return <span className="quiet">Not scored</span>;
  const v = VERDICT[fit.verdict] ?? VERDICT.STRETCH;
  return (
    <span className="fit-cell" title={fit.summary}>
      <span className={`badge ${v.tone}`}>{v.label}</span>
      {score && <span className="num">{fit.score}</span>}
    </span>
  );
}

export const verdictWord = (v: Verdict | undefined) => (v ? VERDICT[v]?.label : "");

/** "$135k–$165k". The currency and period ("USD / yr") go on the line below. Empty when pay is missing. */
export function payRange(pay: Pay | null | undefined): string {
  return pay ? formatCompactPay(pay).range : "";
}
export const payUnit = (pay: Pay) => formatCompactPay(pay).unit;
export function payText(pay: Pay | null | undefined): string {
  return pay ? `${payRange(pay)} ${payUnit(pay)}` : "";
}

const WORKPLACE: Record<string, string> = { remote: "Remote", hybrid: "Hybrid", "on-site": "On-site" };

/** Small facts read from the posting, as one quiet line under the title. Warnings carry an icon. */
function flagParts(job: Job) {
  const plain: string[] = [];
  const good: string[] = [];
  const warn: { text: string; title?: string }[] = [];
  if (job.level === "Senior/Lead") plain.push("Senior/Lead");
  if (job.workplace) plain.push(WORKPLACE[job.workplace]);
  if (job.connections) good.push(`${job.connections} ${job.connections === 1 ? "person" : "people"} you know`);
  if (job.years) {
    if (job.years_over) warn.push({ text: `Asks ${job.years}+ yrs`, title: "More years of experience than you set in Search setup" });
    else plain.push(`${job.years}+ yrs`);
  }
  for (const a of job.work_auth ?? []) {
    if (a.status === "meets") continue; // you said you meet it, so it isn't a warning
    warn.push({ text: a.label, title: a.status === "mismatch" ? "You didn't list this under Citizenship and work permits in Search setup" : undefined });
  }
  if (job.relocation) good.push("Relocation help");
  if (job.reposted) plain.push("Reposted");
  if (job.long_open) plain.push(`Open ${job.open_days} days`);
  if (job.catchup) plain.push("Recently added company");
  if (job.tailored) good.push("Resume tailored");
  if (job.copies) plain.push(`Posted ${job.copies + 1} times`);
  if (job.opened && job.status === "New") plain.push(job.opened > 1 ? `Opened ${job.opened} times` : "Opened");
  return { info: [...plain, ...good], warn };
}

/** Every flag as plain text, for a tooltip. */
export function flagText(job: Job) {
  const { info, warn } = flagParts(job);
  return [...warn.map((w) => w.text), ...info].join(" · ");
}

/**
 * Flags on a job. part "info" renders the neutral and good flags inline (Jobs rows put them on the company line);
 * part "warn" renders only the warnings on their own line; "all" (default) renders both on one line.
 */
export function Flags({ job, part = "all" }: { job: Job; part?: "all" | "info" | "warn" }) {
  const { info, warn } = flagParts(job);
  const showWarn = part !== "info" ? warn : [];
  const showInfo = part !== "warn" ? info : [];
  if (!showWarn.length && !showInfo.length) return null;
  if (part === "info") return <span className="flags-inline">{showInfo.join(" · ")}</span>;
  return (
    <span className="flags-line">
      {showWarn.map((w) => <span key={w.text} className="warn" title={w.title}><Icon name="alert" size={13} />{w.text}</span>)}
      {showInfo.length > 0 && <span>{showInfo.join(" · ")}</span>}
    </span>
  );
}

export const WORKPLACES = WORKPLACE;

// The score is a sum of points (about -5 to 14 in practice). It's shown out of 100, with the words at
// even marks: 75 and up is strong, 60 good, 40 fair.
const SCALE: [points: number, shown: number][] = [[-5, 0], [1.5, 40], [4.5, 60], [7, 75], [14, 100]];

/** The match score out of 100, a whole number. Higher points never show as a lower score. This is the one conversion:
 *  what is shown, and what the match range filters on (#64). */
export function outOf100(points: number): number {
  if (points <= SCALE[0][0]) return 0;
  for (let i = 1; i < SCALE.length; i++) {
    const [from, a] = SCALE[i - 1], [to, b] = SCALE[i];
    // rounded down, so a score just short of a mark doesn't show as having reached it
    if (points < to) return Math.floor(a + ((points - from) / (to - from)) * (b - a) + 1e-9);
  }
  return 100;
}

/** The job's score as shown, or null when it has none. No score is not a zero. */
export function matchScore(job: Pick<Job, "rank">): number | null {
  const points = job.rank?.score;
  return typeof points === "number" && Number.isFinite(points) ? outOf100(points) : null;
}

/** How well a job fits: strong, good, fair or weak, from its points. */
export function matchWord(score: number): { label: string; tone: string } {
  if (score >= 7) return { label: "Strong", tone: "positive" };
  if (score >= 4.5) return { label: "Good", tone: "info" };
  if (score >= 1.5) return { label: "Fair", tone: "" };
  return { label: "Weak", tone: "quiet" };
}

/** The match column: the score out of 100, its tier and the top reason. Full ranking reasons stay in the job inspector. */
export function MatchCell({ job }: { job: Job }) {
  if (!job.rank) return null;
  const { label, tone } = matchWord(job.rank.score);
  const top = job.rank.reasons.find(([, pts]) => pts)?.[0] ?? job.rank.reasons[0]?.[0] ?? "";
  const score = matchScore(job);
  const said = score == null ? label : `${score} out of 100, ${label}`;
  return (
    <span className="match-cell" title={top ? `${said}: ${top}` : said}>
      <span className={`match-word ${tone}`}>{score != null && <span className="num">{score}</span>}{label}</span>
      {top ? <span className="match-why quiet">{top}</span> : null}
    </span>
  );
}

/** Every reason for the score, biggest first, so the ranking can be checked and tuned. */
export function MatchReasons({ job }: { job: Job }) {
  if (!job.rank || !job.rank.reasons.length) return null;
  const { label } = matchWord(job.rank.score);
  return (
    <div className="match-reasons">
      <span className="eyebrow rank-head">
        <span>How it ranks</span>
        <span className="rank-head-detail">{matchScore(job)} out of 100, {label.toLowerCase()} match, {job.rank.score} points</span>
      </span>
      <ul>
        {job.rank.reasons.map(([text, pts]) => (
          <li key={text}><span className={`num ${pts > 0 ? "up" : "down"}`}>{pts > 0 ? "+" : "−"}{Math.abs(pts)}</span><span>{text}</span></li>
        ))}
      </ul>
    </div>
  );
}

export type GapRow = { skill: string; status: string; where: string };
export type GapBrief = {
  state: string;
  have: GapRow[];
  partial?: GapRow[];
  missing: GapRow[];
  wish: GapRow[];
  unknown: GapRow[];
  beta?: boolean;
};

/** Local have / partial / missing / wish list (beta). Not an ATS percent; not Claude. */
export function GapList({ gaps }: { gaps: GapBrief | null | undefined }) {
  if (!gaps) return null;
  const partial = gaps.partial ?? [];
  const empty =
    gaps.state === "no_text" ? "The description wasn't downloaded, so there's nothing to compare yet."
      : gaps.state === "empty_resume" ? "Your resume file has no readable text (a scan with no text layer). Upload a text PDF or .tex, or add skills in Search setup."
        : gaps.state === "no_skills" ? "Add skills in Search setup (or upload a resume Pathfinder can read) to see what's missing."
          : null;
  const listed = gaps.have.length + partial.length + gaps.missing.length + gaps.wish.length + gaps.unknown.length;
  const showLists = gaps.state === "ok" || listed > 0;
  if (!empty && !showLists) return null;
  return (
    <div className="match-reasons gap-list" aria-label="Resume gap list beta">
      <span className="eyebrow">Against your resume <span className="quiet">(beta)</span></span>
      {empty && <p className="hint" style={{ marginTop: 6 }}>{empty}</p>}
      {showLists && (
        <ul>
          {gaps.missing.map((r) => (
            <li key={`m-${r.skill}`}><span className="num down">missing</span><span>{r.skill}</span></li>
          ))}
          {gaps.have.map((r) => (
            <li key={`h-${r.skill}`}><span className="num up">have</span><span>{r.skill}</span></li>
          ))}
          {partial.map((r) => (
            <li key={`p-${r.skill}`}><span className="num">partial</span><span>{r.skill}</span></li>
          ))}
          {gaps.wish.map((r) => (
            <li key={`w-${r.skill}`}>
              <span className="num">{r.status === "have" || r.status === "partial" ? r.status : "wish"}</span>
              <span>{r.skill}{r.status !== "have" && r.status !== "partial" ? <span className="quiet"> (optional)</span> : null}</span>
            </li>
          ))}
          {gaps.unknown.map((r) => (
            <li key={`u-${r.skill}`}>
              <span className="num">unknown</span>
              <span>{r.skill}<span className="quiet"> (not in your skill list)</span></span>
            </li>
          ))}
        </ul>
      )}
      {showLists && listed === 0 && !empty && (
        <p className="hint" style={{ marginTop: 6 }}>No lexicon skills found under requirements or preferred headings.</p>
      )}
    </div>
  );
}
