import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, send, type Job } from "../api";
import { APP_NAME } from "../brand";
import { toast } from "../live";
import { ErrorNote } from "./bits";
import { Button } from "./ui/button";

type Included = { feature: string; included: boolean; limit: number | null; used: number; resets_at: string | null };
type AccountInfo = {
  available: boolean; deleted?: boolean; signing_in?: boolean; signed_in?: boolean; problem?: string; offline?: boolean; waking?: boolean; keeps?: boolean;
  profile?: { display_name: string; email: string | null; plan: string; plan_source: string; plan_state?: string; plan_ends_at: string | null; features: Included[];
    background?: string; mail?: string } | null;
  options?: { product: string; kind: string }[];
};

/** Nothing about accounts shows unless this copy has an account service (jobwatcher/account.py). */
export const useAccount = () => useQuery({
  queryKey: ["account"], queryFn: () => api<AccountInfo>("account"), staleTime: 60_000, retry: false, refetchOnWindowFocus: true,
  refetchInterval: (q) => (q.state.data?.signing_in ? 1500 : q.state.data?.waking ? 5000 : false),
});

const day = (iso: string) => new Date(iso).toLocaleDateString(undefined, { dateStyle: "long" });
const FEATURES: Record<string, string> = { "cloud.reminders": "Email reminders", "cloud.inbox": "Jobs saved from your browser" };

const HELD: Record<string, string> = { subscription: "Subscription", pass: "One-time pass", grant: "Included for you" };
type Profile = NonNullable<AccountInfo["profile"]>;
/** A test service isn't always at work. Said wherever someone could otherwise wait for something that nothing will send. */
const notice = (p: Profile) => [p.background === "delayed" && "Payments and reminders aren't being handled right now. They are kept, and handled when the service runs again.",
  p.mail === "simulated" && "This is a test service, so reminder emails are only simulated."].filter(Boolean).join(" ");
/** What the service says the account holds. An older service sends no state, so the source has to do. */
function plan(p: Profile): string {
  const held = p.plan_source ? HELD[p.plan_source] ?? "Paid" : "Free";
  if (p.plan_state === "payment_problem") return `${held}. The last payment didn't go through.`;
  return p.plan_state === "ended" && !p.plan_source ? "Free. What you had before has ended." : held;
}

