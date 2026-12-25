from collections.abc import Callable, Iterator
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from support import FakeClock, run_server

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
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def make_api(
    settings: Settings, clock: FakeClock
) -> Iterator[Callable[..., TestClient]]:
    """Build the app without a network, with changed settings: make_api(enforce_hours=True)."""
    with ExitStack() as stack:
        yield lambda **changes: stack.enter_context(
            TestClient(create_app(replace(settings, **changes), clock))
        )


@pytest.fixture
def api(make_api: Callable[..., TestClient]) -> TestClient:
    return make_api()


@pytest.fixture(scope="session")
def live_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """The app on a real port, for MCP tests. Shared, so tests must create their own users."""
    path = tmp_path_factory.mktemp("live") / "test.db"
    app = create_app(Settings(database_url=f"sqlite:///{path.as_posix()}"))
    with run_server(app) as url:
        yield url
