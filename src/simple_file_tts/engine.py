"""Text to audio: Kokoro-82M through kokoro-onnx, with its model files downloaded on first use."""

import hashlib
import os
import shutil
import ssl
import time
import urllib.request
from pathlib import Path

import numpy as np
import platformdirs

SAMPLE_RATE = 24000
MAX_THREADS = 4  # more add no speed (spike/RESULTS.md) and would crowd out everything else
RELEASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
CHECKSUMS = {  # SHA-256; the release doesn't publish these, so they're pinned here
    "kokoro-v1.0.int8.onnx": "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb",
    "kokoro-v1.0.onnx": "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}
MODEL_FILES = {"small": "kokoro-v1.0.int8.onnx", "full": "kokoro-v1.0.onnx"}
# espeak-ng 1.52, which turns text into phonemes, cuts a longer data path short and then exits.
ESPEAK_PATH_LIMIT = 230 if os.name == "nt" else 160  # bytes, including the terminating zero
VOICES_FILE = "voices-v1.0.bin"
# A voice's first letter is its language. Japanese (j) and Chinese (z) voices need extra packages.
LANGUAGES = {
    "a": ("en-us", "American English"),
    "b": ("en-gb", "British English"),
    "e": ("es", "Spanish"),
    "f": ("fr-fr", "French"),
    "h": ("hi", "Hindi"),
    "i": ("it", "Italian"),
    "p": ("pt-br", "Brazilian Portuguese"),
}


class EngineError(Exception):
    pass


def cache_dir() -> Path:
    return platformdirs.user_cache_path("simple-file-tts", appauthor=False)


def ensure_file(name: str, progress=None) -> Path:
    """Path to a model file, downloaded first if it isn't there yet.

    progress(name, done_bytes, total_bytes) is called while downloading.
    """
    path = cache_dir() / name
    if not path.exists():
        _download(name, path, progress)
    return path


def _download(name, dest, progress):
    import truststore

    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    digest = hashlib.sha256()
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)  # the OS's certificates, like a browser
    try:
        with urllib.request.urlopen(RELEASE + name, context=context, timeout=30) as response:
            total, done = int(response.headers.get("Content-Length") or 0), 0
            with part.open("wb") as f:
                while chunk := response.read(1 << 20):
                    f.write(chunk)
                    digest.update(chunk)
                    done += len(chunk)
                    if progress:
                        progress(name, done, total)
    except OSError as e:
        part.unlink(missing_ok=True)
        raise EngineError(f"couldn't download {name}: {e}") from None
    if digest.hexdigest() != CHECKSUMS[name]:
        part.unlink()
        raise EngineError(f"the download of {name} was damaged (checksum mismatch); please try again")
    part.replace(dest)


def available_voices(progress=None) -> list[str]:
    """Supported voices, read from the voices file alone (no model load)."""
    with np.load(ensure_file(VOICES_FILE, progress)) as voices:
        return sorted(v for v in voices.files if v[:1] in LANGUAGES)


def describe(voice: str) -> str:
    """'af_heart' -> 'American English, female'."""
    gender = {"f": "female", "m": "male"}.get(voice[1:2], "")
    return ", ".join(filter(None, [LANGUAGES[voice[0]][1], gender]))


def espeak_data() -> str:
    """Where espeak-ng's data is: the copy installed with it, or, if that path is too long for
    espeak-ng (a long home folder or a deep plugin folder can do it), a copy in our cache."""
    from importlib.metadata import version

    import espeakng_loader

    def fits(path):  # measured as espeak-ng sees it, with any symlinks resolved
        return len(str(Path(path).resolve()).encode()) < ESPEAK_PATH_LIMIT

    installed = espeakng_loader.get_data_path()
    if fits(installed):
        return installed
    copy = cache_dir() / f"espeak-ng-data-{version('espeakng-loader')}"
    if not copy.exists():  # a 19 MB copy, made once
        part = copy.with_name(copy.name + ".part")
        shutil.rmtree(part, ignore_errors=True)
        shutil.copytree(installed, part)
        part.rename(copy)
    if not fits(copy):
        raise EngineError(f"espeak-ng can't use data at a path this long: {copy}")
    return str(copy)


class KokoroEngine:
    sample_rate = SAMPLE_RATE

    def __init__(self, model: str = "small", progress=None):
        import onnxruntime as rt
        from kokoro_onnx import EspeakConfig, Kokoro

        voices_path = ensure_file(VOICES_FILE, progress)
        model_path = ensure_file(MODEL_FILES[model], progress)
        options = rt.SessionOptions()
        options.intra_op_num_threads = min(MAX_THREADS, os.cpu_count() or 1)
        options.inter_op_num_threads = 1
        session = rt.InferenceSession(str(model_path), options, providers=["CPUExecutionProvider"])
        espeak = EspeakConfig(data_path=espeak_data())
        self._kokoro = Kokoro.from_session(session, str(voices_path), espeak_config=espeak)
        self._voices = sorted(v for v in self._kokoro.get_voices() if v[:1] in LANGUAGES)

    def voices(self) -> list[str]:
        return self._voices

    def synth(self, text: str, voice: str, speed: float) -> np.ndarray:
        audio, _ = self._kokoro.create(text, voice=voice, speed=speed, lang=LANGUAGES[voice[0]][0])
        return np.asarray(audio, dtype=np.float32)


class FakeEngine:
    """Silence as long as the speech would be (~15 characters a second). Needs no model.

    For tests and plumbing checks: `delay` simulates render time, `fail_on` makes any text
    containing it raise.
    """

    sample_rate = SAMPLE_RATE

    def __init__(self, delay: float = 0.0, fail_on: str | None = None):
        self.delay, self.fail_on = delay, fail_on

    def voices(self) -> list[str]:
        return ["af_heart", "bm_george"]

    def synth(self, text: str, voice: str, speed: float) -> np.ndarray:
        if self.fail_on and self.fail_on in text:
            raise RuntimeError(f"can't say {text!r}")
        time.sleep(self.delay)
        return np.zeros(int(len(text) / 15 / speed * SAMPLE_RATE), np.float32)
