import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useQuery } from "@tanstack/react-query";
import { api, send, type Draft, type Job, type HunterCredits, type ContactPerson, type Guesses, type JobRecruiter } from "../api";
import { ago, day, n, plural } from "../format";
import { toast } from "../live";
import { go } from "../router";
import { attempt, DraftForm, ExecutiveNote, useRefresh } from "../screens/Outreach";
import { ErrorNote, External, Icon, Skeleton, Spinner } from "./bits";
import { BlockedAction } from "./BlockedAction";
import { useClaudeConsent } from "./ClaudeConsent";

const copyEmail = (email: string) =>
  navigator.clipboard.writeText(email).then(() => toast(`${email} copied.`, "good"), () => toast(`Copying didn't work. The address is ${email}`, "bad"));

const roleOf = (p: { position: string; kind: string }) => p.position || p.kind;

/** How far to trust an address, in plain words. */
function trust(p: { source: ContactPerson["source"]; verification: string }) {
  if (p.source === "posting") return "from the job posting";
  const checked: Record<string, string> = {
    valid: "checked, it works", invalid: "checked, it doesn't work", accept_all: "can't be confirmed: this company accepts mail to any address",
  };
  return checked[p.verification] ?? (p.source === "you" ? "not checked" : `found by Hunter, ${p.verification}`);
}

/** The Jobs table: copy the address or write to them. Before anyone is looked up, one button opens the same window. */
export function RecruiterCell({ job, onMessage }: { job: Job; onMessage: () => void }) {
  const credits = useQuery({ queryKey: ["hunter-credits"], queryFn: () => api<HunterCredits>("outreach/credits") });
  const r = job.recruiter;
  const missingKey = Boolean(credits.data && !credits.data.key_set);
  if (r?.state === "found") {
    return (
      <span className="recruiter-cell" title={`${r.name}, ${roleOf(r)}\n${r.email}`}>
        <button className="icon-button" onClick={() => copyEmail(r.email)} aria-label={`Copy ${r.name}'s email`}><Icon name="copy" size={18} /></button>
        <button className="icon-button" onClick={onMessage} aria-label={`Message ${r.name} about ${job.title}`}><Icon name="mail" size={18} /></button>
      </span>
    );
  }
  if (r?.state === "looking") {
    return <button className="recruiter-looking" onClick={onMessage} aria-label={`Looking for a recruiter at ${job.company}`}><Spinner />Looking</button>;
  }
  if (missingKey && !r) {
    return (
      <BlockedAction
        blocked
        className="text-button recruiter-find"
        label={`Find recruiter needs a Hunter key for ${job.company}`}
        reason="Find recruiter needs a Hunter key"
        actionLabel="Add key"
        onAction={() => go("settings", { tab: "keys" })}
        onClick={onMessage}
      >
        <Icon name="people" size={16} />
        <span className="recruiter-label">Find recruiter</span>
      </BlockedAction>
    );
  }
  return (
    <button className="text-button recruiter-find" onClick={onMessage}
      aria-label={r ? `No recruiter found at ${job.company}: see other ways`
        : `Find recruiter at ${job.company}`}>
      <Icon name="people" size={16} />
      <span className="recruiter-label">{r ? "None found" : "Find recruiter"}</span>
    </button>
  );
}

