r"""Signs a release's installer, on your own computer. The private key never goes into the repository or GitHub.

    python packaging/update_manifest.py keygen D:\keys\pathfinder-update.pem
    python packaging/update_manifest.py sign PathfinderBetaSetup-unsigned.exe --channel beta \
        --tag beta-v1.10.0-12 --key D:\keys\pathfinder-update.pem

keygen prints the public key, for the repository variable BETA_UPDATE_PUBLIC_KEY. sign writes update.json and
update.json.sig beside the installer; publish all three files with that tag. Needs: pip install cryptography
"""
import argparse
import base64
import getpass
import hashlib
import json
import re
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parent.parent
APPS = {"stable": ("PDixant.Pathfinder", r"v(\d+\.\d+\.\d+)"),
        "beta": ("PDixant.Pathfinder.Beta", r"beta-v(\d+\.\d+\.\d+)-(\d+)")}


def public_text(key):
    raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode()


def keygen(path, password):
    path = Path(path).resolve()
    if ROOT in path.parents:
        raise SystemExit("Keep the private key outside the Pathfinder folder.")
    key = Ed25519PrivateKey.generate()
    lock = serialization.BestAvailableEncryption(password) if password else serialization.NoEncryption()
    with open(path, "xb") as out:  # never writes over a key you already have
        out.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, lock))
    return public_text(key)


def sign(installer, channel, tag, key_path, password):
    app_id, shape = APPS[channel]
    match = re.fullmatch(shape, tag)
    if not match:
        raise SystemExit(f"A {channel} tag looks like " + ("beta-v1.10.0-12" if channel == "beta" else "v1.10.0"))
    installer = Path(installer)
    digest = hashlib.sha256()
    with open(installer, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    info = {"schema": 1, "channel": channel, "app_id": app_id, "platform": "windows-x64", "tag": tag, "version": match[1],
            "build": int(match[2]) if channel == "beta" else 0, "file": installer.name, "size": installer.stat().st_size,
            "sha256": digest.hexdigest()}
    key = serialization.load_pem_private_key(Path(key_path).read_bytes(), password=password or None)
    raw = (json.dumps(info, indent=1) + "\n").encode()
    (installer.parent / "update.json").write_bytes(raw)
    (installer.parent / "update.json.sig").write_bytes(base64.b64encode(key.sign(raw)) + b"\n")
    return public_text(key)


def main(argv):
    parser = argparse.ArgumentParser(description="Sign a Pathfinder installer for in-app updates.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("keygen").add_argument("key")
    signing = commands.add_parser("sign")
    signing.add_argument("installer")
    signing.add_argument("--channel", choices=sorted(APPS), required=True)
    signing.add_argument("--tag", required=True)
    signing.add_argument("--key", required=True)
    args = parser.parse_args(argv)
    password = getpass.getpass("Key password (leave empty for none): ").encode()
    if args.command == "keygen":
        print("Public key: " + keygen(args.key, password))
    else:
        print("Signed. Public key: " + sign(args.installer, args.channel, args.tag, args.key, password))


if __name__ == "__main__":
    main(sys.argv[1:])
