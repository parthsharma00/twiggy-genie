"""What /healthz says. A keep-awake ping calls it often, so it must stay cheap and private."""

import pytest
from fastapi.testclient import TestClient

from app.genie.llm import Provider
from app.settings import Settings


def test_what_it_shows(make_api) -> None:
    provider = Provider("gemini", "https://a.test", "model-x", api_key="secret-key")
    api = make_api(commit="ef6cfa2b1c", providers=(provider,))
    response = api.get("/healthz")
    assert response.json() == {
        "status": "ok",
        "commit": "ef6cfa2",
        "models": ["gemini"],
    }
    assert "secret-key" not in response.text


def test_without_a_commit_or_a_model(api: TestClient) -> None:
    assert api.get("/healthz").json() == {"status": "ok", "commit": None, "models": []}


def test_it_does_not_use_the_database(api: TestClient, monkeypatch) -> None:
    """Otherwise each ping would wake Neon and use up its free hours."""

    def fail(*_, **__):
        raise AssertionError("the database was used")

    monkeypatch.setattr("sqlalchemy.engine.Engine.connect", fail)
    monkeypatch.setattr("sqlalchemy.pool.Pool.connect", fail)
    assert api.get("/healthz").status_code == 200


@pytest.mark.parametrize(
    ("value", "commit"), [("ef6cfa2b1c", "ef6cfa2b1c"), ("  ", None), (None, None)]
)
def test_the_commit_comes_from_render(monkeypatch, value, commit) -> None:
    monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
    if value is not None:
        monkeypatch.setenv("RENDER_GIT_COMMIT", value)
    assert Settings.from_env().commit == commit
