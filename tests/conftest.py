from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from support import run_server

from app.main import create_app
from app.settings import Settings


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings with an empty database of its own."""
    return Settings(database_url=f"sqlite:///{(tmp_path / 'test.db').as_posix()}")


@pytest.fixture
def api(settings: Settings) -> Iterator[TestClient]:
    """The app without a network, for REST tests."""
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture(scope="session")
def live_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """The app on a real port, for MCP tests. Shared, so tests must create their own users."""
    path = tmp_path_factory.mktemp("live") / "test.db"
    app = create_app(Settings(database_url=f"sqlite:///{path.as_posix()}"))
    with run_server(app) as url:
        yield url
