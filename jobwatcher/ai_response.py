"""Decode provider replies without credentials, network access or file I/O."""
from __future__ import annotations

import json
import re


_LATEX_DOC = re.compile(r"(\\documentclass\b[\s\S]*\\end\s*\{document\})", re.I)
_LATEX_BODY = re.compile(r"(\\begin\s*\{document\}[\s\S]*\\end\s*\{document\})", re.I)
_FENCE = re.compile(r"^```(?:json|latex|tex|plain)?\s*|\s*```$", re.I)
# JSON control escapes that local models often meant as LaTeX (\begin, \textbf, \newcommand).
_N_COMMAND = re.compile(
    r"\n(?=(?:ew(?:command|environment|length|theorem|page|line|counter)|oindent|"
    r"ormal(?:font|size)|umberwithin|ame|ot(?:in)?\b))"
)


def _strip_model_fences(text):
    text = str(text or "").strip()
    if text.startswith("```"):
        text = _FENCE.sub("", text).strip()
    return text


def _repair_latex_json(text):
    """Double LaTeX backslashes that are not valid JSON escapes, so json.loads can read them.

    Models often emit save_resume arguments as {"tex": "\\begin{document}...\\end{document}"}.
    json.loads then turns \\begin into a backspace and rejects \\end because \\e is illegal.
    """
    out = []
    in_str = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if not in_str:
            out.append(ch)
            if ch == '"':
                in_str = True
            i += 1
            continue
        if ch == "\\":
            if i + 1 >= n:
                out.append("\\\\")
                i += 1
                continue
            nxt = text[i + 1]
            after = text[i + 2] if i + 2 < n else ""
            if nxt in '"\\/':
                out.extend(("\\", nxt))
                i += 2
                continue
            if nxt == "u" and i + 5 < n and re.fullmatch(r"[0-9a-fA-F]{4}", text[i + 2:i + 6]):
                out.append(text[i:i + 6])
                i += 6
                continue
            # Keep JSON \n as a newline so resume line breaks survive. \begin/\textbf still need doubling.
            if nxt == "n":
                out.extend(("\\", nxt))
                i += 2
                continue
            if nxt in "bfrt" and after.isalpha():
                out.extend(("\\\\", nxt))
                i += 2
                continue
            if nxt in "bfrt":
                out.extend(("\\", nxt))
                i += 2
                continue
            out.extend(("\\\\", nxt))
            i += 2
            continue
        out.append(ch)
        if ch == '"':
            in_str = False
        i += 1
    return "".join(out)


def _extract_latex(text):
    """Pull a complete .tex document out of a blob, including markdown fences."""
    blob = _strip_model_fences(text)
    if not blob:
        return ""
    for pattern in (_LATEX_DOC, _LATEX_BODY):
        match = pattern.search(blob)
        if match:
            return _tidy_extracted_tex(match.group(1))
    return ""


def _tidy_extracted_tex(tex):
    tex = tex.replace('\\"', '"')
    # Leftover JSON newlines that never became real line breaks.
    tex = re.sub(r"\\n(?![A-Za-z])", "\n", tex)
    return tex.strip()


def repair_resume_tex(tex):
    """Undo JSON parsing that ate LaTeX commands, and unwrap a fenced document."""
    tex = _strip_model_fences(tex)
    if not tex:
        return ""
    if "\\begin{document}" in tex:
        return tex
    repaired = tex.replace("\x08", "\\b").replace("\x0c", "\\f")
    repaired = re.sub(r"\t(?=[A-Za-z])", r"\\t", repaired)
    repaired = re.sub(r"\r(?=[A-Za-z])", r"\\r", repaired)
    repaired = _N_COMMAND.sub(r"\\n", repaired)
    if "\\begin{document}" in repaired:
        return repaired
    extracted = _extract_latex(repaired) or _extract_latex(tex)
    return extracted or repaired


def complete_resume_tex(out, *, raw="", content=""):
    """Best-effort complete .tex from a save_resume tool result, raw arguments, or message text."""
    args = out if isinstance(out, dict) else {}
    tex = repair_resume_tex(str(args.get("tex") or args.get("latex") or args.get("resume") or ""))
    if "\\begin{document}" in tex:
        return tex
    for blob in (raw, content, json.dumps(args) if args else ""):
        extracted = _extract_latex(blob)
        got = repair_resume_tex(extracted)
        if "\\begin{document}" in got:
            return got
        if "\\begin{document}" in extracted:
            return extracted
    return tex


def _json_candidates(text):
    """Only scan and copy a whole reply for LaTeX repair if the original did not work."""
    yield text
    if "\\" in text:
        yield _repair_latex_json(text)


