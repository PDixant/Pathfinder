"""Active AI provider routes Convert/fit tool calls to Anthropic, Gemini, OpenAI, or Ollama."""
from __future__ import annotations

import pytest

from jobwatcher import ai
from jobwatcher import keys as keystore


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "anthropic-key")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
    monkeypatch.setenv("OPENAI_API_KEY", "openai-key")
    return {
        "postings_db": str(tmp_path / "postings.db"),
        "ai": {"monthly_limit": 0, "active_ai": "anthropic", "model": "claude-sonnet-5-5",
               "score_new_matches": True, "ollama_base": "http://127.0.0.1:11434/v1"},
    }


def _payload():
    return {
        "model": "ignored",
        "max_tokens": 1000,
        "system": "Edit the resume.",
        "tools": [ai.tool_def("save_resume", "Save it.", {
            "type": "object",
            "required": ["tex", "verdict", "numbers_to_find"],
            "properties": {
                "tex": {"type": "string"},
                "verdict": {"type": "string", "enum": ["APPLY", "STRETCH", "SKIP"]},
                "numbers_to_find": {"type": "array", "items": {"type": "string"}},
            },
        })],
        "tool_choice": {"type": "auto"},
        "messages": [{"role": "user", "content": [{"type": "text", "text": "Base resume (.tex):\n\\begin{document}x\\end{document}"}]}],
    }


class _Resp:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body

    def json(self):
        return self._body


def test_model_for_picks_provider_defaults(cfg):
    assert ai.model_for(cfg) == "claude-sonnet-5-5"
    cfg["ai"]["model"] = "claude-sonnet-4-5"  # retired → current Sonnet
    assert ai.model_for(cfg) == "claude-sonnet-5-5"
    cfg["ai"]["model"] = "claude-haiku-5-5"
    assert ai.model_for(cfg) == "claude-haiku-5-5"
    cfg["ai"]["active_ai"] = "gemini"
    cfg["ai"]["model"] = "claude-sonnet-5-5"
    assert ai.model_for(cfg) == "gemini-3.6-flash"
    cfg["ai"]["model"] = "gemini-2.0-flash"  # retired → current default
    assert ai.model_for(cfg) == "gemini-3.6-flash"
    cfg["ai"]["model"] = "gemini-3.5-flash-lite"
    assert ai.model_for(cfg) == "gemini-3.5-flash-lite"
    cfg["ai"]["active_ai"] = "openai"
    cfg["ai"]["model"] = "claude-sonnet-5-5"  # wrong family → OpenAI default
    assert ai.model_for(cfg) == "gpt-4o-mini"
    cfg["ai"]["active_ai"] = "ollama"
    assert ai.model_for(cfg) == "qwen2.5"
    cfg["ai"]["model"] = "qwen2.5:14b"
    assert ai.model_for(cfg) == "qwen2.5:14b"
    cfg["ai"]["model"] = "qwen3.8-16gb"
    assert ai.model_for(cfg) == "qwen3.8-16gb"
    cfg["ai"]["model"] = "qwen3.8:27b"
    assert ai.model_for(cfg) == "qwen3.8:27b"


def test_ollama_needs_no_api_key(cfg):
    cfg["ai"]["active_ai"] = "ollama"
    assert keystore.ai_key_set(cfg) is True
    assert ai._key(cfg) == "ollama"


def test_gemini_tool_call_reads_function_args(cfg, monkeypatch):
    cfg["ai"]["active_ai"] = "gemini"
    ai.give_consent(cfg)
    captured = {}

    def post(url, json=None, timeout=0, headers=None, **kwargs):
        captured["url"] = url
        captured["json"] = json
        captured["headers"] = headers
        return _Resp(200, {
            "candidates": [{"content": {"parts": [{"functionCall": {
                "name": "save_resume",
                "args": {"tex": "\\begin{document}Hi\\end{document}", "verdict": "APPLY", "numbers_to_find": []},
            }}]}}],
        })

    monkeypatch.setattr(ai.requests, "post", post)
    out = ai.request_tool(cfg, _payload())
    assert "gemini-3.6-flash:generateContent" in captured["url"]
    assert captured["headers"]["x-goog-api-key"] == "gemini-key"
    assert captured["json"]["toolConfig"]["functionCallingConfig"]["mode"] == "ANY"
    assert out["tex"].startswith("\\begin{document}")
    assert out["verdict"] == "APPLY"


