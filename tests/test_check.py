import pytest

from simple_file_tts import check
from simple_file_tts import engine as engines


class FakeOutput:
    backend = "FakeBackend"

    def __init__(self, sample_rate):
        pass

    def close(self):
        pass


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """No sound card and an empty model cache, so the check is quick and independent of this machine."""
    monkeypatch.setattr(check, "MiniaudioOutput", FakeOutput)
    monkeypatch.setattr(engines, "cache_dir", lambda: tmp_path / "cache")


def test_fresh_install_is_fine(capsys):
    assert check.run() == 0
    out = capsys.readouterr().out
    assert "audio     ok       FakeBackend" in out
    assert out.count("not downloaded yet (downloads on first use)") == 2
    assert "PROBLEM" not in out


def test_config_problems_are_reported_with_a_fix(config_file, capsys):
    config_file.write_text("speed = 9\n")
    assert check.run() == 1
    out = capsys.readouterr().out
    assert "config    PROBLEM  " in out and "speed must be" in out
    assert f"fix: edit or delete {config_file}" in out
