import { Fragment, useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, send, type AiStatus, type Fit, type Job, type JobDetailsData, type JobEdit, type Tailored, type WorkRule } from "../../api";
import { ErrorNote, External, Icon, LineProgress } from "../../components/bits";
import { BlockedAction } from "../../components/BlockedAction";
import { useClaudeConsent } from "../../components/ClaudeConsent";
import { JobReminder } from "../../components/Account";
import { RecruiterPanel } from "../../components/Recruiter";
import { FitBadge, GapList, MatchReasons, payText, WORKPLACES, type GapBrief } from "../../components/Fit";
import { isApplication } from "../../components/ApplicationStatus";
import { toast } from "../../live";
import { convertOne, useConvert } from "../../convert";
import { ago, day, n, plural, when } from "../../format";
import { go } from "../../router";
import { tidy } from "./text";

/** Why this job is in your matches, in your own filter's words, so you can tune them. */
export function WhyMatched({ job }: { job: Job }) {
  const parts = [
    job.title_word && <>the title has <strong>{job.title_word}</strong></>,
    job.region && <>it's in <strong>{job.region}</strong></>,
    job.stack.length > 0 && <>it mentions <strong>{job.stack.slice(0, 4).join(", ")}</strong>{job.stack.length > 4 ? ` and ${job.stack.length - 4} more` : ""}</>,
  ].filter(Boolean);
  if (job.nominated) {
    return (
      <p className="why-matched">
        <span className="eyebrow">Why it's here</span>
        <span>You added it yourself. It was held back because: {job.nominated}.</span>
      </p>
    );
  }
  if (job.catchup) {
    return (
      <p className="why-matched">
        <span className="eyebrow">Why it's here</span>
        <span>Shown because this company was recently added to the boards Pathfinder can read. You can also review older postings under Close matches.
          {parts.length > 0 && <> {parts.map((p, i) => <Fragment key={i}>{i ? (i === parts.length - 1 ? " and " : ", ") : ""}{p}</Fragment>)}.</>}
        </span>
      </p>
    );
  }
  if (!parts.length) return null;
  return (
    <p className="why-matched">
      <span className="eyebrow">Why it's here</span>
      <span>{parts.map((p, i) => <Fragment key={i}>{i ? (i === parts.length - 1 ? " and " : ", ") : ""}{p}</Fragment>)}.{" "}
        <button className="text-button" onClick={() => go("settings", { tab: "jobs" })}>Change what matches</button></span>
    </p>
  );
}

export async function turnOffCompany(company: string, client: ReturnType<typeof useQueryClient>) {
  try {
    const r = await send<{ queued: boolean; detail?: string }>(
      `companies?name=${encodeURIComponent(company)}`, "PATCH", { enabled: false });
    toast(r.queued
      ? (r.detail ?? `${company} will turn off when the company list is free.`)
      : `${company} is off. Its jobs are hidden from your listings. Turn it back on from Companies.`,
      r.queued ? "info" : "good");
    await Promise.all([
      client.invalidateQueries({ queryKey: ["jobs"] }),
      client.invalidateQueries({ queryKey: ["companies"] }),
      client.invalidateQueries({ queryKey: ["summary"] }),
      client.invalidateQueries({ queryKey: ["review-inventory"] }),
    ]);
    return true;
  } catch (e) {
    toast(e instanceof Error ? e.message : "That company didn't turn off.", "bad");
    return false;
  }
}

