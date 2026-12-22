"""Removing pystray and Pillow left by earlier versions: only from a positively identified Pathfinder environment,
only what nothing else needs. Synthetic environments and package metadata; nothing is uninstalled here."""
import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

from jobwatcher import retired, updates

if retired._marker_class() is None:  # packaging, or the copy inside pip: every Pathfinder environment has pip
    pytest.skip("no marker evaluator in this Python", allow_module_level=True)


class Dist:
    def __init__(self, name, requires=(), files=None):
        self.metadata = {"Name": name}
        self.requires = list(requires)
        self.files = {"INSTALLER": "pip\n", **(files or {})}

    def read_text(self, name):
        return self.files.get(name)


def owner(root, extra_requires=()):
    url = (root).resolve().as_uri()
    return Dist("jobwatcher", ["requests>=2", 'fastapi>=0.1; extra == "app"', 'pywebview>=5; extra == "app"',
                               'plyer; extra == "extras"', 'pytest>=8; extra == "dev"', *extra_requires],
                {"direct_url.json": json.dumps({"url": url, "dir_info": {"editable": True}}), "REQUESTED": ""})


def pathfinder_env(tmp_path, cfg="home = /usr/bin\ninclude-system-site-packages = false\n", manifest=True):
    root = tmp_path / "Pathfinder"
    venv = root / ".venv"
    venv.mkdir(parents=True)
    (venv / "pyvenv.cfg").write_text(cfg, encoding="utf-8")
    if manifest:
        (venv / retired.MANIFEST).write_text(json.dumps({"shortcuts": [], "minimal": False}), encoding="utf-8")
    return root, venv


def standard(root, *extra):
    return [owner(root), Dist("requests", ["urllib3"]), Dist("urllib3"), Dist("fastapi", ["starlette"]),
            Dist("starlette"), Dist("pywebview", ['pythonnet; sys_platform == "win32"', "bottle"]), Dist("bottle"),
            Dist("plyer"), Dist("pystray", ["Pillow", "six"]), Dist("Pillow"), Dist("six"), Dist("pip"),
            Dist("setuptools"), *extra]


def decide(root, venv, dists, **kw):
    return retired.decide(prefix=str(venv), base_prefix="/usr", root=root, dists=dists, **kw)


@pytest.fixture(autouse=True)
def no_opt_out(monkeypatch):
    monkeypatch.delenv("PATHFINDER_KEEP_RETIRED_PACKAGES", raising=False)


def test_pathfinders_own_environment_loses_both(tmp_path):
    root, venv = pathfinder_env(tmp_path)
    d = decide(root, venv, standard(root))
    assert d.remove == ["pystray", "pillow"] and not d.skipped and not d.keep


def test_nothing_retired_installed_is_silent(tmp_path):
    root, venv = pathfinder_env(tmp_path)
    dists = [x for x in standard(root) if x.metadata["Name"] not in ("pystray", "Pillow")]
    d = decide(root, venv, dists)
    assert d.remove == [] and not d.skipped and retired.guidance(d) == ""


def test_a_system_python_is_never_touched(tmp_path):
    root, venv = pathfinder_env(tmp_path)
    d = retired.decide(prefix="/usr", base_prefix="/usr", root=root, dists=standard(root))
    assert d.remove == [] and "not running in a virtual environment" in d.skipped


def test_a_virtual_environment_elsewhere_is_shared_not_pathfinders(tmp_path):
    root, _ = pathfinder_env(tmp_path)
    other = tmp_path / "work" / "venv"
    other.mkdir(parents=True)
    (other / "pyvenv.cfg").write_text("include-system-site-packages = false\n")
    (other / retired.MANIFEST).write_text("{}")
    d = decide(root, other, standard(root))
    assert d.remove == [] and "not the .venv folder" in d.skipped


def test_an_environment_that_sees_system_packages_is_skipped(tmp_path):
    root, venv = pathfinder_env(tmp_path, cfg="include-system-site-packages = true\n")
    d = decide(root, venv, standard(root))
    assert d.remove == [] and "system's packages" in d.skipped


def test_a_legacy_install_without_the_install_record_is_skipped_with_guidance(tmp_path):
    root, venv = pathfinder_env(tmp_path, manifest=False)
    d = decide(root, venv, standard(root))
    assert d.remove == [] and "Install Pathfinder" in d.skipped
    note = retired.guidance(d, python="PY")
    assert '"PY" -m pip uninstall pystray Pillow' in note and "If nothing else you use needs them" in note


@pytest.mark.parametrize("direct_url", [
    None,  # installed from an index, not this folder
    json.dumps({"url": "file:///somewhere/else", "dir_info": {"editable": True}}),
    "not json",
])
def test_pathfinder_must_be_installed_from_this_folder(tmp_path, direct_url):
    root, venv = pathfinder_env(tmp_path)
    dists = standard(root)
    dists[0].files["direct_url.json"] = direct_url
    d = decide(root, venv, dists)
    assert d.remove == [] and "not installed in this environment from this folder" in d.skipped


