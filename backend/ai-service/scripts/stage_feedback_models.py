"""Stage the approved Hugging Face revision in two immutable Docker volumes."""
import argparse
import csv
import hashlib
import re
import os
import tarfile
import subprocess
import sys
from pathlib import Path

BUNDLES = {"service-binary-v13-5097": "FEEDBACK_MODEL_VOLUME", "primary-g2": "FEEDBACK_G2_VOLUME"}
FILES = ("model.onnx", "tokenizer.json", "manifest.json")
MANIFEST = Path(__file__).with_name("feedback_release") / "artifact_sha256.csv"
LABEL = "ai.storyfork.feedback.revision"

# Publish only verified files. A retry fills missing entries; existing bytes are never overwritten.
INSTALL = r"""
set -eu
cd /volume
tmp=/volume/.feedback-stage
mkdir "$tmp" || { echo "Volume staging is locked: $tmp" >&2; exit 1; }
trap 'rm -rf "$tmp"' EXIT
for name in model.onnx tokenizer.json manifest.json; do
    if [ -L "$name" ]; then exit 1; fi
    if [ ! -e "$name" ]; then
        cp "/source/$name" "$tmp/$name"
        (cd "$tmp" && printf '%s\n' "$1" | grep "  $name$" | sha256sum -c - >&2)
        chmod 0444 "$tmp/$name"
        mv "$tmp/$name" "$name"
    fi
done
printf '%s\n' "$1" | sha256sum -c - >&2
"""


def verify(path, size, expected):
    with path.open("rb") as source:
        if path.stat().st_size != size or hashlib.file_digest(source, "sha256").hexdigest() != expected:
            raise ValueError(f"Size or SHA256 mismatch: {path}")


def stage(repo, revision, destination, image, multi=False):
    bundles = {"three-stage/v13":"FEEDBACK_MODEL_VOLUME", "three-stage/A":"FEEDBACK_A_VOLUME", "three-stage/58B":"FEEDBACK_B_VOLUME"} if multi else BUNDLES
    manifest = MANIFEST.with_name("three_stage_sha256.csv") if multi else MANIFEST
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("revision must be a full 40-character lowercase commit SHA")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or repo.startswith("-"):
        raise ValueError("expected a Hugging Face model ID in namespace/name format")
    with manifest.open(encoding="utf-8-sig", newline="") as f:
        entries = list(csv.DictReader(f))
    paths = [r["path"] for r in entries]
    expected = {f"{bundle}/{name}" for bundle in bundles for name in FILES}
    if len(paths) != len(expected) or set(paths) != expected:
        raise ValueError("invalid release file list")
    directory = destination.resolve() / revision
    # Keep stdout reserved for the two Compose settings.
    if not multi or not all((directory / path).is_file() for path in paths):
        subprocess.run(["hf", "download", repo, *paths, "--revision", revision, "--local-dir", str(directory)],
                       check=True, stdout=sys.stderr)
    for r in entries:
        verify(directory / r["path"], int(r["bytes"]), r["sha256"])
    subprocess.run(["docker", "image", "inspect", image], check=True, stdout=subprocess.DEVNULL)
    volumes = {}
    for bundle, setting in bundles.items():
        name = f'storyfork-{bundle.replace("/", "-").lower()}-{revision}'
        subprocess.run(["docker", "volume", "create", "--label", f"{LABEL}={revision}", name],
                       check=True, stdout=subprocess.DEVNULL)
        label = subprocess.run(["docker", "volume", "inspect", "--format",
                                '{{index .Labels "' + LABEL + '"}}', name],
                               check=True, capture_output=True, text=True).stdout.strip()
        if label != revision:
            raise ValueError(f"volume ownership mismatch: {name}")
        sums = "\n".join(r["sha256"] + "  " + Path(r["path"]).name for r in entries
                         if r["path"].startswith(bundle + "/"))
        args = ["docker", "run", "--rm", "--user", "0:0", "--pull=never", "--network=none", "--read-only",
                "--mount", f"type=volume,source={name},target=/volume,volume-nocopy"]
        if os.name == "nt" and multi:
            # Docker Desktop may have no host mount for a removable Windows drive.
            script = INSTALL.replace('for name in', 'tar -xf - -C "$tmp"\nfor name in').replace(
                'cp "/source/$name" "$tmp/$name"', ':')
            with subprocess.Popen(args + ["-i", "--entrypoint", "sh", image, "-c", script, "stage", sums],
                                  stdin=subprocess.PIPE) as process:
                with process.stdin as stream, tarfile.open(fileobj=stream, mode="w|") as archive:
                    for filename in FILES:
                        archive.add(directory / bundle / filename, arcname=filename, recursive=False)
                if process.wait():
                    raise RuntimeError(f"Failed to stage {bundle}")
        else:
            subprocess.run(args + ["--mount", f"type=bind,source={directory / bundle},target=/source,readonly",
                                   "--entrypoint", "sh", image, "-c", INSTALL, "stage", sums], check=True)
        volumes[setting] = name
    return volumes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo_id")
    parser.add_argument("revision")
    parser.add_argument("destination", type=Path)
    parser.add_argument("--helper-image", default="busybox:1.37")
    parser.add_argument("--multi", action="store_true")
    args = parser.parse_args()
    for key, value in stage(args.repo_id, args.revision, args.destination, args.helper_image, args.multi).items():
        print(f"{key}={value}")
