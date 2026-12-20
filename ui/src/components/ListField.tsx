import { useRef, useState, type ClipboardEvent, type KeyboardEvent } from "react";
import { Button } from "@/components/ui/button";
import {
  Combobox, ComboboxChip, ComboboxChips, ComboboxChipsInput, ComboboxValue,
} from "@/components/ui/combobox";
import { Textarea } from "@/components/ui/textarea";
import { asCsv, mergeList, parseListText, pasteCountNote } from "@/lib/listParse";
import { toast } from "../live";

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    const box = document.createElement("textarea");
    box.value = text;
    box.setAttribute("readonly", "");
    box.style.position = "fixed";
    box.style.opacity = "0";
    document.body.appendChild(box);
    box.select();
    const ok = document.execCommand("copy");
    box.remove();
    if (!ok) throw new Error("Couldn't reach the clipboard. Select the text and press Ctrl+C instead.");
  }
}

async function readClipboard() {
  try {
    return await navigator.clipboard.readText();
  } catch {
    throw new Error("Couldn't reach the clipboard. Select the text and press Ctrl+C instead.");
  }
}

/** Combobox chips for a settings list, with Copy, Paste a list, and Edit as text. */
export function ListField({ value, onChange, label, copyLabel, showChips = true, id }: {
  value: string[]; onChange: (v: string[]) => void; label: string; copyLabel?: string; showChips?: boolean; id?: string;
}) {
  const [text, setText] = useState("");
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const skipBlur = useRef(false);
  const name = copyLabel ?? label;

  function applyIncoming(raw: string, replace: boolean) {
    const incoming = parseListText(raw);
    if (replace) {
      onChange(incoming);
      setNote(null);
      return;
    }
    const merged = mergeList(value, incoming);
    onChange(merged.next);
    const message = pasteCountNote(merged.added, merged.already);
    setNote(message);
    toast(message, merged.added ? "good" : "info");
  }

  function addTyped(raw: string) {
    if (!raw.trim()) return;
    applyIncoming(raw, false);
    setText("");
  }

  function onKey(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Enter" || e.key === ",") {
      e.preventDefault();
      addTyped(text);
    } else if (e.key === "Backspace" && !text && value.length) {
      onChange(value.slice(0, -1));
    }
  }

  function onPaste(e: ClipboardEvent<HTMLInputElement>) {
    const pasted = e.clipboardData.getData("text");
    if (!pasted || (!pasted.includes(",") && !pasted.includes("\n") && !pasted.includes("\t") && !pasted.includes('"'))) return;
    e.preventDefault();
    applyIncoming(pasted, false);
    setText("");
  }

  async function copy() {
    try {
      await copyText(asCsv(value));
      toast(`Copied ${name} (${value.length}) as CSV.`, "good");
    } catch {
      toast("Couldn't reach the clipboard. Select the text and press Ctrl+C instead.", "bad");
    }
  }

  async function pasteList() {
    try {
      applyIncoming(await readClipboard(), false);
    } catch {
      toast("Couldn't reach the clipboard. Select the text and press Ctrl+C instead.", "bad");
    }
  }

  function startEdit() {
    setDraft(asCsv(value));
    setEditing(true);
    setNote(null);
  }

  function commitEdit() {
    if (!editing) return;
    applyIncoming(draft, true);
    setEditing(false);
  }

  return (
    <div className="list-field">
      <div className="list-field-actions">
        <Button type="button" variant="ghost" size="sm" onClick={copy} disabled={!value.length}
          aria-label={`Copy ${name}`}>
          Copy
        </Button>
        <Button type="button" variant="ghost" size="sm" onClick={() => void pasteList()}>
          Paste a list
        </Button>
        {editing ? (
          <Button type="button" size="sm" onMouseDown={() => { skipBlur.current = true; }} onClick={commitEdit}>
            Done
          </Button>
        ) : (
          <Button type="button" variant="ghost" size="sm" onClick={startEdit}>
            Edit as text
          </Button>
        )}
      </div>
      {editing ? (
        <Textarea
          value={draft}
          aria-label={`${name} as text`}
          spellCheck={false}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={() => {
            if (skipBlur.current) {
              skipBlur.current = false;
              return;
            }
            commitEdit();
          }}
        />
      ) : showChips ? (
        <Combobox
          multiple
          items={value}
          value={value}
          onValueChange={(next) => onChange((next as string[]) ?? [])}
        >
          <ComboboxChips>
            <ComboboxValue>
              {(selected: string[]) => (
                <>
                  {selected.map((item) => (
                    <ComboboxChip key={item} aria-label={item} removeProps={{ "aria-label": `Remove ${item}` }}>
                      {item}
                    </ComboboxChip>
                  ))}
                  <ComboboxChipsInput
                    id={id}
                    value={text}
                    aria-label={`Add to ${name}`}
                    placeholder="Type or paste, separated by commas"
                    onChange={(e) => setText(e.target.value)}
                    onKeyDown={onKey}
                    onPaste={onPaste}
                    onBlur={() => text.trim() && addTyped(text)}
                  />
                </>
              )}
            </ComboboxValue>
          </ComboboxChips>
        </Combobox>
      ) : null}
      {editing && (
        <p className="hint">Commas split items. Quotes keep a comma inside one item. Pasting a spreadsheet column works too.</p>
      )}
      {note && <p className="list-paste-note" role="status">{note}</p>}
    </div>
  );
}
