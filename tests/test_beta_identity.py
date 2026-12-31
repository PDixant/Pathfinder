"""Pathfinder Beta is a second app. Each test starts it the way a person would: no test switch, its own process."""
import json
import os
import subprocess
import sys
import textwrap
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FAKE_BROWSER = "import webbrowser; webbrowser.open = lambda *a, **k: True\n"


@pytest.fixture
def person(tmp_path):
    """The environment of someone who has Pathfinder installed, with nothing pointing at a test folder."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("JOBWATCHER_", "PATHFINDER_", "XDG_"))}
    home = tmp_path / "home"
    env.update(HOME=str(home), USERPROFILE=str(home), APPDATA=str(home / "Roaming"), LOCALAPPDATA=str(home / "Local"),
               PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1", PYTHON_KEYRING_BACKEND="keyring.backends.null.Keyring")
    home.mkdir()
    return env


def ask(code, env, **extra):
    r = subprocess.run([sys.executable, "-c", "import json\n" + textwrap.dedent(code)], env={**env, **extra}, cwd=env["HOME"],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout.splitlines()[-1])


def test_nothing_is_shared_with_the_stable_app(person):
    names = ask("""
        from jobwatcher import channel
        print(json.dumps([channel.CHANNEL, channel._CHANNELS]))""", person)
    assert names[0] == "beta"
    stable, beta = names[1]["stable"], names[1]["beta"]
    assert set(stable) == set(beta)
    for name in ("APP_NAME", "APP_ID", "KEY_SERVICE", "BUNDLE_ID", "DESKTOP_FILE", "DEV_PORT"):
        assert stable[name] != beta[name], name
    assert not set(stable["COMMANDS"]) & set(beta["COMMANDS"]) and not set(stable["FOLDERS"].values()) & set(beta["FOLDERS"].values())
    assert beta["OLD_APP_NAMES"] == [], "it must not rename or remove shortcuts of the app it lives beside"


def test_the_whole_app_uses_the_beta_identity(person):
    got = ask("""
        import jobwatcher as jw
        from jobwatcher import channel, keys, maintenance, system, desktop
        print(json.dumps([jw.APP_NAME, jw.APP_ID, keys.SERVICE, system.VALUE, list(system.OLD_VALUES), system._autostart_file().name,
                          str(jw.BASE), str(maintenance.data_dir()), str(channel.user_data_dir()), desktop.DEV_PORT]))""", person)
    assert got[:6] == ["Pathfinder Beta", "PDixant.Pathfinder.Beta", "Pathfinder Beta", "Pathfinder Beta", [], "pathfinder-beta.desktop"]
    assert got[6] == got[7] == got[8], "run from a folder with the source, its data still goes to its own place"
    assert person["HOME"] in got[6] and Path(got[6]) != ROOT and got[9] == 8766


def test_a_folder_of_the_stable_app_is_left_alone(person, tmp_path):
    theirs = tmp_path / "theirs"
    theirs.mkdir()
    (theirs / "my_settings.toml").write_text("[jobs]\n")
    (theirs / "postings.db").write_bytes(b"their jobs")
    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in theirs.iterdir()}
    r = subprocess.run([sys.executable, str(ROOT / "app.py"), "--browser"], env={**person, "JOBWATCHER_HOME": str(theirs)},
                       capture_output=True, text=True, timeout=120, cwd=person["HOME"])
    assert r.returncode == 1 and "belongs to Pathfinder" in r.stdout
    assert {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in theirs.iterdir()} == before
    r = subprocess.run([sys.executable, str(ROOT / "job_watcher.py"), "--refilter"], env={**person, "JOBWATCHER_HOME": str(theirs)},
                       capture_output=True, text=True, timeout=120, cwd=person["HOME"])
    assert r.returncode != 0 and {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in theirs.iterdir()} == before


def test_the_test_switch_does_nothing_with_a_real_folder(person):
    code = "from jobwatcher import channel\nprint(json.dumps(channel.CHANNEL))"
    folder = str(Path(ROOT.anchor) / "not-temporary")
    off = {"PATHFINDER_TEST_AS_STABLE": "1", "GITHUB_ACTIONS": ""}
    assert ask(code, person, **off) == "beta"
    assert ask(code, person, **off, JOBWATCHER_HOME=folder) == "beta"


def copy_of_the_app(folder):
    (folder / "jobwatcher").mkdir(parents=True)
    (folder / "jobwatcher" / "channel.py").write_bytes((ROOT / "jobwatcher" / "channel.py").read_bytes())
    return folder


def who(folder, env):
    code = f"""
        import importlib.util
        spec = importlib.util.spec_from_file_location("channel", {str(folder / "jobwatcher" / "channel.py")!r})
        channel = importlib.util.module_from_spec(spec); spec.loader.exec_module(channel)
        print(json.dumps([channel.CHANNEL, channel.UPDATES, channel.DATA_IN_SOURCE]))"""
    return ask(code, {k: v for k, v in env.items() if k != "PYTHONPATH"})


def test_a_copy_of_the_normal_app_never_turns_into_the_beta(person, tmp_path):
    """v1.10.0 follows main. If this code got there too early, those people keep their jobs, and still get the next update."""
    git = lambda folder, *args: subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True, capture_output=True)  # noqa: E731
    assert who(copy_of_the_app(tmp_path / "plain"), person)[0] == "beta"

    download = copy_of_the_app(tmp_path / "download")
    (download / ".jobwatcher-version").write_text("{}")
    assert who(download, person) == ["stable", True, True]

    hub, clone = tmp_path / "hub.git", tmp_path / "clone"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(hub)], check=True)
    subprocess.run(["git", "clone", "-q", str(hub), str(clone)], check=True, capture_output=True)
    copy_of_the_app(clone)
    git(clone, "checkout", "-q", "-B", "main"), git(clone, "add", "."), git(clone, "commit", "-qm", "x"), git(clone, "push", "-qu", "origin", "main")
    assert who(clone, person) == ["stable", True, True]
    git(clone, "checkout", "-q", "-b", "mine", "--track", "origin/main")
    assert who(clone, person)[0] == "stable", "any branch that follows main updates itself from it"
    git(clone, "push", "-q", "origin", "main:prod-beta"), git(clone, "fetch", "-q"), git(clone, "checkout", "-q", "-b", "prod-beta", "--track", "origin/prod-beta")
    assert who(clone, person)[0] == "beta"
    git(clone, "checkout", "-q", "-b", "commercial/x", "--no-track")
    assert who(clone, person)[0] == "beta"
    git(clone, "worktree", "add", "-q", str(tmp_path / "beside"), "main"), git(clone, "worktree", "add", "-q", str(tmp_path / "beta"), "prod-beta", "--force")
    assert who(tmp_path / "beside", person)[0] == "stable" and who(tmp_path / "beta", person)[0] == "beta"


@pytest.mark.skipif("main" not in (os.environ.get("GITHUB_BASE_REF"), os.environ.get("GITHUB_REF_NAME")), reason="only for main")
def test_main_is_never_called_the_beta():
    """A fresh download has nothing that says which app it is, so main itself has to say so."""
    assert '\nCHANNEL = "stable"\n' in (ROOT / "jobwatcher" / "channel.py").read_text(encoding="utf-8")


def test_updates_are_off_and_never_ask_github(person):
    got = ask("""
        import logging, requests
        from fastapi.testclient import TestClient
        asked = []
        requests.get = requests.Session.request = lambda *a, **k: asked.append(a)
        from jobwatcher.server import create_app
        app = TestClient(create_app("t", schedule=False), headers={"X-Token": "t"}, base_url="http://127.0.0.1")
        shown, tried = app.get("/api/update?force=true").json(), app.post("/api/update/apply", json={})
        print(json.dumps([shown, tried.status_code, tried.json()["detail"], len(asked)]))""", person)
    assert got[0]["newer"] is False and got[0]["can_update"] is False and "doesn't update itself" in got[0]["problem"]
    assert got[1] == 400 and "doesn't update itself" in got[2] and got[3] == 0


def test_both_apps_run_at_the_same_time(person):
    """The stable identity stands in for the stable app (its values are what every copy uses today)."""
    home = Path(person["HOME"])
    stable_data = home / "stable-data"
    code = FAKE_BROWSER + "import sys; from jobwatcher.desktop import main; sys.exit(main(['--browser']))"
    # Asked before anything runs: asking also sets up the beta's folder, and Windows refuses two copies of one file at once.
    data = {"stable": stable_data, "beta": Path(ask("from jobwatcher import channel\nprint(json.dumps(str(channel.user_data_dir())))", person))}
    running = {}
    try:
        for name, extra in (("stable", {"JOBWATCHER_HOME": str(stable_data), "PATHFINDER_TEST_AS_STABLE": "1"}), ("beta", {})):
            if name == "stable":
                stable_data.mkdir()
            running[name] = subprocess.Popen([sys.executable, "-c", code], env={**person, **extra}, cwd=str(home),
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        seen = {}
        end = time.monotonic() + 60
        while len(seen) < 2 and time.monotonic() < end:
            for name, folder in data.items():
                marker = folder / ".app_window" / "instance.json"
                if name not in seen and marker.exists():
                    try:
                        seen[name] = json.loads(marker.read_text())
                    except ValueError:
                        pass
            time.sleep(0.2)
        assert set(seen) == {"stable", "beta"} and seen["stable"]["port"] != seen["beta"]["port"]

        def call(name, path, token=None):
            req = urllib.request.Request(f"http://127.0.0.1:{seen[name]['port']}/api/{path}", headers={"X-Token": token or seen[name]["token"]})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read())
        assert call("stable", "ping")["app"] == call("beta", "ping")["app"] == "jobwatcher"
        with pytest.raises(urllib.error.HTTPError):
            call("stable", "ping", token=seen["beta"]["token"])
        for name in seen:
            call(name, "setup")
        assert (data["beta"] / ".pathfinder-beta").exists() and not (data["stable"] / ".pathfinder-beta").exists()
        assert not any(p.is_relative_to(data["beta"]) for p in data["stable"].rglob("*"))
    finally:
        for process in running.values():
            process.terminate()
        for process in running.values():
            process.wait(20)


@pytest.mark.skipif(sys.platform == "win32", reason="the installer needs a real Windows profile there; CI installs it")
def test_the_installer_adds_a_second_app_and_removes_only_its_own(person, tmp_path):
    got = ask(f"""
        import importlib.util, sys
        from pathlib import Path
        spec = importlib.util.spec_from_file_location("install", {str(ROOT / "install" / "install.py")!r})
        inst = importlib.util.module_from_spec(spec); spec.loader.exec_module(inst)
        root = Path({str(tmp_path / "copy")!r}); (root / "jobwatcher" / "assets").mkdir(parents=True)
        for name in ("channel.py", "launch_escape.py", "retired.py"):
            (root / "jobwatcher" / name).write_bytes((Path({str(ROOT)!r}) / "jobwatcher" / name).read_bytes())
        (root / "jobwatcher" / "assets" / "icon.png").write_bytes(b"png")
        inst.configure(root)
        (inst.VENV / "bin").mkdir(parents=True); inst.PYTHON.symlink_to(sys.executable)
        inst.pip_install = lambda *a: None
        inst.run = lambda *a, **k: None
        bin_dir = Path.home() / ".local" / "bin"; bin_dir.mkdir(parents=True)
        apps = Path.home() / ".local" / "share" / "applications"; apps.mkdir(parents=True)
        for name in ("pathfinder", "jobwatcher"): (bin_dir / name).write_text("stable")
        (apps / "jobwatcher.desktop").write_text("stable")
        inst.install(minimal=True)
        made = json.loads(inst.MANIFEST.read_text())
        there = [Path(p).exists() or Path(p).is_symlink() for p in made["shortcuts"] + made["commands"]]
        inst.uninstall()
        gone = [not (Path(p).exists() or Path(p).is_symlink()) for p in made["shortcuts"] + made["commands"]]
        print(json.dumps([[Path(p).name for p in made["commands"]], [Path(p).name for p in made["shortcuts"]], all(there), all(gone),
                          [(bin_dir / n).read_text() for n in ("pathfinder", "jobwatcher")], (apps / "jobwatcher.desktop").read_text()]))""", person)
    assert got[0] == ["pathfinder-beta"] and all("beta" in name.lower() for name in got[1]) and got[2] and got[3]
    assert got[4] == ["stable", "stable"] and got[5] == "stable"


def test_the_beta_installer_shares_nothing_with_the_stable_one():
    import re
    stable, beta = ((ROOT / "packaging" / f"{n}.iss").read_text(encoding="utf-8") for n in ("pathfinder", "pathfinder-beta"))
    one = lambda text, name: re.search(rf"^{name}=(.+)$", text, re.M)[1]  # noqa: E731
    for name in ("AppId", "AppName", "DefaultDirName", "DefaultGroupName", "OutputBaseFilename", "UninstallDisplayName"):
        assert one(stable, name) != one(beta, name), name
    rules = "\n".join(x for x in beta.splitlines() if not x.startswith(";"))
    assert not re.search(r"JobWatcher|Job Watcher|\\Pathfinder\\|\\Pathfinder\.exe|PDixant\.Pathfinder\"|\[Registry\]|\[InstallDelete\]|WizardSilent", rules)
    assert "PDixant.Pathfinder.Beta" in rules and "unsigned" in one(beta, "OutputBaseFilename")
    for n in ("pathfinder.iss", "pathfinder.spec"):  # Pathfinder's own build stays impossible from here
        assert re.search(r"#error|raise SystemExit", (ROOT / "packaging" / n).read_text(encoding="utf-8"))
    flow = (ROOT / ".github" / "workflows" / "beta-installers.yml").read_text(encoding="utf-8")
    assert "secrets." not in flow and "contents: read" in flow and not re.search(r"write|gh release|create-release", flow)
