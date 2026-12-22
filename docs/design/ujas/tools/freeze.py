"""Write MANIFEST.json: version and SHA-256 of every canonical file. Run after build and validation.
    python tools/freeze.py           write
    python tools/freeze.py --verify  fail if any canonical file changed since freezing"""
import hashlib, json, sys
from pathlib import Path
KIT = Path(__file__).resolve().parents[1]
CANON = ["tools/build.py", "tokens/ujas.primitive.tokens.json", "tokens/ujas.savar.tokens.json", "tokens/ujas.rat.tokens.json",
         "tokens/ujas.component.tokens.json", "tokens/ujas.resolved.json", "tokens/ujas.css", "tokens/contrast.md",
         "reference/ujas-components.css", "fonts/fonts.css", "spec/01-identity.md", "spec/02-colour.md", "spec/03-typography.md",
         "spec/04-form-and-motion.md", "spec/05-components.md", "spec/06-patterns.md", "spec/07-density-and-portability.md",
         "spec/08-accessibility.md", "spec/09-rationale.md", "ADOPT.md", "AGENT_PROMPT.md", "Ujas-Design-Language.pdf"]
def digest(p):
    data = (KIT / p).read_bytes()
    # Text is hashed with LF line endings, so a Windows checkout (CRLF) verifies the same; the PDF is hashed as is.
    return hashlib.sha256(data if p.endswith(".pdf") else data.replace(b"\r\n", b"\n")).hexdigest()
if "--verify" in sys.argv:
    m = json.loads((KIT / "MANIFEST.json").read_text())
    bad = [c["path"] for c in m["canonical"] if digest(c["path"]) != c["sha256"]]
    sys.exit(f"changed since freeze: {bad}" if bad else print("ok: canonical files match MANIFEST.json"))
files = sorted(str(p.relative_to(KIT)) for p in KIT.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.name != "MANIFEST.json")
(KIT / "MANIFEST.json").write_text(json.dumps({"name": "Ujās", "version": "1.0.0", "frozen": "2026-12-22", "author": "Dixant Patel",
    "license": "MIT (fonts: SIL OFL 1.1)", "canonical": [{"path": p, "sha256": digest(p)} for p in CANON], "files": files}, indent=2, ensure_ascii=False) + "\n")
print(f"frozen {len(CANON)} canonical files, {len(files)} files listed")
