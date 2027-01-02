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
    csv.write_text("company\nA\n")
    # Include valid state so a second input error cannot mask missing CSV columns.
    for raw in ("{}", '{"resolved":{}}'):
        state.write_text(raw)
        assert main([str(csv), str(state)]) == 1
        assert not capsys.readouterr().out


def test_historical_snapshots_and_private_identifiers(tmp_path, capsys):
    csv, state = tmp_path / "legacy.csv", tmp_path / "legacy.json"
    csv.write_text(" Company,Board,Slug\nA,Workday,acme/wd1/Careers\n", encoding="utf-8-sig")
    entries = [("workday", "ACME/wd5/careers"), ("workday", "acme/wd5/Other"),
               ("lever", "Added"), ("ashby", "employer?key=secret"), ("lever", "user@example.invalid"),
               ("lever", "private/path"), ("lever", "https://example.invalid/token")]
    state.write_text(json.dumps({"resolved": {str(i): dict(provider=p, slug=s)
                                             for i, (p, s) in enumerate(entries)}}), encoding="utf-8-sig")
    assert main([str(csv), str(state), "--configured", "lever:added"]) == 0
    output = capsys.readouterr()
    for _, private_slug in entries[3:]:
        assert private_slug not in output.out + output.err
    assert output.out.splitlines()[1:] == ['["workday", "acme/wd5/Other"]']


def test_deferred_or_incomplete_data_never_yields_partial_results(tmp_path, capsys):
    csv, state = tmp_path / "private.csv", tmp_path / "old.json"
    csv.write_text("company,board,slug\nA,lever,a\n")
    for raw in ('{}', '{"resolved":{},"resolved":{}}', '{"resolved":{"secret":null}}',
                '{"resolved":{},"additional_sources":{"secret":[]}}'):
        state.write_text(raw)
        assert main([str(csv), str(state)]) == 1
        output = capsys.readouterr()
        assert not output.out and "secret" not in output.err
    state.write_text('{"resolved":{}}')
    for raw in ("company,board,slug,Slug\nA,lever,a,b\n", "company,board,slug\nA,lever\n",
                "company,board,slug\nA,lever,a,extra\n"):
        csv.write_text(raw)
        assert main([str(csv), str(state)]) == 1
        assert not capsys.readouterr().out
    csv.write_text("company,board,slug\nA,lever,a\n")
    waiting = tmp_path / "old.waiting-123.json"
    waiting.write_text("secret")
    assert main([str(csv), str(state)]) == 1
    output = capsys.readouterr()
    assert not output.out and "Deferred" in output.err and waiting.read_text() == "secret"


def test_direct_source_command_does_not_start_maintenance(tmp_path):
    import os
    from pathlib import Path
    import subprocess
    import sys

    from fixture_isolation import sanitized_environment

    csv, state = tmp_path / "old.csv", tmp_path / "old.json"
    csv.write_text("company,board,slug\nA,lever,a\n")
    state.write_text('{"resolved":{}}')
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    script = Path(__file__).resolve().parents[1] / "jobwatcher" / "recovery_audit.py"
    env = sanitized_environment(os.environ)
    env["JOBWATCHER_HOME"] = str(tmp_path)
    proc = subprocess.run([sys.executable, "-B", str(script), csv.name, state.name],
                          cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0 and "Nothing was added" in proc.stdout
    assert before == {p: p.read_bytes() for p in tmp_path.iterdir()}


def test_unknown_versions_and_invalid_state_never_emit_candidates(tmp_path, capsys):
    csv, state = tmp_path / "private.csv", tmp_path / "private.json"
    csv.write_text("company,board,slug\nA,lever,a\n")
    for invalid in ({"version": 99}, {"state_version": 1}, {"schema_version": None},
                    {"company_changes_waiting": []}, {"unexpected": float("nan")},
                    {"additional_sources": {"A": {"alt": {"provider": "", "slug": "b"}}}}):
        state.write_text(json.dumps({"resolved": {"B": {"provider": "lever", "slug": "hidden"}}, **invalid}))
        assert main([str(csv), str(state)]) == 1
        output = capsys.readouterr()
        assert not output.out and "private" not in output.err and "hidden" not in output.err
    state.write_text('{"resolved":{}}')
    csv.write_text("company,board,slug\nA,lever,a\x00\n")
    assert main([str(csv), str(state)]) == 1


def test_linked_directory_or_file_refused_before_reading(tmp_path, capsys, monkeypatch):
    from pathlib import Path
    from types import SimpleNamespace
    import stat

    private = tmp_path / "private"
    private.mkdir()
    csv, state = private / "watch.csv", private / "state.json"
    csv.write_text("company,board,slug\nA,lever,a\n")
    state.write_text('{"resolved":{}}')
    opened = []
    original_open = Path.open

    def observe_open(path, *args, **kwargs):
        if path in (csv, state):
            opened.append(path)
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", observe_open)
    # Verify the observer sees both real input reads before simulating unsafe metadata.
    assert main([str(csv), str(state)]) == 0
    assert set(opened) == {csv, state}
    opened.clear()
    capsys.readouterr()

    original = Path.lstat
    for target, mode, attrs in ((csv, stat.S_IFLNK, 0), (state, stat.S_IFLNK, 0),
                                (private, stat.S_IFLNK, 0),
                                (private, stat.S_IFDIR, stat.FILE_ATTRIBUTE_REPARSE_POINT)):
        def linked(path):
            if path == target:
                return SimpleNamespace(st_mode=mode, st_file_attributes=attrs)
            return original(path)

        monkeypatch.setattr(Path, "lstat", linked)
        assert main([str(csv), str(state)]) == 1
        output = capsys.readouterr()
        assert not output.out and "private" not in output.err
        assert not opened
