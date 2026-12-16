"""Pytest fixtures for AutoSpydy platform test suite."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Iterator

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from autospydy.app.application import AutoSpydyApplication
from autospydy.tests.fixtures.platform_fixture import PlatformFixtureServer


@pytest.fixture
def fixture_server() -> Iterator[PlatformFixtureServer]:
    srv = PlatformFixtureServer()
    srv.start()
    try:
        yield srv
    finally:
        srv.stop()


@pytest.fixture
def platform_app(tmp_path: Path) -> Iterator[AutoSpydyApplication]:
    app = AutoSpydyApplication(
        root_dir=ROOT, workspace_dir=tmp_path / "workspace", start_runtime=True
    )
    try:
        yield app
    finally:
        app.shutdown()
