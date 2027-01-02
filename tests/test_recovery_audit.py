import json

from jobwatcher.recovery_audit import main


def test_review_only_even_for_an_intentional_removal(tmp_path, capsys):
    csv, state = tmp_path / "watch.csv", tmp_path / "state.json"
    csv.write_text("company,board,slug,enabled\nPaused,lever,Off,no\nAuto,auto,guess,yes\n")
    boards = {entry: {"provider": "lever", "slug": slug} for entry, slug in
              [("paused", "off"), ("gone", "Missing"), ("alias", "missing"),
               ("guess", "renamed"), ("other", "extra"), ("copy", "renamed")]}
    state.write_text(json.dumps({"resolved": boards, "additional_sources": {"Auto": {"alt": boards["other"]}}}))
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    assert main([str(csv), str(state)]) == 0
    assert capsys.readouterr().out.splitlines()[1:] == ['["lever", "Missing"]']
    assert before == {p: p.read_bytes() for p in tmp_path.iterdir()}


def test_refuse_ambiguous_snapshots(tmp_path, capsys):
    csv, state = tmp_path / "watch.csv", tmp_path / "state.json"
    csv.write_text("company,board,slug\nA,lever,a\n")
    for raw in ("{", "[]", '{"company_changes_waiting":{"added":[{}]}}'):
        state.write_text(raw)
        assert main([str(csv), str(state)]) == 1
        assert not capsys.readouterr().out
    state.write_text("{}")
    csv.write_text("company\nA\n")
    assert main([str(csv), str(state)]) == 1
