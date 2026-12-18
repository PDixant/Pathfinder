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
    assert ai.model_for(cfg) == "llama3.1"
    cfg["ai"]["model"] = "qwen2.5:14b"
    assert ai.model_for(cfg) == "qwen2.5:14b"


def test_ollama_needs_no_api_key(cfg):
    cfg["ai"]["active_ai"] = "ollama"
    assert keystore.ai_key_set(cfg) is True
    assert ai._key(cfg) == "ollama"


def test_gemini_tool_call_reads_function_args(cfg, monkeypatch):
    cfg["ai"]["active_ai"] = "gemini"
    ai.give_consent(cfg)
    captured = {}

    def post(url, json=None, timeout=0, headers=None):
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

    def post(url, json=None, timeout=0, headers=None):  # noqa: A002 — matches requests.post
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

    def post(url, json=None, timeout=0, headers=None):  # noqa: A002
        captured["url"] = url
        captured["body"] = json
        args = {"tex": "\\begin{document}Local\\end{document}", "verdict": "APPLY", "numbers_to_find": []}
        return _Resp(200, {
            "choices": [{"message": {"tool_calls": [{"function": {
                "name": "save_resume", "arguments": __import__("json").dumps(args),
            }}]}}],
        })

    monkeypatch.setattr(ai.requests, "post", post)
    out = ai.request_tool(cfg, _payload())
    assert captured["url"] == "http://127.0.0.1:11434/v1/chat/completions"
    assert captured["body"]["model"] == "qwen2.5"
    assert out["verdict"] == "APPLY" and "Local" in out["tex"]


def test_test_ollama_reports_missing_model(cfg, monkeypatch):
    cfg["ai"]["active_ai"] = "ollama"
    cfg["ai"]["model"] = "llama3.1"

    def get(url, timeout=0):
        assert url.endswith("/v1/models")
        return _Resp(200, {"data": [{"id": "mistral:latest"}]})

    monkeypatch.setattr(ai.requests, "get", get)
    ok, message = ai.test_ollama(cfg)
    assert ok is False
    assert "llama3.1" in message and "ollama pull" in message