def test_a_non_editable_copy_from_this_folder_is_not_pathfinders_install(tmp_path):
    root, venv = pathfinder_env(tmp_path)
    dists = standard(root)
    dists[0].files["direct_url.json"] = json.dumps({"url": root.resolve().as_uri(), "dir_info": {}})
    assert decide(root, venv, dists).remove == []


def test_another_project_sharing_the_environment_keeps_everything(tmp_path):
    root, venv = pathfinder_env(tmp_path)
    d = decide(root, venv, standard(root, Dist("matplotlib", ["pillow>=8"])))
    assert d.remove == [] and "other packages share this environment (matplotlib)" in d.skipped


def test_a_package_installed_by_hand_keeps_everything(tmp_path):
    root, venv = pathfinder_env(tmp_path)
    dists = standard(root)
    next(x for x in dists if x.metadata["Name"] == "bottle").files["REQUESTED"] = ""
    d = decide(root, venv, dists)
    assert d.remove == [] and "installed into it by hand (bottle)" in d.skipped


def test_pillow_installed_by_name_stays_and_pystray_goes(tmp_path):
    root, venv = pathfinder_env(tmp_path)
    dists = standard(root)
    next(x for x in dists if x.metadata["Name"] == "Pillow").files["REQUESTED"] = ""
    d = decide(root, venv, dists)
    assert d.remove == ["pystray"] and "installed by name" in d.keep["pillow"]
    assert "Kept pillow" in retired.guidance(d)


def test_pystray_kept_by_name_keeps_the_pillow_it_needs(tmp_path):
    root, venv = pathfinder_env(tmp_path)
    dists = standard(root)
    next(x for x in dists if x.metadata["Name"] == "pystray").files["REQUESTED"] = ""
    d = decide(root, venv, dists)
    assert d.remove == [] and set(d.keep) == {"pystray", "pillow"}


def test_a_package_not_installed_by_pip_is_left_alone(tmp_path):
    root, venv = pathfinder_env(tmp_path)
    dists = standard(root)
    next(x for x in dists if x.metadata["Name"] == "Pillow").files["INSTALLER"] = "conda\n"
    d = decide(root, venv, dists)
    assert d.remove == ["pystray"] and "not installed by pip" in d.keep["pillow"]


def test_a_pathfinder_dependency_that_still_requires_pillow_keeps_it(tmp_path):
    root, venv = pathfinder_env(tmp_path)
    dists = standard(root)
    next(x for x in dists if x.metadata["Name"] == "starlette").requires.append("pillow>=10")
    d = decide(root, venv, dists)
    assert d.remove == ["pystray"] and "still requires it" in d.keep["pillow"]


def test_an_optional_dependency_counts_only_when_its_extra_was_requested(tmp_path):
    root, venv = pathfinder_env(tmp_path)
    dists = standard(root)
    next(x for x in dists if x.metadata["Name"] == "bottle").requires.append('Pillow; extra == "images"')
    assert decide(root, venv, dists).remove == ["pystray", "pillow"]  # bottle was installed without [images]
    next(x for x in dists if x.metadata["Name"] == "pywebview").requires[1] = "bottle[images]"
    d = decide(root, venv, dists)
    assert d.remove == ["pystray"] and "still requires it" in d.keep["pillow"]


def test_pathfinders_own_optional_extras_count_only_when_installed(tmp_path):
    root, venv = pathfinder_env(tmp_path)
    dists = standard(root)
    dists[0].requires.append('Pillow; extra == "app"')  # a future version that needs it again
    assert decide(root, venv, dists).keep["pillow"] == "another installed package still requires it"
    dists[0].requires[-1] = 'Pillow; extra == "dev"'  # the dev extra is not what Install Pathfinder installs
    assert decide(root, venv, dists).remove == ["pystray", "pillow"]


def test_a_requirement_whose_marker_does_not_apply_here_does_not_count(tmp_path):
    root, venv = pathfinder_env(tmp_path)
    dists = standard(root)
    next(x for x in dists if x.metadata["Name"] == "bottle").requires.append('pillow; sys_platform == "nonexistent"')
    assert decide(root, venv, dists).remove == ["pystray", "pillow"]


def test_without_a_marker_evaluator_nothing_is_removed(tmp_path):
    root, venv = pathfinder_env(tmp_path)
    d = decide(root, venv, standard(root), marker_class=None)
    assert d.remove == [] and "markers could not be read" in d.skipped


def test_an_unreadable_marker_means_nothing_is_removed(tmp_path):
    root, venv = pathfinder_env(tmp_path)
    dists = standard(root)
    next(x for x in dists if x.metadata["Name"] == "bottle").requires.append("pillow; this is not a marker")
    d = decide(root, venv, dists)
    assert d.remove == [] and "could not be evaluated" in d.skipped


