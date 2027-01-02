"""Your resume: where an uploaded one goes, the skills read from it, and how many of them a posting
mentions. Everything here happens on your computer, with plain rules and no AI."""
from __future__ import annotations

import datetime as dt
import io
import re
import sys
from pathlib import Path

from .base import BASE, replace_file

MAX_BYTES = 4_500_000  # Claude takes a resume up to about this size
FOLDER = "resume"      # git ignores it, and updates never touch it


class ResumeProblem(Exception):
    """What's wrong with the file, in words for the person who chose it."""


# Skills a resume and a posting may name, and the other ways of writing each. A spelling starting
# with = keeps its capitals ("=Go" isn't the go in "go to market").
SKILLS = {
    # languages
    "JavaScript": ["java script", "ES6"], "TypeScript": ["type script", "=TS"], "Python": [], "Java": ["=Java"],
    "C#": ["C sharp"], "C++": ["cpp"], "Go": ["golang", "=Go,", "=Go/", "=Go)", "=/Go", "=Go and", "=and Go", "=or Go", "=in Go", "=Go developer", "=Go programming", "=Go engineer"],
    "Rust": ["=Rust"], "Ruby": [], "Ruby on Rails": ["=Rails", "ROR"], "PHP": [], "Laravel": [], "Kotlin": [], "Swift": ["=Swift"],
    "Scala": [], "Elixir": [], "Dart": ["=Dart"], "Flutter": [], "Perl": [], "SQL": [], "Bash": ["shell scripting"], "Solidity": [],
    # frontend
    "React": ["ReactJS", "React.js"], "React Native": [], "Next.js": ["NextJS"], "Redux": [], "Vue": ["Vue.js", "VueJS"],
    "Nuxt": ["Nuxt.js"], "Angular": ["AngularJS"], "Svelte": ["SvelteKit"], "Lit": ["=Lit", "LitElement"], "Web Components": [],
    "HTML": ["HTML5"], "CSS": ["CSS3"], "Sass": ["SCSS"], "Tailwind": ["Tailwind CSS", "TailwindCSS"], "Three.js": ["ThreeJS"],
    "WebGL": [], "D3": ["D3.js"], "Storybook": [], "Webpack": [], "Vite": [], "jQuery": [], "Expo": ["=Expo"], "MobX": [],
    "Accessibility": ["WCAG", "a11y", "web accessibility", "accessibility standards", "accessible UI", "accessible components",
                      "accessible interfaces"], "Design Systems": ["design system"], "Responsive Design": ["responsive web"],
    # backend and APIs
    "Node.js": ["NodeJS", "Node JS", "=Node"], "Express": ["Express.js", "ExpressJS", "=Node/Express", "=Node, Express"], "NestJS": ["Nest.js"], ".NET": ["dotnet", "=.NET", "=.Net"],
    "ASP.NET": ["ASP.NET Core"], "Django": [], "Flask": [], "FastAPI": [], "Spring Boot": ["=Spring"], "GraphQL": [],
    "REST APIs": ["REST API", "RESTful", "=REST"], "gRPC": [], "WebSockets": ["WebSocket"], "Microservices": ["microservice"],
    "Kafka": [], "RabbitMQ": [], "Stripe": ["=Stripe"], "OAuth": ["OIDC"], "SSO": ["SAML", "single sign-on"],
    "RBAC": ["role-based access"], "Headless CMS": ["Contentful", "Directus", "Sanity CMS"],
    # data and cloud
    "AWS": ["Amazon Web Services"], "DynamoDB": [], "AWS Lambda": ["=Lambda"], "S3": ["=S3"], "Azure": [],
    "Google Cloud": ["GCP"], "Firebase": ["Firestore"], "PostgreSQL": ["Postgres"], "MySQL": [], "SQL Server": ["MSSQL", "T-SQL"],
    "Oracle": ["=Oracle"], "SQLite": [], "MongoDB": ["Mongo"], "Redis": [], "Elasticsearch": ["OpenSearch"], "Snowflake": [],
    "Docker": [], "Kubernetes": ["K8s"], "Terraform": [], "Linux": [],
    # testing and delivery
    "Playwright": [], "Cypress": [], "Selenium": [], "Jest": ["=Jest"], "Vitest": [], "pytest": [], "Testing Library": [],
    "End-to-End Testing": ["E2E", "end to end testing", "end-to-end tests"], "Unit Testing": ["unit tests", "unit test"],
    "CI/CD": ["CI CD", "continuous integration", "continuous delivery"], "GitHub Actions": [], "Jenkins": [], "Git": [],
    # design, product and AI
    "Figma": [], "Adobe XD": [], "Usability Testing": ["user testing", "usability test"], "UX Research": ["user research"],
    "A/B Testing": ["AB testing", "A/B tests"], "LLMs": ["LLM", "large language models"],
    "Claude": ["=Claude", "Anthropic"], "OpenAI": ["ChatGPT"], "RAG": ["retrieval augmented", "retrieval-augmented"],
    "Machine Learning": [], "PyTorch": [], "TensorFlow": [], "Data Visualization": ["data visualisation"],
}


