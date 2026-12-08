import io
import json
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(not shutil.which("jq"), reason="bundle loader requires jq")
def test_verifier_archive_manifest_must_match_recorded_image_id(tmp_path):
    expected = "sha256:" + "a" * 64
    (tmp_path / "verifier-image-id.txt").write_text(f"{expected} arm64\n")
    archive = tmp_path / "verifier-aaaaaaaa.tar.gz"
    index = json.dumps({"manifests": [{"digest": "sha256:" + "b" * 64}]}).encode()
    with tarfile.open(archive, "w:gz") as tar:
        entry = tarfile.TarInfo("index.json")
        entry.size = len(index)
        tar.addfile(entry, io.BytesIO(index))
    result = subprocess.run(
        ["bash", str(ROOT / "experiments/ade_suite/gha/load_images.sh"), str(tmp_path)],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "verifier manifest mismatch" in result.stderr
