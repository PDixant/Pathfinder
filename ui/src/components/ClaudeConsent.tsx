import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useQueryClient } from "@tanstack/react-query";
import { api, send, type AiStatus } from "../api";
import { External } from "./bits";

const PROVIDER: Record<string, { name: string; recipient: string; terms?: string; local?: boolean }> = {
  anthropic: { name: "Claude", recipient: "Anthropic", terms: "https://www.anthropic.com/legal/privacy" },
  gemini: { name: "Gemini", recipient: "Google", terms: "https://policies.google.com/privacy" },
  openai: { name: "OpenAI", recipient: "OpenAI", terms: "https://openai.com/policies/privacy-policy" },
  ollama: { name: "Ollama", recipient: "the local Ollama model on this computer", local: true },
};

function providerCopy(provider?: string, remoteHost?: string | null) {
  if (provider === "ollama" && remoteHost) {
    return { name: "Ollama", recipient: `the Ollama server at ${remoteHost}, which is another computer`, local: true };
  }
  return PROVIDER[provider ?? ""] ?? { name: "the active AI", recipient: "the active AI provider" };
}

/** Before the first AI request: exactly what goes to the active provider, and an OK that's asked once.
 *  `ensure()` resolves true when it's fine to send (already agreed, or agreed now). */
export function useClaudeConsent() {
  const client = useQueryClient();
  const [pending, setPending] = useState<null | ((ok: boolean) => void)>(null);
  const [status, setStatus] = useState<AiStatus | null>(null);

  async function ensure(): Promise<boolean> {
    try {
      const next = await client.fetchQuery({ queryKey: ["ai"], queryFn: () => api<AiStatus>("ai"), staleTime: 5_000 });
      setStatus(next);
      if (next.consented) return true;
    } catch {
      // can't tell: ask, and the server checks again anyway
    }
    return new Promise<boolean>((resolve) => setPending(() => resolve));
  }

  async function answer(ok: boolean) {
    if (ok) {
      try {
        await send("ai/consent", "POST");
        await client.invalidateQueries({ queryKey: ["ai"] });
      } catch {
        ok = false;
      }
    }
    pending?.(ok);
    setPending(null);
  }

  const dialog = pending ? createPortal(<ConsentDialog status={status} onAnswer={answer} />, document.body) : null;
  return { ensure, dialog };
}

function ConsentDialog({ status, onAnswer }: { status: AiStatus | null; onAnswer: (ok: boolean) => void }) {
  const yes = useRef<HTMLButtonElement>(null);
  const copy = providerCopy(status?.provider, status?.remote_host);
  useEffect(() => {
    yes.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onAnswer(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onAnswer]);
  return (
    <div className="scrim" onClick={(e) => e.target === e.currentTarget && onAnswer(false)}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="consent-title">
        <h2 id="consent-title">Before anything goes to {copy.name}</h2>
        <p>
          {copy.local
            ? `When you ask for ${copy.name} help, Pathfinder sends the relevant items below to ${copy.recipient}. This does not turn on automatic scoring.`
            : `When you ask for ${copy.name} help, Pathfinder sends the relevant items below to ${copy.recipient} using your own API key. This does not turn on automatic scoring.`}
        </p>
        <ul className="consent-list">
          <li>The job posting: its title, company and description</li>
          <li>Your <code>about_me.md</code></li>
          <li>For fit scores and email drafts, <code>resume.pdf</code>. For tailored resumes, <code>resume.tex</code> and your resume rules</li>
          <li>For email drafts, each person's name, email and role</li>
          <li>For follow-up drafts, the original email's subject and body</li>
        </ul>
        <p>
          Nothing else on your computer is sent.{" "}
          {copy.terms ? (
            <>
              {copy.recipient} handles it under{" "}
              <External href={copy.terms}>its own terms</External>.{" "}
            </>
          ) : null}
          This is asked once; changing the active AI or removing its key stops it.
        </p>
        <div className="card-foot" style={{ marginTop: 28 }}>
          <button ref={yes} className="button primary" onClick={() => onAnswer(true)}>Send to {copy.name}</button>
          <button className="text-button" onClick={() => onAnswer(false)}>Not now</button>
        </div>
      </div>
    </div>
  );
}
