# PyInstaller build of Pathfinder Beta, for Windows and macOS. A second app beside Pathfinder: packaging/pathfinder.spec stays the
# only build of that one and refuses to run here. From the main folder:
#     pip install -e ".[app]" pyinstaller
#     python packaging/beta_account.py          the account service, if there is one
#     pyinstaller --noconfirm packaging/pathfinder-beta.spec
import importlib.util
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent
found = importlib.util.spec_from_file_location("channel", ROOT / "jobwatcher" / "channel.py")
channel = importlib.util.module_from_spec(found)
found.loader.exec_module(channel)
if not channel.BETA:
    raise SystemExit("This folder isn't Pathfinder Beta.")
NAME, WINDOWS = channel.APP_NAME, sys.platform == "win32"
ICON = str(ROOT / "jobwatcher" / "assets" / ("icon.ico" if WINDOWS else "icon.png"))
VERSION = __import__("re").search(r'__version__ = "([\d.]+)"', (ROOT / "jobwatcher" / "__init__.py").read_text(encoding="utf-8"))[1]

datas = [(str(ROOT / "jobwatcher" / "ui_dist"), "jobwatcher/ui_dist"), (str(ROOT / "jobwatcher" / "assets"), "jobwatcher/assets")]
datas += [(str(ROOT / name), "defaults") for name in ("config.toml", "companies.csv", "CHANGELOG.md", "about_me.example.md", ".env.example", "resume_rules.example.md")]
service = ROOT / "jobwatcher" / "account_service.json"
datas += [(str(service), "jobwatcher")] if service.exists() else []
update = ROOT / "jobwatcher" / "update_build.json"  # packaging/update_build.py
datas += [(str(update), "jobwatcher")] if update.exists() else []

a = Analysis(
    [str(ROOT / "packaging" / "launch.py")], pathex=[str(ROOT)], datas=datas,
    hiddenimports=["outreach", "job_watcher", "tomlkit", "cryptography.hazmat.primitives.asymmetric.ed25519"] + collect_submodules("uvicorn") + collect_submodules("keyring.backends") + collect_submodules("jobwatcher"),
    excludes=["tkinter", "yfinance", "pandas", "numpy", "matplotlib", "pytest"],
)
pyz = PYZ(a.pure)
details = ROOT / "packaging" / "version_info.txt"
details = str(details) if WINDOWS and details.exists() else None
programs = [EXE(pyz, a.scripts, [], exclude_binaries=True, name=NAME, console=False, icon=ICON, version=details)]
if WINDOWS:  # the same for terminals. On a Mac the program inside the app does both
    programs.append(EXE(pyz, a.scripts, [], exclude_binaries=True, name="pathfinder-beta", console=True, icon=ICON, version=details))
folder = COLLECT(*programs, a.binaries, a.datas, name=NAME)
if sys.platform == "darwin":
    BUNDLE(folder, name=f"{NAME}.app", icon=ICON, bundle_identifier=channel.BUNDLE_ID, version=VERSION,
           info_plist={"CFBundleDisplayName": NAME, "NSHighResolutionCapable": True, "LSMinimumSystemVersion": "12.0"})