export function AccountPanel() {
  const client = useQueryClient();
  const account = useAccount();
  const [busy, setBusy] = useState(false);
  const [sure, setSure] = useState(false);
  const a = account.data;
  useEffect(() => { if (!a?.signed_in) setSure(false); }, [a?.signed_in]);
  const retry = <Button type="button" variant="outline" onClick={() => void account.refetch()} loading={account.isFetching} disabled={account.isFetching}>Try again</Button>;
  if (!a) return account.error ? <section className="card settings-section"><ErrorNote error={account.error} /><div className="card-foot">{retry}</div></section>
    : <p role="status">Loading your account</p>;
  if (!a.available) return <p>This copy of {APP_NAME} has no account service. Everything in it works without one.</p>;
  async function act(path: string, body: object = {}, done = "") {
    setBusy(true);
    try {
      await send(`account/${path}`, "POST", body);
      if (done) toast(done, "good");
    } catch (error) {
      toast(error instanceof Error ? error.message : "That didn't work.", "bad");
    } finally {
      setBusy(false);
      void client.invalidateQueries({ queryKey: ["account"] });
    }
  }
  async function copyData() {
    try {
      await navigator.clipboard.writeText(JSON.stringify(await api("account/export"), null, 2));
      toast("Copied everything the account service stores about you.", "good");
    } catch (error) {
      toast(error instanceof Error ? error.message : "Couldn't copy it.", "bad");
    }
  }
  const p = a.profile;
  return (
    <section className="card settings-section" aria-labelledby="sec-account">
      <h2 id="sec-account">{a.signed_in ? "Your account" : a.signing_in ? "Signing in" : "Sign in"}</h2>
      <p className="hint section-lead">Optional. {APP_NAME} finds and tracks jobs without an account, and your jobs, resume and keys stay on this computer.</p>
      <ErrorNote error={account.error} />
      {a.problem && <p role="status">{a.problem}</p>}
      {a.signing_in ? (
        <>
          <p role="status">Finish signing in in your browser.</p>
          <div className="card-foot"><Button type="button" variant="outline" onClick={() => act("cancel")}>Cancel</Button></div>
        </>
      ) : a.deleted ? (
        <>
          <p role="status">You deleted this account. You can start a new, empty one with the same sign-in.</p>
          <div className="card-foot">
            <Button type="button" onClick={() => act("start-again", {}, "Started a new account.")} disabled={busy}>Start a new account</Button>
            <Button type="button" variant="outline" onClick={() => act("sign-out", {}, "Signed out.")} disabled={busy}>Sign out</Button>
          </div>
        </>
      ) : !a.signed_in ? (
        <>
          <div className="card-foot"><Button type="button" onClick={() => act("sign-in")} disabled={busy}>Sign in</Button></div>
          <p className="hint" style={{ marginTop: 16 }}>Opens your browser. {a.keeps ? "This computer's password store keeps you signed in."
            : "This computer has no password store, so you'll sign in again each time you open the app."}</p>
        </>
      ) : !p ? (
        <div className="card-foot">{retry}<Button type="button" variant="outline" onClick={() => act("sign-out", {}, "Signed out.")} disabled={busy}>Sign out</Button></div>
      ) : (
        <>
          {a.offline && <p className="hint">This is what your account held when it last answered.</p>}
          {!a.offline && notice(p) && <p role="status">{notice(p)}</p>}
          <dl className="facts">
            <div><dt>Plan</dt><dd>{plan(p)}</dd></div>
            <div><dt>Signed in as</dt><dd>{p.display_name || p.email || "you"}{p.display_name && p.email && <span className="quiet"> ({p.email})</span>}</dd></div>
            {p.features.filter((f) => f.included && FEATURES[f.feature]).map((f) => (
              <div key={f.feature}><dt>{FEATURES[f.feature]}</dt>
                <dd>{f.limit == null ? "Included" : `${Math.max(0, f.limit - f.used)} of ${f.limit} left`}
                  {f.limit != null && f.resets_at && <span className="quiet"> until {day(f.resets_at)}</span>}</dd></div>
            ))}
            {p.plan_ends_at && <div><dt>{p.plan_source === "subscription" ? "Current period ends" : "Ends"}</dt><dd>{day(p.plan_ends_at)}</dd></div>}
          </dl>
          <div className="card-foot">
            {a.offline && retry}
            {p.plan_source === "" && p.plan_state !== "payment_problem" && (a.options ?? []).map((o) => (
              <Button key={o.product} type="button" onClick={() => act("buy", { product: o.product })} disabled={busy}>
                {o.kind === "subscription" ? "See the subscription" : "See the one-time pass"}
              </Button>
            ))}
            {!a.offline && (p.plan_source === "subscription" || p.plan_state === "payment_problem") && <Button type="button" variant={p.plan_state === "payment_problem" ? "default" : "outline"} onClick={() => act("manage")} disabled={busy}>{p.plan_state === "payment_problem" ? "Fix the payment" : "Manage subscription"}</Button>}
            <Button type="button" variant="outline" onClick={() => act("sign-out", {}, "Signed out.")} disabled={busy}>Sign out</Button>
          </div>
          {p.plan_source === "" && (a.options ?? []).length > 0 && <p className="hint">Opens the payment page in your browser. It shows the price before you pay.</p>}
          {!a.offline && <SavedInBrowser />}
          <details style={{ marginTop: 24 }}>
            <summary>Your data and other computers</summary>
            <div className="card-foot">
              <Button type="button" variant="outline" size="sm" onClick={copyData}>Copy my account data</Button>
              <Button type="button" variant="outline" size="sm" onClick={() => act("sign-out", { everywhere: true }, "Signed out everywhere.")} disabled={busy}>Sign out everywhere</Button>
              <Button type="button" variant={sure ? "destructive" : "outline"} size="sm" onClick={() => (sure ? act("delete", { sure: true }, "Account deleted.") : setSure(true))} disabled={busy}>
                {sure ? "Yes, delete my account" : "Delete account"}
              </Button>
            </div>
            {sure && <p className="hint" role="status" style={{ marginTop: 12 }}>This deletes the account and what it includes. It can't be undone. Your jobs and settings on this computer stay.</p>}
          </details>
        </>
      )}
    </section>
  );
}

type Reminder = { id: string; title: string; url: string | null; at: string; zone: string; due_at: string; state: string; version: number };
const ZONE = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
const local = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
const tomorrow = () => { const d = new Date(); d.setDate(d.getDate() + 1); d.setHours(9, 0, 0, 0); return local(d); };
const moment = (r: Reminder) => new Date(r.due_at).toLocaleString(undefined, { dateStyle: "full", timeStyle: "short" });
const NOT_SENT: Record<string, string> = {
  no_access: "It wasn't sent, because your account no longer included reminders.", missed: "It wasn't sent, because the service was down for too long.",
  failed: "It wasn't sent, because the email service refused it.",
};

/** An email at a time you choose, also when this computer is off. Only for people whose account includes it, or who still have one waiting. */
export function JobReminder({ job }: { job: Job }) {
  const client = useQueryClient();
  const account = useAccount();
  const p = account.data?.signed_in ? account.data.profile : undefined;
  const list = useQuery({ queryKey: ["account", "reminders"], queryFn: () => api<{ reminders: Reminder[] }>("account/reminders"), enabled: !!p, staleTime: 60_000, retry: false });
  const [at, setAt] = useState(tomorrow);
  const [id, setId] = useState(() => crypto.randomUUID());
  const [moving, setMoving] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  useEffect(() => { setError(undefined); setMoving(false); setAt(tomorrow()); setId(crypto.randomUUID()); }, [job.key]);
  const mine = (list.data?.reminders ?? []).filter((r) => r.url === job.url);
  const waiting = mine.find((r) => r.state === "scheduled");
  const last = mine.find((r) => r.state !== "scheduled" && r.state !== "cancelled");
  const included = p?.features.some((f) => f.feature === "cloud.reminders" && f.included);
  if (!p || (!included && !waiting)) return null;
  async function run(path: string, body: object, done: string) {
    setBusy(true);
    setError(undefined);
    try {
      await send(`account/reminders${path}`, "POST", body);
      toast(done, "good");
      setMoving(false);
      setId(crypto.randomUUID());  // only now: trying again after a lost answer must not make a second one
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
      void client.invalidateQueries({ queryKey: ["account"] });
    }
  }
  const field = `remind-${job.key}`;
  return (
    <section className="sheet-section" aria-labelledby="remind-title">
      <h3 id="remind-title">Email reminder</h3>
      <ErrorNote error={error ?? list.error} />
      {waiting && !moving ? (
        <>
          <p>{moment(waiting)}</p>
          <div className="card-foot">
            {included && <Button type="button" variant="outline" size="sm" onClick={() => { setAt(waiting.at); setMoving(true); }}>Change the time</Button>}
            <Button type="button" variant="outline" size="sm" disabled={busy} onClick={() => run("/cancel", { id: waiting.id }, "Reminder cancelled.")}>Cancel reminder</Button>
          </div>
        </>
      ) : (
        <form onSubmit={(e) => {
          e.preventDefault();
          void run("", { id: waiting?.id ?? id, key: job.key, at, zone: ZONE, ...(waiting ? { version: waiting.version } : {}) }, "Reminder set.");
        }}>
          {last && <p className="hint">{NOT_SENT[last.state] ?? `The last one was sent on ${moment(last)}.`}</p>}
          <label htmlFor={field}>When</label>
          <div className="card-foot" style={{ marginTop: 8 }}>
            <input id={field} type="datetime-local" required value={at} min={local(new Date())} aria-describedby={`${field}-hint`} onChange={(e) => setAt(e.target.value)} />
            <Button type="submit" size="sm" loading={busy} disabled={busy}>{waiting ? "Save the new time" : "Set reminder"}</Button>
            {waiting && <Button type="button" variant="outline" size="sm" onClick={() => setMoving(false)}>Keep the old time</Button>}
          </div>
          <p className="hint" id={`${field}-hint`} style={{ marginTop: 8 }}>
            {notice(p) ? `${notice(p)} ` : ""}{p.email ? `Goes to ${p.email}, also when this computer is off. ` : ""}Your account gets this job's title, company and link. Your resume and notes stay here.
          </p>
        </form>
      )}
    </section>
  );
}

/** Jobs saved with the browser extension wait in the account until you bring them in. */
function SavedInBrowser() {
  const client = useQueryClient();
  const saved = useQuery({ queryKey: ["account", "saved"], queryFn: () => api<{ count: number }>("account/saved"), staleTime: 60_000, retry: false });
  const [busy, setBusy] = useState(false);
  const count = saved.data?.count ?? 0;
  if (!count) return null;
  async function collect() {
    setBusy(true);
    try {
      const got = await send<{ added: number; known: number }>("account/saved/collect", "POST", {});
      toast([got.added ? `Added ${got.added} to Jobs, under Interested.` : "", got.known ? `${got.known} you already had.` : ""].filter(Boolean).join(" ") || "Nothing to add.", "good");
      void client.invalidateQueries({ queryKey: ["jobs"] });
    } catch (e) {
      toast(e instanceof Error ? e.message : "That didn't work. Anything not added yet is still in your account.", "bad");
    } finally {
      setBusy(false);
      void client.invalidateQueries({ queryKey: ["account"] });
    }
  }
  return (
    <div style={{ marginTop: 24 }}>
      <p>{count === 1 ? "1 job you saved in your browser is waiting." : `${count} jobs you saved in your browser are waiting.`}</p>
      <div className="card-foot"><Button type="button" size="sm" onClick={collect} loading={busy} disabled={busy}>Add to my jobs</Button></div>
    </div>
  );
}