/** Above the table while lookups run: how many are left, and that nothing has to wait for them. */
export function LookingUp({ jobs }: { jobs: Job[] }) {
  const left = new Set(jobs.filter((j) => j.recruiter?.state === "looking").map((j) => j.company)).size;
  return (
    <div role="status">
      {left > 0 && <p className="looking-up"><Spinner />Finding recruiters at {plural(left, "company", "companies")}. Keep browsing: each one appears here when it's ready.</p>}
    </div>
  );
}

const companiesOf = (jobs: Job[]) => [...new Set(jobs.map((j) => j.company))];

/** Choosing who to look up: what's ticked, what it costs, and what to do next. With nothing ticked,
 *  it offers to tick the best recent matches, as many as fits today's share of the month's credits. */
export function PickBar({ shown, picked, setPicked, onConvertPicked, converting, convertBlocked, missingTex }: {
  shown: Job[]; picked: Job[]; setPicked: (keys: string[]) => void;
  /** Convert a LaTeX resume for each ticked job. Optional so other screens can omit it. */
  onConvertPicked?: (jobs: Job[]) => Promise<void>;
  converting?: boolean;
  convertBlocked?: boolean;
  missingTex?: boolean;
}) {
  const credits = useQuery({ queryKey: ["hunter-credits"], queryFn: () => api<HunterCredits>("outreach/credits") });
  const refresh = useRefresh();
  const [busy, setBusy] = useState(false);
  const c = credits.data;
  const byMatch = (a: Job, b: Job) => (b.rank?.score ?? 0) - (a.rank?.score ?? 0);
  const working = busy || Boolean(converting);
  if (!picked.length) {
    const newest = [...shown].filter((j) => j.open).sort((a, b) => (b.found || "").localeCompare(a.found || ""));
    const companies = companiesOf(newest);
    const count = Math.min(c?.today || companies.length, companies.length);
    if (!count) return null;
    return (
      <p className="pick-hint">
        Nothing ticked?{" "}
        <button className="text-button" onClick={() => setPicked(companies.slice(0, count).map((name) => newest.find((j) => j.company === name)!.key))}>
          Pick the newest job at each of the top {n(count)} companies
        </button>
      </p>
    );
  }

  const best = [...picked].sort(byMatch);
  const toFind = companiesOf(best.filter((j) => !j.recruiter));
  const ready = companiesOf(best.filter((j) => j.recruiter?.state === "found" && (!j.outreach || j.outreach === "Email")));
  const keys = best.map((j) => j.key);
  async function find() {
    setBusy(true);
    await attempt(() => send<{ queued: number }>("outreach/contacts/picked", "POST", { keys }));
    await refresh();
    setBusy(false);
  }
  async function draft() {
    setBusy(true);
    const r = await attempt(() => send<{ made: number; first: string | null }>("outreach/drafts/picked", "POST", { keys }));
    setBusy(false);
    await refresh();
    if (!r) return;
    if (!r.made) { toast("You already have a draft for, or wrote to, everyone you picked."); return; }
    setPicked([]);
    toast(`${plural(r.made, "draft")} ready. Review and send each one yourself.`, "good");
    go("outreach", r.first ? { c: r.first } : undefined);
  }
  return (
    <div className="pick-bar" role="region" aria-label="Picked jobs">
      <span><strong>{n(picked.length)} picked</strong></span>
      {onConvertPicked && (
        <BlockedAction
          blocked={Boolean(convertBlocked)}
          className="button small primary"
          label={missingTex ? "Convert needs your .tex resume" : "Convert needs an active AI"}
          reason={missingTex
            ? "Pathfinder tailors your LaTeX resume to each job. Upload it once in Settings, Which jobs."
            : "Convert needs an active AI. Set one under Settings, Keys."}
          actionLabel={missingTex ? "Add resume" : "Add key"}
          onAction={() => go("settings", { tab: missingTex ? "jobs" : "keys" })}
          onClick={() => { if (!busy) void onConvertPicked(best); }}
        >
          {converting ? "Queue resumes" : "Convert resumes"}
        </BlockedAction>
      )}
      {c && toFind.length > 0 && (c.key_set ? (
        <>
          <button className={`button small ${onConvertPicked ? "" : "primary"}`} onClick={find} disabled={working || toFind.length > c.left}>Find recruiters</button>
          <span className="hint">{toFind.length > c.left ? `You have ${n(c.left)} Hunter credits left this month. Pick fewer.`
            : `Up to ${n(toFind.length)} of your ${n(c.left)} credits left this month, one for each company.`}</span>
        </>
      ) : (
        <BlockedAction
          blocked
          className="button small"
          label="Find recruiters needs a Hunter key"
          reason="Find recruiters needs a Hunter key"
          actionLabel="Add key"
          onAction={() => go("settings", { tab: "keys" })}
          onClick={() => undefined}
        >
          Find recruiters
        </BlockedAction>
      ))}
      {c && ready.length > 0 && <button className={`button small ${toFind.length || onConvertPicked ? "" : "primary"}`} onClick={draft} disabled={working}>Draft {plural(ready.length, "email")}</button>}
      <button className="text-button pick-clear" onClick={() => setPicked([])} disabled={busy}>Clear</button>
    </div>
  );
}

/** The same person in the job's details, with their name and address in full. */
export function RecruiterPanel({ job, onMessage }: { job: Job; onMessage: () => void }) {
  const credits = useQuery({ queryKey: ["hunter-credits"], queryFn: () => api<HunterCredits>("outreach/credits") });
  const r = job.recruiter;
  const missingKey = Boolean(credits.data && !credits.data.key_set);
  return (
    <section className="sheet-section" aria-labelledby="recruiter-title">
      <h3 id="recruiter-title">Recruiter</h3>
      {r?.state === "found" ? (
        <>
          <p><strong>{r.name}</strong> <span className="quiet">{roleOf(r)}</span></p>
          <p className="t-body-s secondary recruiter-address">{r.email}, {trust(r)}</p>
          <div className="file-actions">
            <button className="button small" onClick={onMessage}>Message</button>
            <button className="text-button" onClick={() => copyEmail(r.email)}>Copy email</button>
          </div>
        </>
      ) : r?.state === "looking" ? (
        <p className="looking-up"><Spinner />Looking for a recruiter at {job.company}</p>
      ) : (
        <>
          <p className="hint">{missingKey
            ? "The Hunter key is missing, so Pathfinder cannot look people up. You can still add someone yourself."
            : r ? `Hunter found no recruiter or engineering lead at ${job.company}.` : `Nobody has been looked up at ${job.company} yet.`}</p>
          <div className="file-actions">
            {missingKey && !r ? (
              <BlockedAction
                blocked
                className="button small"
                label="Find recruiter needs a Hunter key"
                reason="Find recruiter needs a Hunter key"
                actionLabel="Add key"
                onAction={() => go("settings", { tab: "keys" })}
                onClick={onMessage}
              >
                Find recruiter
              </BlockedAction>
            ) : (
              <button className="button small" onClick={onMessage}>{r ? "Other ways to reach them" : "Find recruiter"}</button>
            )}
          </div>
        </>
      )}
    </section>
  );
}

/** Message: pick a person, start a draft, then edit it and open it in your own mail app. */
export function MessageDialog({ job, onClose }: { job: Job; onClose: () => void }) {
  const data = useQuery({
    queryKey: ["recruiter", job.key],
    queryFn: () => api<JobRecruiter>(`jobs/recruiter?key=${encodeURIComponent(job.key)}`),
    refetchInterval: (q) => (q.state.data?.looking ? 2000 : false),
  });
  const box = useRef<HTMLDivElement>(null);
  const consent = useClaudeConsent();
  const asking = Boolean(consent.dialog);
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    box.current?.focus();
    return () => before?.focus?.();
  }, []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (asking) return; // Claude's question is on top and takes Escape
      if (e.key === "Escape") { e.stopImmediatePropagation(); onClose(); }
      if (e.key !== "Tab" || !box.current) return;
      const stops = [...box.current.querySelectorAll<HTMLElement>("a[href], button:not(:disabled), input, textarea")];
      const edge = e.shiftKey ? stops[0] : stops[stops.length - 1];
      if (document.activeElement === edge || document.activeElement === box.current && e.shiftKey) {
        e.preventDefault();
        (e.shiftKey ? stops[stops.length - 1] : stops[0])?.focus();
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [onClose, asking]);
  return createPortal(
    <div className="scrim" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal message" role="dialog" aria-modal="true" aria-labelledby="message-title" ref={box} tabIndex={-1}>
        {consent.dialog}
        <header className="message-head">
          <div>
            <h2 id="message-title">Message {job.company}</h2>
            <p>About <strong>{job.title}</strong></p>
          </div>
          <button className="icon-button" onClick={onClose} aria-label="Close"><Icon name="close" size={20} /></button>
        </header>
        <ErrorNote error={data.error} />
        {data.data ? <Steps job={job} data={data.data} ensure={consent.ensure} /> : !data.error && <Skeleton height={180} />}
      </div>
    </div>,
    document.body,
  );
}

