import os

import numpy as np
import pytest

from simple_file_tts import engine

REAL_CACHE = engine.cache_dir()  # read before conftest points tests at an empty cache
CACHED = all((REAL_CACHE / name).exists() for name in (engine.VOICES_FILE, engine.MODEL_FILES["small"]))


@pytest.mark.skipif(
    not CACHED and not os.environ.get("SFTTS_REAL_VOICE"),
    reason="the model isn't downloaded; set SFTTS_REAL_VOICE=1 to download it",
)
def test_the_real_voice_sounds_like_speech(monkeypatch):
    """Kokoro through espeak-ng and onnxruntime, checked loosely: audible, sane, and in proportion."""
    monkeypatch.setattr(engine, "cache_dir", lambda: REAL_CACHE)
    tts = engine.KokoroEngine()

    def seconds(audio):
        return len(audio) / tts.sample_rate

    short = tts.synth("Hello there.", "af_heart", 1.0)
    long = tts.synth("Hello there. This sentence is quite a bit longer than the first one.", "af_heart", 1.0)
    fast = tts.synth("Hello there. This sentence is quite a bit longer than the first one.", "af_heart", 2.0)

    assert np.isfinite(long).all() and np.abs(long).max() <= 1.0
    assert 0.5 < seconds(short) < 3, seconds(short)
    assert np.sqrt(np.mean(long**2)) > 0.02, "too quiet to be speech"
    assert seconds(long) > 2 * seconds(short)
    assert seconds(fast) < 0.7 * seconds(long)
