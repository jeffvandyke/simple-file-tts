import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SMOKE = Path(__file__).with_name("nvim_smoke.lua")
CORE = [sys.executable, "-m", "simple_file_tts", "--engine", "fake", "--audio", "null"]


@pytest.mark.skipif(not shutil.which("nvim"), reason="needs Neovim")
def test_neovim_plugin():
    """The Lua plugin end to end against the fake core; the details are in nvim_smoke.lua."""
    result = subprocess.run(
        ["nvim", "--headless", "--clean", "-l", str(SMOKE), *CORE],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
