import hashlib
from unittest.mock import Mock

import pytest

from scripts import stage_feedback_models as stage


def test_revision_is_pinned_before_download(tmp_path, monkeypatch):
    run = Mock()
    monkeypatch.setattr(stage.subprocess, "run", run)
    with pytest.raises(ValueError, match="revision"):
        stage.stage("org/model", "main", tmp_path, "busybox:1.37")
    run.assert_not_called()


def test_all_six_files_checked_before_docker(tmp_path, monkeypatch):
    run = Mock()
    monkeypatch.setattr(stage.subprocess, "run", run)
    with pytest.raises((FileNotFoundError, ValueError)):
        stage.stage("org/model", "a" * 40, tmp_path, "busybox:1.37")
    assert all(call.args[0][0] != "docker" for call in run.call_args_list)
    cmd = run.call_args_list[0].args[0]
    assert cmd[0:3] == ["hf", "download", "org/model"]
    assert cmd[cmd.index("--revision") + 1] == "a" * 40


def test_hash_check_rejects_same_size_corruption(tmp_path):
    p = tmp_path / "model.onnx"
    p.write_bytes(b"bad")
    with pytest.raises(ValueError, match="model.onnx"):
        stage.verify(p, 3, hashlib.sha256(b"yes").hexdigest())



@pytest.mark.integration
def test_volume_load_retry_and_corruption(tmp_path, monkeypatch):
    """Exercise real volumes on the Linux CI runner with six tiny stand-ins."""
    import csv
    import os
    import subprocess
    import uuid

    if os.environ.get("GITHUB_ACTIONS") != "true":
        pytest.skip("isolated GitHub runner Docker test")
    revision = uuid.uuid4().hex + "00000000"
    volumes = [f"storyfork-{bundle}-{revision}" for bundle in stage.BUNDLES]
    image = "busybox:1.37"
    sums = tmp_path / "sums.csv"
    with sums.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["path", "bytes", "sha256"])
        for bundle in stage.BUNDLES:
            directory = tmp_path / revision / bundle
            directory.mkdir(parents=True)
            for name in stage.FILES:
                content = (bundle + "/" + name).encode()
                (directory / name).write_bytes(content)
                writer.writerow([bundle + "/" + name, len(content), hashlib.sha256(content).hexdigest()])
    monkeypatch.setattr(stage, "MANIFEST", sums)
    # The installer must work on filesystems without hard links (e.g. exFAT).
    monkeypatch.setattr(stage, "INSTALL", "ln() { return 1; }\n" + stage.INSTALL)
    # Only the Hub transfer is simulated; source files above represent its completed snapshot.
    hf = tmp_path / "hf"
    hf.write_text("#!/bin/sh\nexit 0\n")
    hf.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    subprocess.run(["docker", "pull", image], check=True)
    try:
        expected = dict(zip(stage.BUNDLES.values(), volumes, strict=True))
        for _ in range(2):
            assert stage.stage("fixture/models", revision, tmp_path, image) == expected
        subprocess.run(["docker", "run", "--rm", "-v", volumes[0] + ":/v", image, "sh", "-c",
                        "echo damaged > /v/model.onnx"], check=True)
        with pytest.raises(subprocess.CalledProcessError):
            stage.stage("fixture/models", revision, tmp_path, image)
    finally:
        for volume in volumes:
            subprocess.run(["docker", "volume", "rm", volume], check=False)

def test_cached_multi_release_rejects_corruption_without_network(tmp_path, monkeypatch):
    import csv

    revision = "a" * 40
    manifest = tmp_path / "three_stage_sha256.csv"
    with manifest.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["path", "bytes", "sha256"])
        for aspect in ("v13", "A", "58B"):
            for name in stage.FILES:
                path = f"three-stage/{aspect}/{name}"
                file = tmp_path / revision / path
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(b"bad")
                writer.writerow([path, 3, hashlib.sha256(b"yes").hexdigest()])
    monkeypatch.setattr(stage, "MANIFEST", manifest)
    run = Mock()
    monkeypatch.setattr(stage.subprocess, "run", run)
    with pytest.raises(ValueError, match="SHA256"):
        stage.stage("org/model", revision, tmp_path, "helper", multi=True)
    run.assert_not_called()