def test_openai_tool_call_reads_tool_arguments(cfg, monkeypatch):
    cfg["ai"]["active_ai"] = "openai"
    ai.give_consent(cfg)
    captured = {}

    def post(url, json=None, timeout=0, headers=None, **kwargs):  # noqa: A002 — matches requests.post
        captured["url"] = url
        captured["body"] = json
        args = {"tex": "\\begin{document}Hi\\end{document}", "verdict": "STRETCH", "numbers_to_find": ["headcount"]}
        return _Resp(200, {
            "choices": [{"message": {"tool_calls": [{"function": {
                "name": "save_resume", "arguments": __import__("json").dumps(args),
            }}]}}],
        })

    monkeypatch.setattr(ai.requests, "post", post)
    out = ai.request_tool(cfg, _payload())
    assert captured["url"].endswith("/v1/chat/completions")
    assert captured["body"]["model"] == "gpt-4o-mini"
    assert out["verdict"] == "STRETCH" and out["numbers_to_find"] == ["headcount"]


def test_ollama_tool_call_uses_local_base(cfg, monkeypatch):
    cfg["ai"]["active_ai"] = "ollama"
    cfg["ai"]["model"] = "qwen2.5"
    cfg["ai"]["ollama_base"] = "http://127.0.0.1:11434/v1"
    ai.give_consent(cfg)
    captured = {}

    def post(url, json=None, timeout=0, headers=None, **kwargs):  # noqa: A002
        captured["url"] = url
        captured["body"] = json
        args = {"tex": "\\begin{document}Local\\end{document}", "verdict": "APPLY", "numbers_to_find": []}
        return _Resp(200, {
            "message": {"tool_calls": [{"function": {
                "name": "save_resume", "arguments": args,
            }}]},
        })

    monkeypatch.setattr(ai.requests, "post", post)
    out = ai.request_tool(cfg, _payload())
    assert captured["url"] == "http://127.0.0.1:11434/api/chat"
    assert captured["body"]["model"] == "qwen2.5"
    assert captured["body"]["think"] is False
    assert captured["body"]["options"]["num_ctx"] >= 16384
    assert out["verdict"] == "APPLY" and "Local" in out["tex"]


def test_test_ollama_picks_installed_when_configured_missing(cfg, monkeypatch):
    cfg["ai"]["active_ai"] = "ollama"
    cfg["ai"]["model"] = "qwen2.5"

    def get(url, timeout=0, **kwargs):
        assert url.endswith("/v1/models")
        return _Resp(200, {"data": [{"id": "mimo-cline:latest"}, {"id": "llama3.1:latest"}]})

    monkeypatch.setattr(ai.requests, "get", get)
    ok, message, model, ids = ai.test_ollama(cfg)
    assert ok is True
    assert model == "llama3.1:latest"  # prefer llama3.1 over mimo when qwen missing
    assert "llama3.1:latest" in ids
    assert "qwen2.5" in message and "llama3.1:latest" in message


def test_prefer_ollama_keeps_installed_preferred(cfg):
    ids = ["mimo-cline:latest", "llama3.1:latest", "mimo-v2.6:9b-q4_K_M"]
    assert ai.prefer_ollama_model(ids, "mimo-cline:latest") == "mimo-cline:latest"
    assert ai.prefer_ollama_model(ids, "claude-sonnet-5-5") == "llama3.1:latest"
    assert ai.prefer_ollama_model(["qwen2.5:7b", "qwen3.8:27b"]) == "qwen3.8:27b"
    assert ai.prefer_ollama_model(["llama3.1:latest", "qwen3.8-16gb"]) == "qwen3.8-16gb"
    assert ai.resolve_model_for_provider(
        {**cfg, "ai": {**cfg["ai"], "active_ai": "ollama", "model": "claude-sonnet-5-5"}},
        "ollama", ollama_ids=ids,
    ) == "llama3.1:latest"
    assert ai.resolve_model_for_provider(
        {**cfg, "ai": {**cfg["ai"], "active_ai": "anthropic", "model": "mimo-cline:latest"}},
        "anthropic",
    ) == "claude-sonnet-5-5"


