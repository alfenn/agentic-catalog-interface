from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def episode_cache(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("final_episodes")