# Names that are also everyday words, or that most postings use for something else (an accessibility
# statement): only the spellings listed for them count.
LISTED_ONLY = {"Go", "Java", "Rust", "Swift", "Dart", "Lit", "Expo", "Express", "Jest", "Oracle", "Stripe", ".NET", "Accessibility"}


def _needle(text):
    """Keep the existing longest-word gate and one additional required ASCII word."""
    words = text.removeprefix("=").lower().split()
    first = max(words, key=len)
    second = max((w for w in words if w != first and w.isascii()), key=len, default="")
    return first, second


def _spelling(text):
    keep = text.startswith("=")
    text = text[1:] if keep else text
    flags = 0 if keep or (text.isupper() and len(text) <= 3) else re.IGNORECASE
    start = r"(?<![A-Za-z0-9])" if text[0].isalnum() else ""
    end = r"(?![A-Za-z0-9+#])" if text[-1].isalnum() else ""  # the C in "C++" isn't C
    return re.compile(start + re.escape(text).replace(r"\ ", r"[\s-]+") + end, flags)


def patterns(skills, *, unique=False):
    """[(skill, [(needle, pattern)])] for these skills: every spelling of a known one, a new one as written."""
    known = {k.lower(): k for k in SKILLS}
    # A configured alias should resolve to the same spellings as the canonical skill.
    for name, aliases in SKILLS.items():
        for alias in aliases:
            if alias.removeprefix("=").isalnum() or not alias.startswith("="):
                known.setdefault(alias.removeprefix("=").lower(), name)
    out, seen = [], set()
    for skill in dict.fromkeys(str(s).strip() for s in skills):
        if skill:
            name = known.get(skill.lower())
            if unique and (name or skill).lower() in seen:
                continue
            seen.add((name or skill).lower())
            own = [] if name in LISTED_ONLY else [name or skill]
            out.append((skill, [(_needle(x), _spelling(x)) for x in own + (SKILLS[name] if name else [])]))
    return out


def positive_mention(rx, text):
    """Ignore negated evidence without discarding a later affirmative mention."""
    for m in rx.finditer(text):
        before = text[max(0, m.start()-45):m.start()]
        after = text[m.end():m.end()+52]
        if re.search(r"\b(?:no|without|not using|don't use|do not use) (?:experience (?:in|with) )?$", before, re.I):
            continue
        if re.match(r"\s+(?:experience\s+)?(?:is\s+)?(?:not required|not needed|isn't required)\b", after, re.I):
            continue
        return True
    return False


def mentioned(compiled, text):
    """The skills a text names, in your order."""
    if not compiled or not text:
        return []
    low = text.lower()
    # Do not narrow Unicode re.I matches (dotted/dotless I and long S).
    # Kelvin sign already lowercases to k.
    uncertain = "\u0130" in text or "\u0131" in text or "\u017f" in text
    return [skill for skill, spellings in compiled
            if any(first in low and (uncertain or second in low) and positive_mention(p, text)
                   for (first, second), p in spellings)]


_ALL = None


