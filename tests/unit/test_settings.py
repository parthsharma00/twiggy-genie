import pytest

from app.settings import Settings

NAMES = ("DATABASE_URL", "ALLOWED_HOSTS", "ENFORCE_HOURS", "TIME_SCALE")


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch):
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)


def test_defaults():
    settings = Settings.from_env()
    assert settings == Settings()
    assert settings.enforce_hours is False
    assert settings.allowed_hosts == ("localhost:*", "127.0.0.1:*")


def test_values_come_from_the_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///other.db")
    monkeypatch.setenv("ALLOWED_HOSTS", "genie.example, localhost:*,")
    monkeypatch.setenv("ENFORCE_HOURS", " True ")
    monkeypatch.setenv("TIME_SCALE", "60")
    assert Settings.from_env() == Settings(
        database_url="sqlite:///other.db",
        allowed_hosts=("genie.example", "localhost:*"),
        enforce_hours=True,
        time_scale=60,
    )


def test_enforce_hours_can_be_switched_off(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENFORCE_HOURS", "false")
    assert Settings.from_env().enforce_hours is False


@pytest.mark.parametrize("value", ["yes please", "", "2"])
def test_an_unclear_switch_stops_the_app(monkeypatch: pytest.MonkeyPatch, value: str):
    monkeypatch.setenv("ENFORCE_HOURS", value)
    with pytest.raises(ValueError, match="ENFORCE_HOURS"):
        Settings.from_env()


@pytest.mark.parametrize("value", ["0", "-1", "fast", "", "nan", "inf"])
def test_a_bad_time_scale_stops_the_app(monkeypatch: pytest.MonkeyPatch, value: str):
    monkeypatch.setenv("TIME_SCALE", value)
    with pytest.raises(ValueError, match="TIME_SCALE"):
        Settings.from_env()