def test_ollama_recovers_unescaped_latex_tool_arguments(cfg, monkeypatch):
    """Local models often emit \\begin/\\end with one backslash, which json.loads rejects."""
    cfg["ai"]["active_ai"] = "ollama"
    cfg["ai"]["model"] = "qwen2.5"
    ai.give_consent(cfg)
    raw = '{"tex": "\\documentclass{article}\\begin{document}Local\\end{document}", "verdict": "APPLY", "numbers_to_find": []}'

    def post(url, json=None, timeout=0, headers=None, **kwargs):  # noqa: A002
        return _Resp(200, {
            "message": {"tool_calls": [{"function": {
                "name": "save_resume", "arguments": raw,
            }}]},
        })

    monkeypatch.setattr(ai.requests, "post", post)
    out = ai.request_tool(cfg, _payload())
    assert "\\begin{document}" in out["tex"]
    assert "Local" in out["tex"]
    assert out["verdict"] == "APPLY"


def test_ollama_reads_latex_from_message_when_tool_args_empty(cfg, monkeypatch):
    cfg["ai"]["active_ai"] = "ollama"
    cfg["ai"]["model"] = "qwen2.5"
    ai.give_consent(cfg)

    def post(url, json=None, timeout=0, headers=None, **kwargs):  # noqa: A002
        return _Resp(200, {
            "message": {
                "content": "```latex\n\\documentclass{article}\\begin{document}From text\\end{document}\n```",
                "tool_calls": [{"function": {"name": "save_resume", "arguments": "{}"}}],
            },
        })

    monkeypatch.setattr(ai.requests, "post", post)
    out = ai.request_tool(cfg, _payload())
    assert "From text" in out["tex"]
    assert "\\begin{document}" in out["tex"]


def test_repair_resume_tex_restores_json_backspace_begin():
    broken = "\x08egin{document}Hi\\end{document}"
    assert "\\begin{document}" in ai.repair_resume_tex(broken)


def test_convert_rules_keep_page_count_and_bullets():
    rules = ai.DEFAULT_RESUME_RULES + "\n" + ai.CONVERT_LAYOUT_RULES
    assert "2-page resume stays 2 pages" in rules
    assert "Do not rewrite" in rules or "Do not rewrite bullet text" in rules
    assert "Header locations" in rules
    assert "Do not return a PDF" in ai.DEFAULT_RESUME_RULES
    assert "One page." not in ai.DEFAULT_RESUME_RULES


def test_stamp_and_read_convert_meta():
    tex = "\\documentclass{article}\n\\begin{document}Hi\\end{document}\n"
    stamped = ai.stamp_convert_meta(tex, provider="ollama", model="qwen2.5:7b", pages=2)
    assert stamped.startswith("% Pathfinder convert: provider=ollama model=qwen2.5:7b pages=2")
    meta = ai.read_convert_meta(stamped)
    assert meta["provider"] == "ollama" and meta["model"] == "qwen2.5:7b" and meta["pages"] == "2"
    again = ai.stamp_convert_meta(stamped, provider="ollama", model="qwen2.5:14b", pages=2)
    assert again.count("% Pathfinder convert:") == 1
    assert "qwen2.5:14b" in again


def test_apply_convert_replacements_retargets_headline_only():
    base = "HEADLINE FULL-STACK SOFTWARE ENGINEER\nSoftware\n\\item Built React apps.\n"
    tex, applied, skipped = ai.apply_convert_replacements(base, [
        {"find": "full-stack software engineer", "replace": "SOFTWARE ENGINEER"},
        {"find": "\\item Built React apps.", "replace": "\\item Built IAM."},
        {"find": "FULL-STACK SOFTWARE ENGINEER", "replace": "IDENTITY ACCESS ENGINEER"},
    ])
    assert tex.startswith("HEADLINE SOFTWARE ENGINEER") and "Built React apps." in tex
    assert "IDENTITY" not in tex and "ACCESS ENGINEER" not in tex
    assert applied == ["full-stack software engineer"]
    assert skipped


