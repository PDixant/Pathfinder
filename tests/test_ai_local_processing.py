"""Offline contracts for recovered model responses and edits to an uploaded resume."""
import json

import pytest

from jobwatcher import ai, ai_response


@pytest.mark.parametrize("wrap", [lambda s: s, json.dumps, lambda s: "```json\n" + s + "\n```"])
def test_tool_arguments_preserve_nested_json_and_escaped_text(wrap):
    payload = {"summary": "Résumé\nline", "tex": r"\begin{document}\textbf{OK}\end{document}"}
    assert ai._parse_tool_arguments(wrap(json.dumps(payload))) == payload


def test_recovery_still_checks_tool_name_and_malformed_payloads():
    tool = {"name": "save_resume"}
    raw = r'{"name":"save_resume","arguments":{"tex":"\begin{document}\end{document}"}}'
    assert ai_response._args_from_tool_blob(raw, tool) == {"tex": r"\begin{document}\end{document}"}
    assert ai_response._args_from_tool_blob(raw, {"name": "other"}) is None
    assert ai_response._args_from_tool_blob("{broken", tool) is None
    assert ai._parse_tool_arguments("[null]") == {}


def test_replacements_are_sequential_but_vocabulary_belongs_to_original_upload():
    edits = [{"find": "Alpha", "replace": "Beta Beta"}, None,
             {"from": "Beta Beta", "to": "Alpha Beta"}, {"find": "Alpha", "replace": "Invented"}]
    assert ai.apply_convert_replacements("Alpha Beta", edits) == (
        "Alpha Beta Beta", ["Alpha", "Beta Beta"], ["Alpha"])
    assert ai.apply_convert_replacements("Alpha", edits) == ("Alpha", [], ["Alpha", "Beta Beta", "Alpha"])


def test_clean_json_skips_repair_and_edits_share_one_vocabulary(monkeypatch):
    def unexpected(*args):
        pytest.fail("valid tool arguments should not need LaTeX repair")

    monkeypatch.setattr(ai_response, "_repair_latex_json", unexpected)
    assert ai._parse_tool_arguments('{"score": 0}') == {"score": 0}
    calls = []
    original = ai._known_words

    def vocabulary(tex):
        calls.append(tex)
        return original(tex)

    monkeypatch.setattr(ai, "_known_words", vocabulary)
    edits = [{"find": "A", "replace": "B"}, {"find": "C", "replace": "A"}]
    assert ai.apply_convert_replacements("A B C", edits) == ("B B A", ["A", "C"], [])
    assert calls == ["A B C"]
