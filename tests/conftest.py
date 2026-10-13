import pytest

from simple_file_tts import config


@pytest.fixture(autouse=True)
def config_file(tmp_path, monkeypatch):
    """Tests never read the real config. Write to the returned path to give them one."""
    path = tmp_path / "config.toml"
    monkeypatch.setattr(config, "config_path", lambda: path)
    return path