def test_apply_convert_replacements_can_reorder_skills_and_locations():
    base = ("FULL-STACK SOFTWARE ENGINEER\\hfill Toronto, ON\\sep Vancouver, BC\n"
            "TypeScript, React, Node.js, AWS\n"
            "Languages & TypeScript, JavaScript, Python, SQL\n"
            "\\item Built React apps.\n")
    tex, applied, skipped = ai.apply_convert_replacements(base, [
        {"find": "Toronto, ON\\sep Vancouver, BC", "replace": "Vancouver, BC\\sep Toronto, ON"},
        {"find": "TypeScript, React, Node.js, AWS", "replace": "Python, AWS, TypeScript, React"},
        {"find": "Calgary, AB", "replace": "Calgary, AB"},
    ])
    assert "Vancouver, BC\\sep Toronto, ON" in tex
    assert "Python, AWS, TypeScript, React" in tex
    assert "Built React apps." in tex
    assert "Calgary" not in tex
    assert applied == ["Toronto, ON\\sep Vancouver, BC", "TypeScript, React, Node.js, AWS"]
    assert skipped


def test_retarget_header_locations_sets_the_posting_city():
    tex = ("\\newenvironment{entry}{\\hfill{\\small dates}\\par}{}\n"
           "FULL-STACK SOFTWARE ENGINEER\\hfill Toronto, ON\\sep Vancouver, BC}\\par")
    out = ai.retarget_header_locations(tex, ["Vancouver, BC, Canada"])
    assert out.endswith("FULL-STACK SOFTWARE ENGINEER\\hfill Vancouver, BC}\\par")
    assert "Toronto" not in out.split("FULL-STACK", 1)[1]
    assert "\\hfill{\\small dates}" in out
    seattle = ai.retarget_header_locations(tex, ["Seattle, WA, United States"])
    assert seattle.endswith("FULL-STACK SOFTWARE ENGINEER\\hfill Seattle, WA}\\par")
    ottawa = ai.retarget_header_locations(tex, ["Ottawa, ON, Canada"])
    assert "Ottawa, ON" in ottawa and "Seattle" not in ottawa
    assert ai.retarget_header_locations(tex, ["Remote - Canada"]) == tex
    ontario = ai.retarget_header_locations(tex, ["Ottawa, Ontario, Canada"])
    assert ontario.endswith("FULL-STACK SOFTWARE ENGINEER\\hfill Ottawa, ON}\\par")
    remote_city = ai.locations_for_resume({}, {"locations": ["Remote Toronto, Canada"]}, tex)
    assert remote_city == []
    assert ai.retarget_header_locations(tex, remote_city) == tex
    both = ai.locations_for_resume({}, {"locations": ["Seattle, WA", "Remote"]}, tex)
    assert both == []
    header = ("{\\small{\\color{accent}\\rule[2.5pt]{14pt}{0.6pt}\\hspace{6pt}FULL-STACK SOFTWARE ENGINEER}%\n"
              "  \\hfill Toronto, ON\\sep Vancouver, BC}\\par\\vspace{4pt}")
    seattle_header = ai.retarget_header_locations(header, ["Seattle, WA, United States"])
    assert "\\hfill Seattle, WA}\\par" in seattle_header
    assert "Toronto" not in seattle_header and "Vancouver" not in seattle_header