type Busy = "" | "find" | "write" | "start" | "change";

function Steps({ job, data, ensure }: { job: Job; data: JobRecruiter; ensure: () => Promise<boolean> }) {
  const refresh = useRefresh();
  const [busy, setBusy] = useState<Busy>("");
  const people = data.people;
  const [picked, setPicked] = useState("");
  const chosen = people.find((p) => p.email === picked) ?? people.find((p) => p.verification !== "invalid");

  async function step(what: Busy, path: string, body: object) {
    setBusy(what);
    await attempt(() => send<Draft | Draft[] | { ok: boolean }>(path, "POST", body));
    await refresh();
    setBusy("");
  }
  async function write() {
    if (chosen && (await ensure())) await step("write", "outreach/write", { company: data.company, key: job.key, emails: [chosen.email] });
  }

  if (data.drafts.length) {
    return <div className="message-drafts">{data.drafts.map((d, i) => <DraftForm key={d.id} d={d} gmail={data.gmail} first={i === 0} />)}
      <p className="hint">Nothing is sent from here. You send it from your own mail app, then press I sent it.</p></div>;
  }
  const left = Math.max(0, data.hunter.limit - data.hunter.used);
  return (
    <>
      {data.written.length > 0 && (
        <p className="notice info"><Icon name="info" size={20} /><span>You already wrote to {data.written.map((w) =>
          `${w.to_name || w.to_email} on ${day(w.sent)}${w.status === "replied" ? " (they replied)" : ""}`).join(", ")}.</span></p>
      )}
      {people.length > 0 && (
        <>
          <fieldset className="message-people">
            <legend>Who to write to</legend>
            {people.slice(0, 8).map((p) => (
              <PersonChoice key={p.email} p={p} on={p === chosen} onPick={() => setPicked(p.email)} busy={busy !== ""}
                onCheck={data.hunter.key_set && left >= 0.5 ? () => step("change", "jobs/recruiter/check", { key: job.key, email: p.email }) : undefined}
                onRemove={() => step("change", "jobs/recruiter/remove", { key: job.key, email: p.email })} />
            ))}
          </fieldset>
          {data.contacts && people.some((p) => p.source === "hunter") && (
            <p className="hint">
              {data.contacts.by_name
                ? `Hunter matched ${data.company} by name${data.contacts.domain ? ` and answered with ${data.contacts.domain}` : ""}. Check that's the right company.`
                : `Hunter looked at ${data.contacts.domain} ${ago(data.contacts.fetched)}.`}
            </p>
          )}
          <div className="write-row">
            <button className={data.writer ? "button" : "button primary"} disabled={busy !== "" || !chosen}
              onClick={() => step("start", "outreach/draft", { key: job.key, email: chosen!.email })}>
              {busy === "start" ? "Starting" : "Write it myself"}
            </button>
            {data.writer && (
              <button className="button primary" onClick={write} disabled={busy !== "" || !chosen}>{busy === "write" ? "Claude is writing, about 20 seconds" : "Write with Claude"}</button>
            )}
          </div>
        </>
      )}
      <section className="message-more" aria-label="Find someone else">
        {data.contacts ? (
          people.every((p) => p.source !== "hunter") && <p>Hunter found nobody at {data.contacts.domain || data.company}{data.contacts.error ? ` (${data.contacts.error})` : ""}.</p>
        ) : data.looking || busy === "find" ? (
          <p className="looking-up" role="status"><Spinner />Looking for a recruiter at {data.company}. You can close this and keep browsing.</p>
        ) : (
          <>
            {!people.length && <p>Nobody is known at {data.company} yet.</p>}
            {data.hunter.key_set ? (
              <div className="write-row">
                <button className={people.length ? "button" : "button primary"} disabled={busy !== "" || left < 1} onClick={() => step("find", "outreach/contacts", { company: data.company })}>
                  {people.length ? "Look for a recruiter too" : "Find a recruiter"}
                </button>
                <span className="hint">{left < 1 ? "This month's Hunter credits are used up." : `Uses 1 of your ${n(left)} Hunter credits left this month. Free if nobody is found.`}</span>
              </div>
            ) : (
              <p className="hint">The Hunter key is missing, so Pathfinder cannot look people up. <button className="text-button" onClick={() => go("settings", { tab: "keys" })}>Add a key</button></p>
            )}
          </>
        )}
        <Website key={data.domain ?? ""} data={data} busy={busy !== ""} onSave={(website) => step("change", "jobs/recruiter/website", { key: job.key, website })}
          onAgain={data.contacts && data.hunter.key_set && left >= 1 && data.domain !== data.contacts.domain
            ? () => step("find", "outreach/contacts", { company: data.company }) : undefined} />
        <AddPerson job={job} data={data} busy={busy !== ""} onAdd={async (body) => { await step("change", "jobs/recruiter/person", { key: job.key, ...body }); setPicked(body.email); }} />
      </section>
      <p className="linkedin-links">
        {data.linkedin.map((url, i) => <External key={url} href={url}>{i ? "Engineering managers on LinkedIn" : "Recruiters on LinkedIn"}</External>)}
      </p>
      {job.connections > 0 && <p className="hint">You know {plural(job.connections, "person", "people")} here. A referral usually beats a cold email.</p>}
    </>
  );
}

