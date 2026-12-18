"""Local resume gap list (Phase 1 beta): have / partial / missing / wish / unknown, no network."""
from __future__ import annotations

import socket

import pytest

import jobwatcher as jw
from jobwatcher import gap, skills


ASK_WISH = """
About the role
We build products.

Requirements:
- Strong TypeScript and React
- Experience with Kafka
- Go to market sense is a plus, and Java experience preferred

Preferred qualifications:
- Docker and Kubernetes
- Nice to have GraphQL
"""

FLAT = """
Software Engineer. Must know Python and PostgreSQL. We express interest and go to market swiftly.
"""

EEO_TAIL = """
Minimum qualifications:
- React and Node.js

Equal Opportunity Employer. We celebrate diversity. Applicants will receive consideration without regard to race.
"""


def _cfg(tmp_path, skills_list, *, about="", resume_tex=None, resume_pdf_bytes=None):
    cfg = jw.load_config()
    outreach = {**cfg["outreach"], "about_me": "about_me.md", "resume": "resume/resume.pdf"}
    if resume_tex is not None:
        (tmp_path / "resume").mkdir(exist_ok=True)
        (tmp_path / "resume" / "resume.tex").write_bytes(resume_tex)
        outreach["resume"] = "resume/resume.tex"
        cfg = {**cfg, "ai": {**cfg.get("ai", {}), "resume_tex": "resume/resume.tex"}}
    if resume_pdf_bytes is not None:
        (tmp_path / "resume").mkdir(exist_ok=True)
        (tmp_path / "resume" / "resume.pdf").write_bytes(resume_pdf_bytes)
    if about:
        (tmp_path / "about_me.md").write_text(about, encoding="utf-8")
    return {**cfg, "outreach": outreach, "resume": {"skills": skills_list, "min_skills": 2, "gap_list_beta": True}}


def test_ask_missing_and_wish_optional(tmp_path, monkeypatch):
    monkeypatch.setattr(gap, "BASE", tmp_path)
    cfg = _cfg(tmp_path, ["TypeScript", "React"])
    brief = gap.for_posting(cfg, "Engineer", ASK_WISH)
    assert brief["state"] == "ok"
    assert [r["skill"] for r in brief["have"]] == ["TypeScript", "React"]
    assert [r["skill"] for r in brief["missing"]] == ["Kafka"]
    wish = {r["skill"]: r["status"] for r in brief["wish"]}
    assert wish["Docker"] == "wish"
    assert wish["Kubernetes"] == "wish"
    assert wish["GraphQL"] == "wish"
    # Inline preferred under an ask heading is demoted to wish, not missing.
    assert "Java" not in [r["skill"] for r in brief["missing"]]
    assert wish.get("Java") == "wish"


def test_inline_preferred_under_ask_is_wish(tmp_path, monkeypatch):
    monkeypatch.setattr(gap, "BASE", tmp_path)
    cfg = _cfg(tmp_path, ["Python"])
    text = "Requirements:\n- Python\n- 5+ years of Java preferred\n- Experience with Rust is a plus\n"
    brief = gap.for_posting(cfg, "Backend", text)
    assert [r["skill"] for r in brief["have"]] == ["Python"]
    assert "Java" not in [r["skill"] for r in brief["missing"]]
    assert "Rust" not in [r["skill"] for r in brief["missing"]]
    assert {r["skill"] for r in brief["wish"]} >= {"Java", "Rust"}


def test_listed_only_everyday_words_do_not_count(tmp_path, monkeypatch):
    monkeypatch.setattr(gap, "BASE", tmp_path)
    cfg = _cfg(tmp_path, ["JavaScript"])
    brief = gap.for_posting(cfg, "PM", FLAT)
    # Flat body is treated as ask; Python/PostgreSQL are real asks; Go/Java/Express must not fire.
    skills_named = (
        [r["skill"] for r in brief["have"]]
        + [r["skill"] for r in brief["missing"]]
        + [r["skill"] for r in brief["wish"]]
        + [r["skill"] for r in brief["partial"]]
    )
    assert "Go" not in skills_named
    assert "Java" not in skills_named
    assert "Express" not in skills_named
    assert "Python" in skills_named and "PostgreSQL" in skills_named


def test_partial_when_user_lists_alias_spelling(tmp_path, monkeypatch):
    monkeypatch.setattr(gap, "BASE", tmp_path)
    cfg = _cfg(tmp_path, ["React.js", "NodeJS"])
    text = "Requirements:\n- React and Node.js\n- Kubernetes\n"
    brief = gap.for_posting(cfg, "FE", text)
    assert [r["skill"] for r in brief["partial"]] == ["React", "Node.js"]
    assert [r["skill"] for r in brief["missing"]] == ["Kubernetes"]
    assert brief["have"] == []


