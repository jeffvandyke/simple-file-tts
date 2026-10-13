import io
import sys

import pytest

from simple_file_tts.cli import main

FAKE = ["--engine", "fake", "--audio", "null"]


@pytest.fixture
def stdin(monkeypatch):
    def feed(text):
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(text.encode())))

    return feed


def test_reads_a_file(tmp_path):
    path = tmp_path / "notes.md"
    path.write_text("# Notes\n\nHello there. Goodbye.\n")
    assert main([str(path), *FAKE]) == 0


def test_reads_stdin_when_piped(stdin):
    stdin("Hello from a pipe.")
    assert main(FAKE) == 0


def test_dash_means_stdin(stdin):
    stdin("Hello from a dash.")
    assert main(["-", *FAKE]) == 0


def test_missing_file(tmp_path, capsys):
    assert main([str(tmp_path / "nope.md"), *FAKE]) == 1
    assert "nope.md: No such file or directory" in capsys.readouterr().err


def test_nothing_to_read(stdin, capsys):
    stdin("```\nonly code\n```\n")
    assert main(FAKE) == 1
    assert "nothing to read" in capsys.readouterr().err


def test_unknown_voice(stdin, capsys):
    stdin("Hello.")
    assert main(["--voice", "xx_nobody", *FAKE]) == 1
    assert "unknown voice 'xx_nobody'" in capsys.readouterr().err


def test_bad_speed(stdin, capsys):
    stdin("Hello.")
    assert main(["--speed", "9", *FAKE]) == 1
    assert "speed must be" in capsys.readouterr().err


def test_list_voices(capsys):
    assert main(["--list-voices", *FAKE]) == 0
    assert "af_heart     American English, female" in capsys.readouterr().out


def test_config_file_is_used(config_file, stdin, capsys):
    config_file.write_text('voice = "nobody"\n')
    stdin("Hello.")
    assert main(FAKE) == 1
    assert "unknown voice 'nobody'" in capsys.readouterr().err


def test_flags_override_the_config_file(config_file, stdin):
    config_file.write_text('voice = "nobody"\n')
    stdin("Hello.")
    assert main(["--voice", "bm_george", *FAKE]) == 0


def test_config_file_errors_name_the_file(config_file, stdin, capsys):
    config_file.write_text("colour = 'blue'\n")
    stdin("Hello.")
    assert main(FAKE) == 1
    err = capsys.readouterr().err
    assert str(config_file) in err and "unknown setting 'colour'" in err