def _parse_tool_arguments(raw):
    """Parse OpenAI/Ollama tool arguments, including LaTeX that was not JSON-escaped."""
    if isinstance(raw, dict):
        return dict(raw)
    if raw is None:
        return {}
    if not isinstance(raw, str):
        return {}
    text = _strip_model_fences(raw)
    if not text:
        return {}
    for candidate in _json_candidates(text):
        try:
            val = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(val, str):
            inner = _strip_model_fences(val)
            try:
                val = json.loads(inner)
            except ValueError:
                try:
                    val = json.loads(_repair_latex_json(inner))
                except ValueError:
                    if "\\begin{document}" in inner or "\\documentclass" in inner:
                        return {"tex": repair_resume_tex(inner)}
                    continue
        if isinstance(val, dict):
            return val
    extracted = _extract_latex(text)
    if extracted:
        return {"tex": extracted}
    return {}


def _message_text(message):
    content = (message or {}).get("content")
    if isinstance(content, str):
        return content
    parts = []
    for block in content or []:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict):
            parts.append(str(block.get("text") or block.get("content") or ""))
    return "\n".join(parts)


def _tool_name_matches(got, expected):
    got = (got or "").strip()
    expected = (expected or "").strip()
    if not expected:
        return True
    if not got:
        return True
    return got == expected or got.endswith("." + expected) or got.endswith("/" + expected)


_TOOL_CALL_XML = re.compile(r"<tool_call>\s*([\s\S]*?)\s*</tool_call>", re.I)


def _message_thinking(message):
    thinking = (message or {}).get("thinking")
    return thinking if isinstance(thinking, str) else ""


def _tool_blobs_from_text(text):
    """Pull tool-call JSON out of reply or thinking text, including Qwen <tool_call> blocks."""
    text = str(text or "")
    blobs = [match.group(1) for match in _TOOL_CALL_XML.finditer(text)]
    stripped = _strip_model_fences(text)
    if stripped.startswith("{") or stripped.startswith("["):
        blobs.append(stripped)
    return blobs


def _args_from_tool_blob(blob, tool):
    """Parse one recovered tool payload into the expected tool's arguments."""
    text = _strip_model_fences(blob)
    parsed_blob = None
    for candidate in _json_candidates(text):
        try:
            parsed_blob = json.loads(candidate)
            break
        except ValueError:
            continue
    if isinstance(parsed_blob, list) and parsed_blob:
        parsed_blob = parsed_blob[0]
    if not isinstance(parsed_blob, dict):
        return None
    fn = parsed_blob.get("function") if isinstance(parsed_blob.get("function"), dict) else {}
    name = parsed_blob.get("name") or fn.get("name")
    raw = parsed_blob.get("arguments") if "arguments" in parsed_blob else fn.get("arguments")
    if name or raw is not None:
        if name and not _tool_name_matches(name, tool["name"]):
            return None
        parsed = _parse_tool_arguments(raw if raw is not None else {})
        return parsed or None
    if any(key in parsed_blob for key in ("verdict", "replacements", "tex", "score", "drafts", "summary")):
        return parsed_blob
    return None


def _tool_args_from_message(message, tool):
    """Read a tool call (or recovered .tex) from an OpenAI- or Ollama-shaped message."""
    message = message if isinstance(message, dict) else {}
    calls = list(message.get("tool_calls") or [])
    legacy = message.get("function_call")
    if legacy:
        calls.append({"function": legacy})
    content = _message_text(message)
    thinking = _message_thinking(message)
    want_tex = tool["name"] == "save_resume"
    for call in calls:
        fn = call.get("function") or call
        if not _tool_name_matches(fn.get("name"), tool["name"]) and len(calls) > 1:
            continue
        raw = fn.get("arguments") if fn.get("arguments") is not None else "{}"
        parsed = _parse_tool_arguments(raw)
        if want_tex:
            tex = complete_resume_tex(parsed, raw=raw if isinstance(raw, str) else json.dumps(raw),
                                      content=content)
            if tex:
                parsed = {**parsed, "tex": tex}
        if parsed:
            return parsed
    for blob in _tool_blobs_from_text(content) + _tool_blobs_from_text(thinking):
        parsed = _args_from_tool_blob(blob, tool)
        if not parsed:
            continue
        if want_tex:
            tex = complete_resume_tex(parsed, content=content or thinking)
            if tex:
                parsed = {**parsed, "tex": tex}
        return parsed
    if want_tex:
        tex = complete_resume_tex({}, content=content)
        if "\\begin{document}" in tex:
            return {"tex": tex, "verdict": "STRETCH", "numbers_to_find": []}
    return None
