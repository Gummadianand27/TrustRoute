"""Export the approved Qwen manifest and its blobs to a checked local archive."""

import argparse
import hashlib
import json
import os
import tarfile
import tempfile
from pathlib import Path

MANIFEST = "manifests/registry.ollama.ai/library/qwen3.5/4b"
PIN = "2a654d98e6fba55d452b7043684e9b57a947e393bbffa62485a7aac05ee4eefd"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--models", type=Path,
                        default=Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama/models"))
    args = parser.parse_args()
    manifest = (args.models / MANIFEST).read_bytes()
    if hashlib.sha256(manifest).hexdigest() != PIN:
        raise SystemExit("Local model manifest does not match the approved digest.")
    model = json.loads(manifest)
    expected = {MANIFEST: PIN}
    for item in [model["config"], *model["layers"]]:
        algorithm, digest = item["digest"].split(":")
        if algorithm != "sha256" or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise SystemExit("Invalid model blob digest.")
        name = f"blobs/sha256-{digest}"
        if (args.models / name).stat().st_size != item["size"]:
            raise SystemExit(f"Wrong size for {name}.")
        expected[name] = digest

    with tempfile.TemporaryDirectory(dir=args.archive.resolve().parent) as work:
        draft = Path(work) / "model.tar"
        with tarfile.open(draft, "w") as archive:
            for name in expected:
                archive.add(args.models / name, arcname=name, recursive=False)
        with tarfile.open(draft, "r|") as archive:
            remaining = expected.copy()
            for member in archive:
                if not member.isfile() or member.name not in remaining:
                    raise SystemExit("Unexpected archive entry.")
                with archive.extractfile(member) as stream:
                    actual = hashlib.file_digest(stream, "sha256").hexdigest()
                if actual != remaining.pop(member.name):
                    raise SystemExit(f"Checksum mismatch for {member.name}.")
            if remaining:
                raise SystemExit("Incomplete model archive.")
        with draft.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        draft.rename(args.archive.resolve())
    print(f"{digest}  {args.archive.name}")


if __name__ == "__main__":
    main()
