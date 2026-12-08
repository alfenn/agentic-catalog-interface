import io
import tarfile

import pytest

from experiments.final_harbor_eval import tasks


def test_unpacks_only_task_bundle_members(tmp_path):
    archive = tmp_path / "tasks.tar.gz"
    data = b"test"
    member = tarfile.TarInfo("taskbank-5/harbor/airbnb/task.toml")
    member.size = len(data)
    with tarfile.open(archive, "w:gz") as bundle:
        bundle.addfile(member, io.BytesIO(data))
    out = tmp_path / "out"
    tasks.unpack(archive, out)
    assert (out / member.name).read_bytes() == data
    with pytest.raises(ValueError, match="destination must be empty"):
        tasks.unpack(archive, out)


@pytest.mark.parametrize("name", ["taskbank-5/../bad", "/taskbank-5/bad", "taskbank-5/._task.toml", "other/bad"])
def test_rejects_unexpected_paths(tmp_path, name):
    archive = tmp_path / "tasks.tar.gz"
    with tarfile.open(archive, "w:gz") as bundle:
        bundle.addfile(tarfile.TarInfo(name))
    with pytest.raises(ValueError, match="unsupported task bundle entry"):
        tasks.unpack(archive, tmp_path / "out")
