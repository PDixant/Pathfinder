import { useRef, useState, type DragEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, upload } from "../api";
import { Icon } from "../components/bits";
import { Button } from "../components/ui/button";
import { useRunActions } from "../components/RunControls";
import { n, when } from "../format";
import { toast } from "../live";

// Two uploads: PDF for skills / Match / emails, and .tex for Convert / Tailor.
// Each keeps its own file; replacing one does not remove the other.

type Kind = "pdf" | "tex";
type SavedFile = { name: string; saved: string } | null;
type Resume = { pdf: SavedFile; tex: SavedFile; skills: string[]; min_skills: number };

const SLOT: Record<Kind, {
  accept: string;
  label: string;
  empty: string;
  hint: string;
  upload: string;
  replace: string;
  input: string;
}> = {
  pdf: {
    accept: ".pdf,application/pdf",
    label: "PDF resume",
    empty: "No PDF yet",
    hint: "Used for skills, Match ranking, fit scores, and email attachments.",
    upload: "Upload PDF",
    replace: "Replace PDF",
    input: "PDF resume file",
  },
  tex: {
    accept: ".tex,application/x-tex,text/x-tex",
    label: "LaTeX resume (.tex)",
    empty: "No .tex yet",
    hint: "Needed for Tailor resume. The active AI rewrites this file for a posting.",
    upload: "Upload .tex",
    replace: "Replace .tex",
    input: "LaTeX resume file",
  },
};

function suffix(name: string): Kind | "" {
  const ext = name.split(".").pop()?.toLowerCase() ?? "";
  return ext === "pdf" || ext === "tex" ? ext : "";
}

export function ResumeUpload() {
  const client = useQueryClient();
  const pdfInput = useRef<HTMLInputElement>(null);
  const texInput = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState<Kind | null>(null);
  const [over, setOver] = useState<Kind | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const { start } = useRunActions();
  const resume = useQuery({ queryKey: ["resume"], queryFn: () => api<Resume>("resume") });
  const r = resume.data;

  async function choose(kind: Kind, file: File | undefined) {
    if (!file) return;
    const gotKind = suffix(file.name);
    if (gotKind !== kind) {
      setProblem(kind === "pdf"
        ? "Choose a PDF for this upload. Use the LaTeX box below for a .tex file."
        : "Choose a .tex file to tailor. Use the PDF box above for your PDF resume.");
      return;
    }
    setBusy(kind);
    setProblem(null);
    try {
      const got = await upload<Resume & { kind: Kind; found: string[]; readable: boolean; years_offer?: number | null }>(
        `resume?filename=${encodeURIComponent(file.name)}`, file);
      client.setQueryData(["resume"], got);
      for (const key of ["settings", "ai", "jobs", "found-on-google", "summary"]) {
        client.invalidateQueries({ queryKey: [key] });
      }
      if (got.kind === "pdf" && got.found.length) {
        toast(`PDF saved, and ${n(got.found.length)} skills read from it.`, "good",
          { label: "Re-filter now", run: () => { start("refilter"); } });
      }
      if (got.years_offer) {
        toast(`Your resume looks like about ${n(got.years_offer)} years of experience. Set that in Search setup if it is right.`, "info",
          { label: "Open years", run: () => { window.location.hash = "#/settings?tab=jobs"; } });
      } else if (got.kind === "pdf" && !got.readable) {
        setProblem("PDF saved, but no skills could be read from it. If it's a scan or a picture, export it again as text, or add your skills below.");
      } else if (got.kind === "tex") {
        toast(got.found.length && !r?.skills.length
          ? `LaTeX resume saved, and ${n(got.found.length)} skills read from it.`
          : "LaTeX resume saved for Tailor resume.", "good");
      }
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "That didn't upload. Try again.");
    } finally {
      setBusy(null);
      const input = kind === "pdf" ? pdfInput.current : texInput.current;
      if (input) input.value = "";
    }
  }

  function drop(kind: Kind, e: DragEvent) {
    e.preventDefault();
    setOver(null);
    if (!busy) void choose(kind, e.dataTransfer.files?.[0]);
  }

  function slot(kind: Kind) {
    const s = SLOT[kind];
    const file = kind === "pdf" ? r?.pdf : r?.tex;
    const input = kind === "pdf" ? pdfInput : texInput;
    const waiting = busy === kind;
    return (
      <div
        className={`resume-drop ${over === kind ? "is-over" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setOver(kind); }}
        onDragLeave={() => setOver((cur) => (cur === kind ? null : cur))}
        onDrop={(e) => drop(kind, e)}
      >
        <div>
          <p className="resume-slot-label">{s.label}</p>
          <p className="resume-now">
            {file
              ? <><Icon name="check" /> {file.name}, saved {when(file.saved)}</>
              : r ? s.empty : ""}
          </p>
          <p className="hint">
            {kind === "pdf" && file && !r?.skills.length
              ? "Upload it again here and Pathfinder reads your skills from it."
              : s.hint}
          </p>
        </div>
        <input
          ref={input}
          type="file"
          accept={s.accept}
          hidden
          aria-label={s.input}
          onChange={(e) => choose(kind, e.target.files?.[0])}
        />
        <Button
          type="button"
          variant={file ? "outline" : "default"}
          size={file ? "sm" : "default"}
          disabled={Boolean(busy)}
          onClick={() => input.current?.click()}
        >
          {waiting ? "Reading" : file ? s.replace : s.upload}
        </Button>
      </div>
    );
  }

  return (
    <div className="resume-upload">
      {slot("pdf")}
      {slot("tex")}
      {problem && <p className="resume-problem" role="alert"><Icon name="alert" />{problem}</p>}
      <p className="hint">
        Both files stay on this computer. The AI only sees them when you use fit scores, emails, or Tailor resume.
        Replacing one keeps the old copy in resume/previous and leaves the other upload alone.
      </p>
    </div>
  );
}