def test_empty_resume_pdf_state(tmp_path, monkeypatch):
    monkeypatch.setattr(gap, "BASE", tmp_path)
    # A real PDF with no extractable text layer (whitespace only).
    pytest.importorskip("pypdf")
    from pypdf import PdfWriter
    import io
    buf = io.BytesIO()
    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    w.write(buf)
    cfg = _cfg(tmp_path, [], resume_pdf_bytes=buf.getvalue())
    brief = gap.for_posting(cfg, "Eng", "Requirements:\n- React\n")
    assert brief["state"] == "empty_resume"
    assert brief["missing"] == brief["have"] == []


def test_no_skills_and_no_text_states(tmp_path, monkeypatch):
    monkeypatch.setattr(gap, "BASE", tmp_path)
    cfg = _cfg(tmp_path, [])
    assert gap.for_posting(cfg, "Eng", "Requirements:\n- React\n")["state"] == "no_skills"
    assert gap.for_posting(cfg, "Eng", None)["state"] == "no_text"
    assert gap.for_posting(cfg, "Eng", "   ")["state"] == "no_text"


def test_corpus_and_about_me_count_as_have(tmp_path, monkeypatch):
    monkeypatch.setattr(gap, "BASE", tmp_path)
    tex = (
        b"\\documentclass{article}\\begin{document}"
        b"Skills: TypeScript, React, PostgreSQL\\end{document}"
    )
    cfg = _cfg(tmp_path, [], about="I also use Docker daily.", resume_tex=tex)
    brief = gap.for_posting(cfg, "Eng", ASK_WISH)
    have = {r["skill"] for r in brief["have"]}
    assert {"TypeScript", "React"} <= have
    wish = {r["skill"]: r["status"] for r in brief["wish"]}
    assert wish["Docker"] == "have"
    assert "Kafka" in [r["skill"] for r in brief["missing"]]


def test_eeo_boilerplate_does_not_add_skills(tmp_path, monkeypatch):
    monkeypatch.setattr(gap, "BASE", tmp_path)
    cfg = _cfg(tmp_path, ["React"])
    brief = gap.for_posting(cfg, "Eng", EEO_TAIL)
    named = [r["skill"] for r in brief["have"] + brief["missing"] + brief["wish"]]
    assert named == ["React", "Node.js"] or set(named) == {"React", "Node.js"}


def test_unknown_tokens_outside_lexicon(tmp_path, monkeypatch):
    monkeypatch.setattr(gap, "BASE", tmp_path)
    cfg = _cfg(tmp_path, ["Python"])
    text = "Requirements:\n- Python\n- Experience with QuuxLang and FooBarBaz\n"
    brief = gap.for_posting(cfg, "Eng", text)
    unknown = [r["skill"] for r in brief["unknown"]]
    assert "FooBarBaz" in unknown
    assert "Python" not in unknown
    assert all(r["status"] == "unknown" for r in brief["unknown"])


def test_gap_path_opens_no_network_sockets(tmp_path, monkeypatch):
    monkeypatch.setattr(gap, "BASE", tmp_path)
    cfg = _cfg(tmp_path, ["React", "TypeScript"])

    def blocked(*args, **kwargs):
        raise AssertionError(f"network forbidden: {args!r}")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    brief = gap.for_posting(cfg, "Eng", ASK_WISH)
    assert brief["beta"] is True
    assert brief["missing"] or brief["have"]


def test_ranking_scores_unchanged_with_gap_module_imported(tmp_path):
    """Importing gap must not change Match column points for existing fixtures."""
    from jobwatcher.ranking import Ranker

    cfg = jw.load_config()
    cfg = {
        **cfg,
        "resume": {"skills": ["React", "TypeScript", "Figma"], "min_skills": 2, "gap_list_beta": True},
        "ranking": {**cfg["ranking"], "prefer_words": ["React", "CSS"]},
    }
    ranker = Ranker(cfg)
    job = {"title": "Engineer", "company": "A", "level": "", "region": ""}
    got = ranker.score(job, {"rank": ranker.read_text("React, TypeScript and CSS")})["reasons"]
    assert got == [["2 of your skills: React, TypeScript", 1.0], ["mentions CSS", 0.8]]
    # Sanity: gap itself agrees React/TypeScript are owned.
    import jobwatcher.gap as gap_mod
    assert gap_mod.for_posting  # imported; ranking path untouched
    assert skills.mentioned(skills.patterns(["React"]), "ReactJS") == ["React"]