def test_locations_for_resume_follow_the_persons_places():
    tex = "FULL-STACK SOFTWARE ENGINEER\\hfill Toronto, ON\\sep Vancouver, BC}\\par"
    cfg = {"regions": [
        {"name": "Seattle", "match": ["Seattle", "Bellevue"]},
        {"name": "Canada - Ontario", "match": ["Ontario", "ON", "Toronto", "Ottawa"]},
    ]}
    job = {"locations": ["Seattle, WA, United States", "Berlin, Germany"]}
    assert ai.locations_for_resume(cfg, job, tex) == ["Seattle, WA"]
    toronto = ai.locations_for_resume(cfg, {"locations": ["Toronto, Ontario, Canada"]}, tex)
    assert toronto == ["Toronto, ON"]
    other = {"regions": [{"name": "Germany", "match": ["Berlin", "Germany"]}]}
    assert ai.locations_for_resume(other, job, tex) == ["Berlin, Germany"]
    assert ai.locations_for_resume(cfg, {"locations": ["Remote - Canada"]}, tex) == []
    assert ai.locations_for_resume(cfg, {"locations": ["Seattle, WA"], "workplace": "remote"}, tex) == []
    hybrid = ai.locations_for_resume(cfg, {"locations": ["Seattle, WA"], "workplace": "hybrid"}, tex)
    assert hybrid == ["Seattle, WA"]


def test_retarget_resume_skills_moves_posting_tools_first():
    tex = (
        "{\\small TypeScript, React, Node.js, AWS\\sep Payments}\\par\n"
        "\\section{Technical Skills}\n"
        "Languages & TypeScript, JavaScript, Python, SQL \\\\\n"
        "Data and Cloud & AWS (DynamoDB, Lambda, S3), PostgreSQL, SQLite \\\\\n"
        "\\section{Experience}\n"
        "\\item Built React apps with Python.\n"
    )
    out = ai.retarget_resume_skills(
        tex, {"stack": ["Python", "AWS", "PostgreSQL"], "title": "Software Engineer"},
        "Python, AWS, PostgreSQL")
    assert "{\\small AWS, TypeScript, React, Node.js\\sep Payments}" in out
    assert "Languages & Python, TypeScript, JavaScript, SQL \\\\" in out
    assert "Data and Cloud & AWS (DynamoDB, Lambda, S3), PostgreSQL, SQLite \\\\" in out
    sql_only = ai.retarget_resume_skills(tex, {"stack": [], "title": "Engineer"}, "PostgreSQL only")
    assert "Languages & TypeScript, JavaScript, Python, SQL \\\\" in sql_only
    assert "\\item Built React apps with Python." in out
    assert "Kubernetes" not in out


def test_layout_drift_flags_dropped_sections_and_bullets():
    base = "\\section{Summary}\n\\section{Experience}\n\\item one\n\\item two\n"
    short = "\\section{Experience}\n\\item one\n"
    issues = ai.layout_drift(base, short)
    assert any("Summary" in i for i in issues)
    assert any("bullets" in i for i in issues)
    assert ai.layout_drift(base, base) == []
    rewritten = "\\section{Summary}\n\\section{Experience}\n\\item changed one\n\\item two\n"
    assert any("rewrote" in i for i in ai.layout_drift(base, rewritten))


def test_ollama_convert_asks_for_large_context(cfg, monkeypatch):
    cfg["ai"]["active_ai"] = "ollama"
    cfg["ai"]["model"] = "qwen2.5"
    ai.give_consent(cfg)
    captured = {}

    def post(url, json=None, timeout=0, headers=None, **kwargs):  # noqa: A002
        captured["url"] = url
        captured["body"] = json
        args = {"tex": "\\begin{document}Local\\end{document}", "verdict": "APPLY", "numbers_to_find": []}
        return _Resp(200, {
            "message": {"tool_calls": [{"function": {
                "name": "save_resume", "arguments": args,
            }}]},
        })

    monkeypatch.setattr(ai.requests, "post", post)
    ai.request_tool(cfg, _payload())
    assert captured["url"].endswith("/api/chat")
    assert captured["body"]["options"]["num_ctx"] >= 16384
    assert captured["body"]["options"]["num_predict"] >= 1000
    assert captured["body"]["think"] is False