def test_the_opt_out_keeps_everything(tmp_path, monkeypatch):
    root, venv = pathfinder_env(tmp_path)
    monkeypatch.setenv("PATHFINDER_KEEP_RETIRED_PACKAGES", "1")
    assert decide(root, venv, standard(root)).remove == []


def test_main_uninstalls_only_what_was_decided_and_never_fails(monkeypatch, capsys):
    ran = []
    monkeypatch.setattr(retired, "decide", lambda: retired.Decision(remove=["pystray"], keep={"pillow": "x"}))
    monkeypatch.setattr(retired.subprocess, "run", lambda cmd, **k: ran.append(cmd) or SimpleNamespace(returncode=0))
    assert retired.main() == 0
    assert ran and ran[0][-1] == "pystray" and "pillow" not in ran[0]
    assert "Kept pillow" in capsys.readouterr().out
    ran.clear()
    monkeypatch.setattr(retired, "decide", lambda: retired.Decision(skipped="other packages share this environment"))
    assert retired.main() == 0 and ran == []
    assert "pip uninstall pystray Pillow" in capsys.readouterr().out

    def broken():
        raise RuntimeError("boom")
    monkeypatch.setattr(retired, "decide", broken)
    assert retired.main() == 0 and ran == []


def test_the_real_test_environment_is_not_mistaken_for_pathfinders():
    # This test run's own Python is not Pathfinder's installed .venv with its install record.
    d = retired.decide()
    assert d.remove == []


# ---- updates and the tray lifecycle
def test_an_update_never_removes_the_tray_library_this_process_uses(monkeypatch):
    ran = []
    monkeypatch.setattr(updates.subprocess, "run", lambda *a, **k: ran.append(a))
    monkeypatch.setitem(sys.modules, "pystray", SimpleNamespace())
    assert updates.remove_retired_packages() is False and ran == []


def test_on_windows_a_loaded_pillow_waits_for_the_next_finished_update(monkeypatch, caplog):
    ran = []
    monkeypatch.setattr(updates.subprocess, "run", lambda *a, **k: ran.append(a))
    monkeypatch.delitem(sys.modules, "pystray", raising=False)
    monkeypatch.setitem(sys.modules, "PIL", SimpleNamespace())
    monkeypatch.setattr(updates.sys, "platform", "win32")
    with caplog.at_level("INFO"):
        assert updates.remove_retired_packages() is False and ran == []
    assert "before the app loads" in caplog.text


def test_the_cleanup_runs_by_path_so_it_never_imports_pillow(monkeypatch):
    seen, real_run = [], subprocess.run
    monkeypatch.delitem(sys.modules, "pystray", raising=False)
    monkeypatch.setattr(updates.sys, "platform", "linux")
    monkeypatch.setattr(updates.subprocess, "run", lambda cmd, **k: seen.append(cmd) or SimpleNamespace(stdout=""))
    updates.remove_retired_packages()
    assert seen[0][1] == "-I" and seen[0][2].endswith("retired.py")
    script = retired.SOURCE_ROOT / "jobwatcher" / "retired.py"
    monkeypatch.undo()
    out = real_run([sys.executable, "-I", "-c",
                          f"import runpy, sys; runpy.run_path({str(script)!r}, run_name='check');"
                          "print(sorted(m for m in ('jobwatcher', 'openpyxl', 'PIL') if m in sys.modules))"],
                         capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "[]", out.stderr


def test_an_update_logs_what_the_cleanup_said(monkeypatch, caplog):
    monkeypatch.setattr(updates.sys, "platform", "linux")
    monkeypatch.delitem(sys.modules, "pystray", raising=False)
    monkeypatch.setattr(updates.subprocess, "run",
                        lambda *a, **k: SimpleNamespace(returncode=0, stdout="Removed packages Pathfinder no longer uses: pystray\n"))
    with caplog.at_level("INFO"):
        assert updates.remove_retired_packages() is True
    assert "Removed packages Pathfinder no longer uses: pystray" in caplog.text


def test_an_update_survives_a_cleanup_that_hangs(monkeypatch):
    monkeypatch.setattr(updates.sys, "platform", "linux")
    monkeypatch.delitem(sys.modules, "pystray", raising=False)

    def hang(*a, **k):
        raise subprocess.TimeoutExpired("pip", 120)
    monkeypatch.setattr(updates.subprocess, "run", hang)
    assert updates.remove_retired_packages() is False


def test_the_installer_runs_the_cleanup_only_after_writing_its_install_record():
    text = (retired.SOURCE_ROOT / "install" / "install.py").read_text(encoding="utf-8")
    assert text.index("MANIFEST.write_text(") < text.index('"jobwatcher" / "retired.py"')
