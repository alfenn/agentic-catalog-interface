"""Extract the checksum-verified runner bundle or render its browsable task setup."""

import argparse
from pathlib import Path, PurePosixPath
import re
import tarfile


PACKAGES = {"taskbank-5", "taskbank-5-optional-sql-facts"}
SETUP_FILES = {
    "task.toml",
    "instruction.md",
    "environment/Dockerfile",
    "environment/docker-compose.yaml",
    "environment/public/task.json",
    "environment/public/change.diff",
    "tests/Dockerfile",
    "tests/docker-compose.yaml",
    "tests/test.sh",
}
TASK_ID = re.compile(r"t_[0-9a-f]{12}")


def unpack(archive: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.iterdir()):
        raise ValueError(f"destination must be empty: {destination}")
    with tarfile.open(archive, "r:gz") as bundle:
        members = bundle.getmembers()
        seen = set()
        for member in members:
            path = PurePosixPath(member.name)
            if (not path.parts or path.parts[0] not in PACKAGES or ".." in path.parts
                    or any(part.startswith("._") for part in path.parts)
                    or not (member.isdir() or member.isfile()) or path in seen):
                raise ValueError(f"unsupported task bundle entry: {member.name}")
            seen.add(path)
        bundle.extractall(destination, members=members, filter="data")


def view(bundle: Path, destination: Path, *, check: bool) -> None:
    count = 0
    expected = set()
    for source, label, per_project in (("harbor", "heldout", 52), ("harbor_dev", "dev", 4)):
        for project in ("airbnb", "helixops_saas"):
            tasks = sorted((bundle / source / project).glob("t_*"))
            if len(tasks) != per_project:
                raise ValueError(f"expected {per_project} tasks in {source}/{project}, got {len(tasks)}")
            for task in tasks:
                if not TASK_ID.fullmatch(task.name):
                    raise ValueError(f"invalid task id: {task.name}")
                for name in sorted(SETUP_FILES):
                    original = task / name
                    if name == "environment/public/change.diff" and not original.exists():
                        continue
                    target = destination / label / project / task.name / name
                    expected.add(target)
                    data = original.read_bytes()
                    if check:
                        if not target.is_file() or target.read_bytes() != data:
                            raise ValueError(f"setup differs from the released task: {target}")
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(data)
                count += 1
    if check and {path for path in destination.rglob("*") if path.is_file()} != expected:
        raise ValueError("unexpected files in the browsable task setup")
    print(f"{'Verified' if check else 'Exported'} {count} task setups")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    extract = sub.add_parser("unpack")
    extract.add_argument("archive", type=Path)
    extract.add_argument("destination", type=Path)
    browse = sub.add_parser("view")
    browse.add_argument("package", type=Path)
    browse.add_argument("destination", type=Path)
    browse.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.command == "unpack":
        unpack(args.archive, args.destination)
    else:
        view(args.package, args.destination, check=args.check)


if __name__ == "__main__":
    main()