/** The company's website: it makes Hunter's match exact and is what an address is built on. */
function Website({ data, busy, onSave, onAgain }: { data: JobRecruiter; busy: boolean; onSave: (website: string) => void; onAgain?: () => void }) {
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(data.domain ?? "");
  if (!editing) {
    return (
      <p className="hint">
        {data.domain ? <>Their website: <strong>{data.domain}</strong>.</> : `Pathfinder doesn't know ${data.company}'s website, so Hunter has to go by the name.`}{" "}
        <button className="text-button" onClick={() => setEditing(true)}>{data.domain ? "Change" : "Add it"}</button>
        {onAgain && <>{" "}<button className="text-button" onClick={onAgain} disabled={busy}>Ask Hunter again with this website (1 credit)</button></>}
      </p>
    );
  }
  return (
    <form className="inline-form" onSubmit={(e) => { e.preventDefault(); onSave(value); }}>
      <label className="field-stack">{data.company}'s website
        <input value={value} onChange={(e) => setValue(e.target.value)} placeholder="acme.com" autoFocus spellCheck={false} />
      </label>
      <button className="button small" disabled={busy || !value.trim()}>Save</button>
      <button type="button" className="text-button" onClick={() => setEditing(false)}>Cancel</button>
    </form>
  );
}

/** You found someone on LinkedIn: type their name and Pathfinder works out the likely address, free. */
function AddPerson({ job, data, busy, onAdd }: {
  job: Job; data: JobRecruiter; busy: boolean; onAdd: (body: { name: string; position: string; email: string }) => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [position, setPosition] = useState("");
  const [email, setEmail] = useState(""); // set once you pick or type one; until then the likeliest is used
  const [asked, setAsked] = useState("");
  useEffect(() => {
    const t = window.setTimeout(() => setAsked(name.trim()), 250);
    return () => window.clearTimeout(t);
  }, [name]);
  const guesses = useQuery({
    queryKey: ["recruiter", "guess", job.key, data.domain, asked], enabled: open && asked.length > 1,
    queryFn: () => api<Guesses>(`jobs/recruiter/guess?${new URLSearchParams({ key: job.key, name: asked })}`),
  });
  const list = asked.length > 1 ? guesses.data?.addresses ?? [] : [];
  const address = email || list[0]?.email || "";
  const follows = list.find((g) => g.email === address)?.known;
  if (!open) return <p className="hint">Found someone yourself? <button className="text-button" onClick={() => setOpen(true)}>Work out their email from their name</button></p>;
  return (
    <form className="add-person" onSubmit={(e) => {
      e.preventDefault();
      onAdd({ name, position, email: address }).then(() => { setOpen(false); setName(""); setPosition(""); setEmail(""); });
    }}>
      <h3>Someone you found</h3>
      <div className="add-person-fields">
        <label className="field-stack">Name<input value={name} onChange={(e) => { setName(e.target.value); setEmail(""); }} placeholder="First and last name" autoFocus autoComplete="off" /></label>
        <label className="field-stack">Job title (optional)<input value={position} onChange={(e) => setPosition(e.target.value)} placeholder="Technical Recruiter" autoComplete="off" /></label>
        <label className="field-stack">Email
          <input value={address} onChange={(e) => setEmail(e.target.value)} list="likely-addresses" type="email" autoComplete="off" spellCheck={false}
            placeholder={data.domain ? "Worked out from the name" : "Add the website above, or type it"} />
          <datalist id="likely-addresses">{list.map((g) => <option key={g.email} value={g.email} />)}</datalist>
        </label>
      </div>
      {list.length > 0 && (
        <>
          <p className="hint">{follows ? `This follows how ${data.company} writes its addresses, but check it before you rely on it.`
            : "A guess. Pathfinder doesn't know this company's format yet, so it may bounce."} Other likely ones:</p>
          <p className="address-choices">{list.filter((g) => g.email !== address).slice(0, 4).map((g) => (
            <button type="button" key={g.email} className="text-button" onClick={() => setEmail(g.email)}>{g.email}</button>
          ))}</p>
        </>
      )}
      <div className="write-row">
        <button className="button small" disabled={busy || !name.trim() || !address}>Add {name.trim().split(" ")[0] || "them"}</button>
        <button type="button" className="text-button" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </form>
  );
}

function PersonChoice({ p, on, onPick, busy, onCheck, onRemove }: {
  p: ContactPerson; on: boolean; onPick: () => void; busy: boolean; onCheck?: () => void; onRemove: () => void;
}) {
  return (
    <div className="message-person">
      <label className={`person-choice ${on ? "is-on bracketed" : ""}`}>
        <input type="radio" name="message-person" checked={on} onChange={onPick} disabled={p.verification === "invalid"} />
        <span className="person">
          <strong>{p.name}</strong>
          <span className="secondary">{p.position || "Role unknown"}</span>
          <span className="person-tags">
            {p.executive && <ExecutiveNote />}
            <span>{p.name === p.email ? "" : `${p.email}, `}{trust(p)}</span>
          </span>
          {p.source === "you" && (
            <span className="person-actions">
              {p.verification === "not checked" && onCheck && <button className="text-button" onClick={onCheck} disabled={busy}>Check it (half a credit)</button>}
              <button className="text-button" onClick={onRemove} disabled={busy}>Remove</button>
            </span>
          )}
        </span>
      </label>
      <button className="icon-button" onClick={() => copyEmail(p.email)} aria-label={`Copy ${p.name}'s email`}><Icon name="copy" size={18} /></button>
    </div>
  );
}
