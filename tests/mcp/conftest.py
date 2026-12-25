from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from fastapi import FastAPI
from support import ERAS, FakeClock, run_server

from app.main import create_app
from app.settings import Settings


@dataclass
class Server:
    url: str
    app: FastAPI
    clock: FakeClock


@pytest.fixture(scope="session")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Server]:
    """The app on a real port, with a clock that tests move. Shared, so each test creates its own users."""
    path = tmp_path_factory.mktemp("mcp") / "test.db"
    clock = FakeClock()
    app = create_app(Settings(database_url=f"sqlite:///{path.as_posix()}"), clock)
    with run_server(app) as url:
        yield Server(url, app, clock)


@pytest.fixture(params=[mode for mode, _ in ERAS], ids=["handshake", "stateless"])
def mode(request: pytest.FixtureRequest) -> str:
    return request.param
