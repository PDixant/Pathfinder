"""Makes and checks the signed description of a packaged Windows release. For the owner, by hand; needs `pip install cryptography`.

    python packaging/sign_update.py keygen C:\\Keys\\pathfinder-update.pem
        Makes a key, asks for a password, and writes it outside this folder. Prints the public half for
        jobwatcher/assets/update_trust.json. Keep the file and the password apart, with a copy offline. Never commit it.
    python packaging/sign_update.py sign --key C:\\Keys\\pathfinder-update.pem --version 1.11.0 --files dist\\release
        Reads PathfinderSetup.exe and PathfinderPortable.zip in that folder and writes update.json and update.json.sig there.
    python packaging/sign_update.py check --files dist\\release
        Checks both files against that description, with the keys in update_trust.json.

For Pathfinder Beta add --channel beta to each command: its own key, file names and update_trust_beta.json.

It uploads nothing and publishes nothing. See docs/architecture/packaged-updates.md."""
import argparse
import base64
import datetime as dt
import getpass
import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def crypto():
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    except ImportError:
        raise SystemExit("This needs one more package: pip install cryptography") from None
    return serialization, Ed25519PrivateKey


def public_of(private):
    serialization, _ = crypto()
    return private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def keygen(path, password):
    from jobwatcher.packaged import key_id
    serialization, Private = crypto()
    path = Path(path).expanduser().resolve()
    if path == ROOT or ROOT in path.parents:
        raise SystemExit("Choose a place outside the Pathfinder folder, so the key can never be committed.")
    if not password:
        raise SystemExit("The key needs a password.")
    private = Private.generate()
    data = private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.BestAvailableEncryption(password))
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:  # never over an existing key
        file.write(data)
    public = public_of(private)
    return {key_id(public): base64.b64encode(public).decode()}


def describe(files, version, channel, days=365, arch="x64", now=None):
    from jobwatcher.packaged import FILES, version_tuple
    version_tuple(version)
    now = (now or dt.datetime.now(dt.timezone.utc)).replace(microsecond=0)
    artifacts = []
    for kind, name in FILES.items():
        path = Path(files) / name
        if path.exists():
            artifacts.append({"type": kind, "name": name, "size": path.stat().st_size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    if not artifacts:
        raise SystemExit(f"None of {', '.join(FILES.values())} is in {files}.")
    return json.dumps({"schema": 1, "app": "pathfinder", "channel": channel, "version": version, "platform": "windows", "arch": arch,
                       "issued": now.isoformat(), "expires": (now + dt.timedelta(days=days)).isoformat(), "artifacts": artifacts}, indent=1).encode()


def sign(manifest, *privates):
    from jobwatcher.packaged import CONTEXT, key_id
    return json.dumps({"signatures": [{"key": key_id(public_of(p)), "sig": base64.b64encode(p.sign(CONTEXT + manifest)).decode()} for p in privates]}).encode()


def load(path):
    serialization, _ = crypto()
    data = Path(path).read_bytes()
    try:
        return serialization.load_pem_private_key(data, getpass.getpass(f"Password for {Path(path).name}: ").encode())
    except ValueError:
        raise SystemExit("That password doesn't open the key.") from None


def check(files, trusted=None):
    from jobwatcher import packaged
    trusted = trusted or packaged.trust()
    if not trusted:
        raise SystemExit(f"jobwatcher/assets/{packaged.TRUST_FILE} has no usable key.")
    data = packaged.verify((Path(files) / packaged.MANIFEST).read_bytes(), (Path(files) / packaged.SIGNATURE).read_bytes(), trusted)
    for a in data["artifacts"]:
        path = Path(files) / a["name"]
        if path.stat().st_size != a["size"] or packaged.digest_of(path) != a["sha256"]:
            raise SystemExit(f"{a['name']} is not the file that was signed.")
    if data["channel"] != trusted["channel"]:
        raise SystemExit(f"The description is for another channel than {packaged.TRUST_FILE}.")
    return data


def main(argv=None):
    from jobwatcher import packaged
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    todo = parser.add_subparsers(dest="todo", required=True)
    k = todo.add_parser("keygen")
    k.add_argument("path")
    k.add_argument("--channel", default="stable", choices=("stable", "beta"))
    s = todo.add_parser("sign")
    s.add_argument("--key", required=True, action="append", help="twice while changing keys: the old one and the new one")
    s.add_argument("--version", required=True)
    s.add_argument("--channel", default="stable", choices=("stable", "beta"))
    s.add_argument("--files", required=True, type=Path)
    c = todo.add_parser("check")
    c.add_argument("--files", required=True, type=Path)
    c.add_argument("--channel", default="stable", choices=("stable", "beta"))
    args = parser.parse_args(argv)
    packaged.flavour(args.channel == "beta")  # the beta has its own file names, trust file and version form
    if args.todo == "keygen":
        first = getpass.getpass("A password for the new key: ")
        if first != getpass.getpass("The same password again: "):
            raise SystemExit("Those were different. Nothing was made.")
        print(f"Add this to \"keys\" in jobwatcher/assets/{packaged.TRUST_FILE}. It is public:\n  " + json.dumps(keygen(args.path, first.encode())))
    elif args.todo == "sign":
        manifest = describe(args.files, args.version, args.channel)
        signature = sign(manifest, *(load(k) for k in args.key))
        (args.files / "update.json").write_bytes(manifest)
        (args.files / "update.json.sig").write_bytes(signature)
        print(f"Signed {args.version} for {args.channel}. Now run: python packaging/sign_update.py check --files {args.files}")
    else:
        print(f"Good: {check(args.files)['version']}, signed by a key this app trusts.")


if __name__ == "__main__":
    main()