export function JobDetails({ job, applied = false, onEdit, onMessage, onTurnedOff }: {
  job: Job; applied?: boolean; onEdit: (c: JobEdit) => void; onMessage: () => void; onTurnedOff?: () => void;
}) {
  const [notes, setNotes] = useState(job.notes);
  const [turningOff, setTurningOff] = useState(false);
  const client = useQueryClient();
  useEffect(() => setNotes(job.notes), [job.key, job.notes]);
  const notesChanged = notes !== job.notes;
  const description = useQuery({
    queryKey: ["description", job.key],
    queryFn: () => api<{ text: string | null; gaps?: GapBrief }>(`description?key=${encodeURIComponent(job.key)}`),
    staleTime: Infinity,
  });
  async function turnOff() {
    setTurningOff(true);
    const ok = await turnOffCompany(job.company, client);
    setTurningOff(false);
    if (ok) onTurnedOff?.();
  }
  return (
    <div className="details details-split">
      <div className="details-col">
      <WhyMatched job={job} />
      {/* Phase 2 UX: what you need to decide comes first (pay, where, experience, when); the posting's bookkeeping
          is one click away under More details. */}
      <section className="sheet-section" aria-labelledby="about-title">
        <h3 id="about-title">About the job</h3>
        <dl className="facts">
          {job.pay && <div><dt>Pay</dt><dd><span className="pay-inline">{payText(job.pay)}</span> <span className="quiet">({job.pay.text})</span></dd></div>}
          {job.workplace && <div><dt>Where you work</dt><dd>{WORKPLACES[job.workplace]}</dd></div>}
          <div><dt>Location</dt><dd>{job.locations.join("; ") || "Not listed"}</dd></div>
          {job.years != null && (
            <div><dt>Experience</dt><dd>Asks for {job.years}+ years{job.years_over ? ", more than you set in Search setup" : ""}</dd></div>
          )}
          <div><dt>Posted</dt><dd>{job.posted ? `${when(job.posted)} (${ago(job.posted)})` : "No date on the posting"}</dd></div>
          {!job.open && <div><dt>Closed</dt><dd>{day(job.closed) || "Closed"}</dd></div>}
          {job.relocation != null && <div><dt>Relocation</dt><dd>{job.relocation ? "Help offered" : "Not offered"}</dd></div>}
          <div><dt>Work permit</dt><dd>{(job.work_auth ?? []).length ? <WorkRules rules={job.work_auth!} /> : "Not stated"}</dd></div>
          {(job.reposted || job.long_open) && (
            <div><dt>History</dt><dd>{[job.reposted && "Posted here before under the same title",
              job.long_open && `Open for ${job.open_days} days`].filter(Boolean).join(". ")}</dd></div>
          )}
        </dl>
        <details className="more-facts">
          <summary>More details</summary>
          <dl className="facts">
            <div><dt>Level</dt><dd>{job.level}</dd></div>
            {job.catchup && (
              <div><dt>Why it's here</dt><dd>Shown because this company was recently added to the boards Pathfinder can read. You can also review older postings under Close matches.</dd></div>
            )}
            <div><dt>Found</dt><dd>{when(job.found)}</dd></div>
            <div><dt>Stack match</dt><dd>{job.stack.join(", ") || "None"}</dd></div>
            {job.score && <div><dt>Company signal</dt><dd>{job.score}, a rough read of its funding facts (see Companies)</dd></div>}
            <div><dt>Board</dt><dd>{job.provider}</dd></div>
            {job.open && <div><dt>Closed</dt><dd>{job.availability === "unknown"
              ? "Not confirmed: the last read couldn't show it is still listed, and nothing shows it closed. Check the posting."
              : "Still open"}</dd></div>}
          </dl>
        </details>
      </section>
      <FitPanel job={job} />
      <MatchReasons job={job} />
      <GapList gaps={description.data?.gaps} />
      {!applied && !isApplication(job.status, job.applied, job.application_recorded) && (
        <p className="hint turn-off-company">
          Do not want jobs from {job.company}?{" "}
          <button type="button" className="text-button" disabled={turningOff} onClick={() => void turnOff()}>
            {turningOff ? "Turning off" : "Turn off this company"}
          </button>
          . Its jobs leave your listings. Turn it back on from Companies.
        </p>
      )}
      </div>
      <div className="details-col">
      <ResumePanel job={job} />
      <RecruiterPanel job={job} onMessage={onMessage} />
      <PeoplePanel job={job} />
      <JobReminder job={job} />
      <section className="sheet-section" aria-labelledby="notes-title">
        <h3 id="notes-title">Your notes</h3>
        <textarea value={notes} rows={4} aria-labelledby="notes-title" placeholder="Add a note"
          onChange={(e) => setNotes(e.target.value)} onBlur={() => notesChanged && onEdit({ notes })} />
        {notesChanged && <p className="hint" style={{ marginTop: 8 }}>Saved when you click outside the box.</p>}
      </section>
      <section className="sheet-section" aria-labelledby="desc-title">
        <h3 id="desc-title">Description</h3>
        {description.isLoading && <p className="hint">Loading the description</p>}
        <ErrorNote error={description.error} />
        {description.data && (description.data.text
          ? <div className="reading">{tidy(description.data.text)}</div>
          : <p className="hint">The description wasn't downloaded. Open the posting to read it.</p>)}
      </section>
      </div>
    </div>
  );
}

const RULE_NOTES = {
  meets: "You meet this, going by what you listed.",
  mismatch: "You didn't list this under Citizenship and work permits.",
  unknown: "Check whether this is you.",
} as const;
/** Rules about who may apply; the others (clearance, sponsorship) are not compared with your lists. */
const COMPARED = new Set(["citizens_only", "citizen_or_resident", "us_person", "authorized"]);

/** Who may apply: each rule, how it compares with your own lists, and the words it was read from. */
function WorkRules({ rules }: { rules: WorkRule[] }) {
  return (
    <ul className="work-rules">
      {rules.map((r) => (
        <li key={`${r.id}-${(r.countries ?? []).join()}`}>
          {r.label}.
          {COMPARED.has(r.id) && <span className="quiet"> {RULE_NOTES[r.status ?? "unknown"]}</span>}
          {r.quote && <q className="quiet">{r.quote}</q>}
        </li>
      ))}
    </ul>
  );
}

// ------------------------------------------------------------------ Claude and people you know

const REQ: Record<string, { icon: string; word: string }> = {
  MET: { icon: "check", word: "Have it" }, PARTIAL: { icon: "dash", word: "Partly" }, MISSING: { icon: "close", word: "Missing" },
};

function useDetails(job: Job) {
  return useQuery({
    queryKey: ["job-details", job.key, job.fit?.score, job.tailored, job.connections],
    queryFn: () => api<JobDetailsData>(`jobs/details?key=${encodeURIComponent(job.key)}`),
  });
}

const SCORE_AT_ONCE = 20;

/** Matches with no fit score: one button to score the newest ones, with what it costs shown. */
export function ScoreUnscored() {
  const ai = useAi();
  const client = useQueryClient();
  const consent = useClaudeConsent();
  const [busy, setBusy] = useState(false);
  const a = ai.data;
  if (!a || !a.key_set || !a.unscored || a.scoring) {
    return a?.scoring ? <p className="notice info score-unscored"><Icon name="info" size={20} /><span>Scoring your matches. Fit scores appear as each one finishes.</span></p> : null;
  }
  const left = a.limit ? Math.max(0, a.limit - a.used) : Infinity;
  const count = Math.min(SCORE_AT_ONCE, a.unscored, left);
  async function score() {
    if (!(await consent.ensure())) return;
    setBusy(true);
    try {
      const r = await send<{ queued: number }>(`jobs/fit/unscored?limit=${count}`, "POST");
      toast(`Scoring ${plural(r.queued, "match", "matches")}. Scores appear as each one finishes.`, "good");
      client.invalidateQueries({ queryKey: ["ai"] });
    } catch (e) {
      toast(e instanceof Error ? e.message : "Claude couldn't start. Try again in a minute.", "bad");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="notice info score-unscored">
      <Icon name="info" size={20} />
      <div>
        <span>{plural(a.unscored, "match has", "matches have")} no fit score yet.{" "}
          {count > 0 ? `Scoring the newest ${n(count)} uses ${n(count)} of your ${a.limit ? n(left) : "unlimited"} Claude requests left this month.`
            : "This month's Claude limit is used up; raise it in Settings, Connections."}{" "}
        {count > 0 && <button className="text-button" onClick={score} disabled={busy}>{busy ? "Starting" : `Score ${n(count)}`}</button>}</span>
      </div>
    </div>
  );
}

export function useAi() {
  return useQuery({ queryKey: ["ai"], queryFn: () => api<AiStatus>("ai"), staleTime: 30_000 });
}

function useClaude(job: Job, what: "fit" | "tailor") {
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  const consent = useClaudeConsent();
  async function run() {
    if (!(await consent.ensure())) return;
    setBusy(true);
    try {
      const result = await send<Fit | Tailored>(`jobs/${what}?key=${encodeURIComponent(job.key)}`, "POST");
      await client.invalidateQueries({ queryKey: ["jobs"] });
      client.invalidateQueries({ queryKey: ["ai"] });
      client.invalidateQueries({ queryKey: ["job-details", job.key] });
      if (what === "fit") {
        toast(`Fit scored for ${job.title}.`, "good");
      } else {
        const saved = result as Tailored;
        const name = (saved.pdf || saved.tex).split("/").pop() || saved.tex;
        const tip = saved.overleaf || saved.problem;
        toast(
          tip
            ? `Tailored resume saved for ${job.company} as ${name}. ${tip}`
            : `Tailored resume saved for ${job.company} as ${name}.`,
          tip && !saved.pdf ? "bad" : "good",
          {
            label: saved.pdf ? "Open PDF" : "Open resume",
            run: () => {
              send("files/open", "POST", { path: saved.pdf || saved.tex })
                .catch((e) => toast(e instanceof Error ? e.message : "That file didn't open.", "bad"));
            },
          },
        );
      }
    } catch (e) {
      toast(e instanceof Error ? e.message : "Claude couldn't do that. Try again in a minute.", "bad");
    } finally {
      setBusy(false);
    }
  }
  return { busy, run, dialog: consent.dialog };
}

export function FitPanel({ job }: { job: Job }) {
  const details = useDetails(job);
  const ai = useAi();
  const { busy, run, dialog } = useClaude(job, "fit");
  const fit = details.data?.fit;
  if (!job.fit && !fit && ai.data && !ai.data.key_set) {
    // Phase 2 UX (08 Task 1): with no AI set up, one line where fit would help, instead of a disabled button and a paragraph.
    return (
      <section className="sheet-section fit-unset" aria-labelledby="fit-title">
        <p className="eyebrow" id="fit-title">Fit for you</p>
        <p className="t-body-s secondary">
          Add an AI to score how well this job fits your resume.{" "}
          <button type="button" className="text-button" onClick={() => go("settings", { tab: "connections" })}>Set up in Settings</button>
        </p>
      </section>
    );
  }
  return (
    <section className="sheet-section" aria-labelledby="fit-title">
      {dialog}
      <div className="fit-head">
        <div>
          <p className="eyebrow" id="fit-title">Fit for you</p>
          {job.fit ? (
            <p className="fit-score"><span className="t-display-m">{job.fit.score}</span><FitBadge fit={job.fit} score={false} /></p>
          ) : <p className="t-title-s" style={{ marginTop: 8 }}>Not scored yet</p>}
        </div>
        <button className="button small" onClick={run} disabled={busy || ai.isPending || (ai.data ? !ai.data.key_set : false)}>
          {busy ? "Reading the posting" : fit ? "Score again" : "Score my fit"}
        </button>
      </div>
      {fit ? (
        <>
          <p className="t-body-s secondary">{fit.summary}</p>
          {fit.requirements.length > 0 && (
            <ul className="reqs">
              {fit.requirements.map((r) => (
                <li key={r.text} className={`req req-${r.status.toLowerCase()}`}>
                  <Icon name={REQ[r.status].icon} />
                  <span>{r.text}</span>
                  <span className="req-word">{REQ[r.status].word}</span>
                </li>
              ))}
            </ul>
          )}
          {fit.gaps.length > 0 && <p className="hint" style={{ marginTop: 16 }}>Gaps: {fit.gaps.join("; ")}</p>}
        </>
      ) : (
        <p className="hint">
          The active AI reads the posting and your resume and says Apply, Stretch or Skip, with what you have and what's missing.
        </p>
      )}
    </section>
  );
}

export function ResumePanel({ job }: { job: Job }) {
  const details = useDetails(job);
  const ai = useAi();
  const client = useQueryClient();
  const consent = useClaudeConsent();
  const convertState = useConvert();
  const converting = convertState.key === job.key;
  const queued = convertState.queuedKeys.includes(job.key);
  const t = details.data?.tailored;
  const open = (path: string, folder = false) =>
    send("files/open", "POST", { path, folder }).catch((e) => toast(e instanceof Error ? e.message : "That file didn't open.", "bad"));
  const ready = ai.data?.key_set && ai.data.resume_tex_found;
  const run = async () => {
    if (!(await consent.ensure())) return;
    await convertOne(job, {
      openSaved: (saved) => {
        send("files/open", "POST", { path: saved.pdf || saved.tex })
          .catch((e) => toast(e instanceof Error ? e.message : "That file didn't open.", "bad"));
      },
      after: async () => {
        await client.invalidateQueries({ queryKey: ["jobs"] });
        client.invalidateQueries({ queryKey: ["ai"] });
        client.invalidateQueries({ queryKey: ["job-details", job.key] });
      },
    });
  };
  return (
    <section className="sheet-section" aria-labelledby="resume-title">
      {consent.dialog}
      <h3 id="resume-title">Tailored resume</h3>
      {t ? (
        <>
          <p className="t-body-s secondary">Made {new Date(t.at).toLocaleDateString()}
            {t.provider || t.model ? <> with {[t.provider, t.model].filter(Boolean).join(" · ")}</> : null}. {t.notes}</p>
          <p className="hint saved-path">Saved as <code>{t.tex}</code>{t.pdf ? <> and <code>{t.pdf}</code></> : null}
            {t.pages ? <> · {t.pages} page{t.pages === 1 ? "" : "s"}</> : null}</p>
          <div className="file-actions">
            {t.pdf && <button className="button small" onClick={() => open(t.pdf!)}>Open the PDF</button>}
            <button className="button small" onClick={() => open(t.tex)}>Open the .tex</button>
            <button className="text-button" onClick={() => open(t.tex, true)}>Show in folder</button>
          </div>
          {t.problem && <p className="hint" style={{ marginTop: 16 }}>{t.problem}</p>}
          {t.numbers_to_find.length > 0 && (
            <div className="numbers" style={{ marginTop: 16 }}>
              <p className="hint">Numbers that would make it stronger, if you have them:</p>
              <ul>{t.numbers_to_find.map((x) => <li key={x}>{x}</li>)}</ul>
            </div>
          )}
          {t.pdf && <p className="hint" style={{ marginTop: 16 }}>Outreach attaches this PDF for {job.company}.</p>}
        </>
      ) : (
        <p className="hint">
          {ai.data && !ai.data.resume_tex_found
            ? "Upload your LaTeX resume (.tex) in Search setup, and the active AI retargets headline and skills for this posting, and sets the header location to the posting city that matches your Places. A remote posting keeps your uploaded locations."
            : "The active AI keeps your uploaded page count and bullet wording, retargets headline and skills for this posting, sets the header location to the posting city that matches your Places, and saves a .tex. A remote posting keeps your uploaded locations. Pathfinder compiles the PDF when LaTeX is installed."}
        </p>
      )}
      <div className="file-actions convert-actions">
        <BlockedAction
          pending={ai.isPending}
          blocked={Boolean(ai.data && !ready)}
          className="button small"
          label={ai.data && !ai.data.resume_tex_found ? "Tailor resume needs your .tex resume" : "Tailor resume needs an active AI"}
          reason={ai.data && !ai.data.resume_tex_found
            ? "Pathfinder tailors your LaTeX resume to each job. Upload it once in Search setup."
            : "Tailor resume needs an active AI. Set one under Settings, Connections."}
          actionLabel={ai.data && !ai.data.resume_tex_found ? "Add resume" : "Add key"}
          onAction={() => go("settings", { tab: ai.data && !ai.data.resume_tex_found ? "jobs" : "keys" })}
          onClick={() => { if (!converting && !queued) void run(); }}
        >
          {converting ? "Tailoring" : queued ? "Queued" : t ? "Tailor again" : "Tailor resume"}
        </BlockedAction>
        {converting && <LineProgress share={null} label="Writing your resume" />}
      </div>
    </section>
  );
}

export function PeoplePanel({ job }: { job: Job }) {
  const details = useDetails(job);
  const people = details.data?.people ?? [];
  if (!job.connections || !people.length) return null;
  return (
    <section className="sheet-section" aria-labelledby="people-title">
      <h3 id="people-title">People you know at {job.company}</h3>
      <ul className="people-list">
        {people.map((p) => (
          <li key={p.url || p.first + p.last}>
            {p.url ? <External href={p.url}>{p.first} {p.last}</External> : `${p.first} ${p.last}`}
            <span className="quiet"> {p.position}</span>
          </li>
        ))}
      </ul>
      <p className="hint" style={{ marginTop: 16 }}>A referral from someone you know beats a cold application. Ask before the recruiter email.</p>
    </section>
  );
}

