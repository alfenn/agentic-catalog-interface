"""The Harbor task wiring the B5 agents and separate verifier expect (for B4's packer and B5's dev tasks).

A task directory built with these helpers has:

- ``task.toml`` with the separate verifier, the root collect hook and the artifacts below;
- ``environment/Dockerfile`` ending with ``seal_start_run()``, which records the candidate-at-start
  state (hash of every workspace file, warehouse included, plus the text tree) under a root-only
  directory at image build time, and sets the workspace permissions the policy relies on;
- ``environment/docker-compose.yaml`` and ``tests/docker-compose.yaml`` isolating the network;
- ``tests/`` building the verifier image (grader + private key) and running
  ``python -m catalog_steward.harbor.verify``.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

from catalog_steward.harbor import paths

NO_NETWORK_COMPOSE = """\
# Docker Desktop's kernel lacks CONFIG_NFT_FIB_INET, so Harbor's egress control (no-network/allowlist)
# is unavailable; the container is isolated directly. Codex arms replace this with the egress-proxy overlay.
services:
  main:
    network_mode: none
"""

TEST_SH = """\
#!/bin/sh
mkdir -p /logs/verifier
exec python -m catalog_steward.harbor.verify
"""

TESTS_DOCKERFILE = """\
FROM {verifier_image}
COPY key.json /private/key.json
COPY test.sh /tests/test.sh
RUN chmod 0700 /private && chmod 0755 /tests/test.sh
"""


SNAPSHOT_SCRIPT = """\
import hashlib, os
from pathlib import Path
for path in sorted(Path('.').rglob('*')):
    name = path.as_posix()
    if any(c in name for c in '\\r\\n'):
        raise ValueError('unsupported newline in workspace path')
    if path.is_symlink():
        digest = hashlib.sha256(b'symlink\\0' + os.fsencode(os.readlink(path))).hexdigest()
    elif path.is_file():
        with path.open('rb') as handle:
            digest = hashlib.file_digest(handle, 'sha256').hexdigest()
    else:
        continue
    print(f'{digest}  ./{name}')
"""


def _snapshot_commands(root: str) -> str:
    snapshot = base64.b64encode(SNAPSHOT_SCRIPT.encode()).decode()
    return (
        f"rm -rf {root} && mkdir -p {root}/{paths.POST_FILES} && cd {paths.WORKSPACE} && "
        f"echo {snapshot} | base64 -d | python -I - > {root}/{paths.POST_MANIFEST_NAME} && "
        f"find . -printf '%y %m %U %s %p\\n' | LC_ALL=C sort -k5 > {root}/{paths.POST_STAT_NAME} && "
        f"tar -C {paths.WORKSPACE} --exclude=./{paths.WAREHOUSE_REL} --exclude=./project/target --exclude=./project/logs -cf - . "
        f"| tar -C {root}/{paths.POST_FILES} --no-same-owner --no-same-permissions -xf - && "
        f"if [ -f project/target/manifest.json ] && [ ! -L project/target/manifest.json ]; then "
        f"install -D -m 0600 project/target/manifest.json {root}/{paths.POST_FILES}/project/target/manifest.json; fi && "
        f"chmod -R u+rwX,go-rwx {root}"
    )


def _replay_commands(root: str) -> str:
    source = base64.b64encode((Path(__file__).with_name("probe_replay.py")).read_bytes()).decode()
    script = f"{root}/.probe_replay.py"
    return (
        f"echo {source} | base64 -d > {script} && "
        f"(python -I {script} {paths.PLAN} {paths.START}/{paths.POST_MANIFEST_NAME} "
        f"{root}/{paths.POST_MANIFEST_NAME} > {root}/command_replay.json || rm -f {root}/command_replay.json); "
        f"rm -f {script}"
    )


def collect_command() -> str:
    """Collect hook (root, agent container, after the agent phase): the after-run state, then the
    trusted replay of the plan's cited read-only probes (``probe_replay``)."""

    return f"set -eu; umask 077; {_snapshot_commands(str(paths.POST))} && {_replay_commands(str(paths.POST))}"


def seal_start_run(mode: str) -> str:
    """Final Dockerfile instruction (as root): workspace permissions, then the candidate-at-start seal.

    Every workspace file is root-owned and read-only. ``/workspace`` itself is sticky and
    group-writable for ``agent`` so Codex's bubblewrap sandbox can create its protective mount
    points; the agent can neither delete nor replace root's files, and any new file appears in the
    after-run snapshot. In remediation only the existing ``overrides.json`` belongs to the
    agent; the root-owned catalog directory does not permit replacing other files or creating siblings.
    """

    steps = [
        "set -eu",
        f"chown -R root:root {paths.WORKSPACE}",
        f"find {paths.WORKSPACE} -type d -exec chmod 0555 {{}} +",
        f"find {paths.WORKSPACE} -type f -exec chmod 0444 {{}} +",
        f"chown root:agent {paths.WORKSPACE}",
        f"chmod 1775 {paths.WORKSPACE}",
    ]
    if mode == "remediation":
        steps += [
            f"test -f {paths.OVERRIDES}",
            f"chown agent:agent {paths.OVERRIDES}",
            f"chmod 0644 {paths.OVERRIDES}",
        ]
    steps += ["umask 077", _snapshot_commands(str(paths.START))]
    steps.append(
        "if [ -f /opt/ade/project.py ]; then "
        "python -c 'import sys; sys.path.insert(0, \"/opt/ade\"); "
        "from project import warehouse_content_digest; from pathlib import Path; "
        "print(warehouse_content_digest(Path(\"/workspace/warehouse.duckdb\")))' "
        f"> {paths.START}/warehouse.content.sha256; fi"
    )
    return "USER root\nRUN " + " \\\n && ".join(steps) + "\n"


def task_toml(*, name: str, metadata: dict[str, Any], agent_timeout_sec: float = 1800, verifier_timeout_sec: float = 600,
              build_timeout_sec: float = 1800, cpus: int = 1, memory_mb: int = 2048) -> str:
    artifacts = ", ".join(json.dumps(item) for item in paths.ARTIFACTS)
    meta = "\n".join(f"{key} = {json.dumps(value)}" for key, value in metadata.items())
    return f"""schema_version = "1.4"
artifacts = [{artifacts}]

[task]
name = {json.dumps(name)}

[metadata]
{meta}

[agent]
timeout_sec = {agent_timeout_sec}
user = "agent"

[verifier]
timeout_sec = {verifier_timeout_sec}
environment_mode = "separate"
user = "root"

[[verifier.collect]]
command = {json.dumps(collect_command())}
user = "root"
timeout_sec = 300

[environment]
build_timeout_sec = {build_timeout_sec}
cpus = {cpus}
memory_mb = {memory_mb}
"""


def write_tests(task_dir: Path, *, key: dict[str, Any], verifier_image: str) -> Path:
    tests = task_dir / "tests"
    tests.mkdir(parents=True, exist_ok=True)
    (tests / "key.json").write_text(json.dumps(key, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (tests / "Dockerfile").write_text(TESTS_DOCKERFILE.format(verifier_image=verifier_image), encoding="utf-8")
    (tests / "docker-compose.yaml").write_text(NO_NETWORK_COMPOSE, encoding="utf-8")
    (tests / "test.sh").write_text(TEST_SH, encoding="utf-8")
    (tests / "test.sh").chmod(0o755)
    return tests


def write_environment_compose(task_dir: Path) -> Path:
    path = task_dir / "environment/docker-compose.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(NO_NETWORK_COMPOSE, encoding="utf-8")
    return path