def skills_in(text):
    """The known skills a resume names, in the order it first names them."""
    global _ALL
    _ALL = _ALL or patterns(SKILLS)
    found = []
    for skill, spellings in _ALL:
        at = min((m.start() for _, p in spellings if (m := p.search(text or ""))), default=None)
        if at is not None:
            found.append((at, skill))
    return [skill for _, skill in sorted(found)]


# ----------------------------------------------------------------- the file
def resume_path(cfg):
    path = Path(cfg["outreach"]["resume"])
    return path if path.is_absolute() else BASE / path


def _pdf_text(data):
    try:
        from pypdf import PdfReader
    except ImportError:
        python = Path(sys.executable)
        python = python.with_name(python.name.lower().replace("pythonw", "python"))
        raise ResumeProblem("Pathfinder needs one more part to read PDFs. Close it, run this in a terminal, then try "
                            f'again:  "{python}" -m pip install pypdf') from None
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ResumeProblem("That PDF is locked with a password. Save a copy without one and choose that.")
        if len(reader.pages) > 40:
            raise ResumeProblem("That PDF has too many pages. Save a shorter copy and choose that.")
        pages = [page.extract_text() or "" for page in reader.pages[:20]]
        if sum(len(page) for page in pages) > 400_000:
            raise ResumeProblem("That PDF unpacked to too much text. Save a simpler copy and choose that.")
    except ResumeProblem:
        raise
    except Exception:
        raise ResumeProblem("That PDF couldn't be read. Save it again as a PDF and choose the new one.") from None
    # some PDFs put a gap after a wide capital: "T esting"
    return re.sub(r"\b([TVWY]) (?=[a-z]{2})", r"\1", "\n".join(pages))


def _tex_text(data):
    try:
        tex = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ResumeProblem("That .tex file isn't saved as UTF-8 text.") from None
    if "\\documentclass" not in tex:
        raise ResumeProblem("That .tex file isn't a whole LaTeX document (it has no \\documentclass).")
    tex = tex.split("\\begin{document}", 1)[-1]
    tex = re.sub(r"(?<!\\)%.*", "", tex)
    return re.sub(r"\\[A-Za-z]+\*?|[{}$~]", " ", re.sub(r"\\([#&%_$])", r"\1", tex))


def read_resume(filename, data):
    """(kind, text) for an uploaded resume: "pdf" or "tex". ResumeProblem says what to fix."""
    kind = Path(filename or "").suffix.lower().lstrip(".")
    if kind in ("docx", "doc", "pages", "odt", "rtf"):
        raise ResumeProblem("Save your resume as a PDF first, then choose that.")
    if kind not in ("pdf", "tex"):
        raise ResumeProblem("Choose your resume as a PDF (or a .tex file, for tailored resumes).")
    if not data:
        raise ResumeProblem("That file is empty.")
    if len(data) > MAX_BYTES:
        raise ResumeProblem("That file is larger than 4.5 MB. Save a smaller copy and choose that.")
    if kind == "pdf" and b"%PDF-" not in data[:1024]:
        raise ResumeProblem("That file isn't really a PDF. Save it as a PDF and choose the new one.")
    return kind, _pdf_text(data) if kind == "pdf" else _tex_text(data)


def store(kind, data):
    """Put the resume in the resume folder as resume.pdf or resume.tex, keeping the one it replaces.
    Returns its path from the Pathfinder folder, as the settings write it."""
    folder = BASE / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"resume.{kind}"
    if path.exists() and path.read_bytes() != data:
        old = folder / "previous"
        old.mkdir(exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y-%m-%d %H%M%S")
        replace_file(path, old / f"resume {stamp}.{kind}")
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    replace_file(tmp, path)
    return f"{FOLDER}/{path.name}"


def merged(found, saved):
    """Skills for the new resume: the ones it names, then any you added yourself that Pathfinder doesn't know."""
    known = {k.lower() for k in SKILLS}
    return found + [s for s in saved if s.lower() not in known and s.lower() not in {f.lower() for f in found}]


__all__ = ["ResumeProblem", "SKILLS", "mentioned", "merged", "patterns", "read_resume", "resume_path", "skills_in", "store"]
