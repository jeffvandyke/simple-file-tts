import espeakng_loader
import pytest

from simple_file_tts import engine


@pytest.fixture
def installed(tmp_path, monkeypatch):
    """espeak-ng's data, installed at a path of the given length."""

    def at(length):
        base = tmp_path.resolve()  # as espeak-ng sees it (macOS's temp folder is a symlink)
        path = base / ("x" * (length - len(str(base)) - 16)) / "espeak-ng-data"
        assert len(str(path)) == length
        (path / "lang").mkdir(parents=True)
        (path / "phontab").write_text("data")
        monkeypatch.setattr(espeakng_loader, "get_data_path", lambda: str(path))
        return path

    return at


def test_espeak_data_is_used_where_it_is_when_the_path_fits(installed):
    path = installed(engine.ESPEAK_PATH_LIMIT - 1)
    assert engine.espeak_data() == str(path)


def test_a_path_too_long_for_espeak_gets_a_copy_in_the_cache(installed, cache):
    installed(engine.ESPEAK_PATH_LIMIT)
    copy = engine.espeak_data()
    assert copy.startswith(str(cache / "espeak-ng-data-"))
    assert (cache / copy / "phontab").read_text() == "data"
    assert engine.espeak_data() == copy  # made once


def test_a_cache_that_is_too_long_too_is_a_clear_error(installed, tmp_path, monkeypatch):
    installed(engine.ESPEAK_PATH_LIMIT)
    monkeypatch.setattr(engine, "cache_dir", lambda: tmp_path / ("c" * engine.ESPEAK_PATH_LIMIT))
    with pytest.raises(engine.EngineError, match="can't use data at a path this long"):
        engine.espeak_data()
