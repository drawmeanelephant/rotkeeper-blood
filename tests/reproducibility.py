"""Verify two independent builds of the binary are byte-identical."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

PROJECT = Path(__file__).resolve().parents[1]
IGNORE = shutil.ignore_patterns(
    ".git", "vendor", "rotkeeper-blood", ".blood", ".trial", "__pycache__", ".DS_Store",
)


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build(dest, blood_src):
    env = os.environ.copy()
    env["BLOOD_SRC"] = str(blood_src)
    result = subprocess.run(["make", "build"], cwd=dest, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    binary = dest / "rotkeeper-blood"
    assert binary.exists(), binary
    return binary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blood-src", default=os.environ.get("BLOOD_SRC", str(PROJECT.parent / "blood")))
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    blood_src = Path(args.blood_src).resolve()
    with tempfile.TemporaryDirectory(prefix="rotkeeper-blood-repro-") as temp:
        root = Path(temp)
        first, second = root / "first", root / "second"
        shutil.copytree(PROJECT, first, ignore=IGNORE)
        shutil.copytree(PROJECT, second, ignore=IGNORE)
        binary_a = build(first, blood_src)
        binary_b = build(second, blood_src)
        hash_a, hash_b = sha256(binary_a), sha256(binary_b)
        size_a, size_b = binary_a.stat().st_size, binary_b.stat().st_size
        identical = hash_a == hash_b and size_a == size_b
        version = subprocess.run(
            [str(binary_a), "--version"], cwd=root, env={"PATH": "/nonexistent"},
            capture_output=True, text=True,
        )
        assert version.returncode == 0 and version.stdout.strip(), version
        local = PROJECT / "rotkeeper-blood"
        local_hash = sha256(local) if local.exists() else None
        report = {
            "blood_src": str(blood_src),
            "build_a": {"bytes": size_a, "sha256": hash_a},
            "build_b": {"bytes": size_b, "sha256": hash_b},
            "identical": identical,
            "local_binary_sha256": local_hash,
            "local_matches": local_hash == hash_a if local_hash else None,
            "version": version.stdout.strip(),
        }
        print(f"build A: {size_a:,} bytes sha256 {hash_a}")
        print(f"build B: {size_b:,} bytes sha256 {hash_b}")
        print(f"two independent builds: {'identical' if identical else 'DIFFER'}")
        if local_hash:
            print(f"local binary: {'matches' if local_hash == hash_a else 'differs'}")
        print(f"offline --version: {version.stdout.strip()}")
        if args.json:
            args.json.write_text(json.dumps(report, indent=2) + "\n")
        return 0 if identical else 1


if __name__ == "__main__":
    raise SystemExit(main())