def test_ollama_convert_request_shape_for_qwen38(cfg, monkeypatch):
    """Convert must POST native /api/chat with tools, Pathfinder's system prompt, and thinking off."""
    cfg["ai"]["active_ai"] = "ollama"
    cfg["ai"]["model"] = "qwen3.8-16gb"
    ai.give_consent(cfg)
    captured = {}

    def post(url, json=None, timeout=0, headers=None, **kwargs):  # noqa: A002
        captured["url"] = url
        captured["body"] = json
        args = {"replacements": [{"find": "FULL-STACK", "replace": "SOFTWARE"}],
                "verdict": "APPLY", "numbers_to_find": []}
        return _Resp(200, {
            "message": {"tool_calls": [{"function": {
                "name": "save_resume", "arguments": args,
            }}]},
        })

    monkeypatch.setattr(ai.requests, "post", post)
    out = ai.request_tool(cfg, _payload())
    body = captured["body"]
    assert captured["url"] == "http://127.0.0.1:11434/api/chat"
    assert "/v1/chat/completions" not in captured["url"]
    assert body["model"] == "qwen3.8-16gb"
    assert body["think"] is False
    assert body["stream"] is False
    assert body["messages"][0] == {"role": "system", "content": "Edit the resume."}
    assert body["messages"][1]["role"] == "user"
    tool = body["tools"][0]
    assert tool["type"] == "function"
    assert tool["function"]["name"] == "save_resume"
    assert tool["function"]["parameters"]["type"] == "object"
    assert "tool_choice" not in body
    assert out["verdict"] == "APPLY"
    assert out["replacements"][0]["find"] == "FULL-STACK"


def test_ollama_accepts_qwen38_tool_call_response(cfg, monkeypatch):
    cfg["ai"]["active_ai"] = "ollama"
    cfg["ai"]["model"] = "qwen3.8:27b"
    ai.give_consent(cfg)

    def post(url, json=None, timeout=0, headers=None, **kwargs):  # noqa: A002
        assert json["model"] == "qwen3.8:27b"
        return _Resp(200, {
            "message": {
                "role": "assistant",
                "content": "",
                "thinking": "I should call save_resume.",
                "tool_calls": [{"function": {
                    "name": "save_resume",
                    "arguments": {
                        "replacements": [{"find": "FULL-STACK SOFTWARE ENGINEER",
                                          "replace": "SOFTWARE ENGINEER"}],
                        "verdict": "APPLY",
                        "numbers_to_find": [],
                    },
                }}],
            },
        })

    monkeypatch.setattr(ai.requests, "post", post)
    out = ai.request_tool(cfg, _payload())
    assert out["verdict"] == "APPLY"
    assert out["replacements"][0]["replace"] == "SOFTWARE ENGINEER"


def test_ollama_recovers_qwen_tool_call_from_reply_text(cfg, monkeypatch):
    cfg["ai"]["active_ai"] = "ollama"
    cfg["ai"]["model"] = "qwen3.8-16gb"
    ai.give_consent(cfg)

    def post(url, json=None, timeout=0, headers=None, **kwargs):  # noqa: A002
        return _Resp(200, {
            "message": {
                "content": (
                    '<tool_call>\n{"name": "save_resume", "arguments": '
                    '{"verdict": "STRETCH", "numbers_to_find": [], '
                    '"replacements": [{"find": "A", "replace": "B"}]}}\n</tool_call>'
                ),
            },
        })

    monkeypatch.setattr(ai.requests, "post", post)
    out = ai.request_tool(cfg, _payload())
    assert out["verdict"] == "STRETCH"
    assert out["replacements"] == [{"find": "A", "replace": "B"}]


def test_ollama_retries_without_think_when_thinking_off_fails(cfg, monkeypatch):
    cfg["ai"]["active_ai"] = "ollama"
    cfg["ai"]["model"] = "qwen3.8-16gb"
    ai.give_consent(cfg)
    calls = []

    def post(url, json=None, timeout=0, headers=None, **kwargs):  # noqa: A002
        calls.append(dict(json))
        if json.get("think") is False:
            return _Resp(500, {"error": "prediction aborted, token repeat limit reached"})
        return _Resp(200, {
            "message": {"tool_calls": [{"function": {
                "name": "save_resume",
                "arguments": {"verdict": "APPLY", "numbers_to_find": []},
            }}]},
        })

    monkeypatch.setattr(ai.requests, "post", post)
    out = ai.request_tool(cfg, _payload())
    assert out["verdict"] == "APPLY"
    assert calls[0]["think"] is False
    assert "think" not in calls[1]
