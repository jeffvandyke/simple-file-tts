"""`sftts --check`: what's installed, what works, and the fix for anything that doesn't."""

import platform
import time

from . import __version__, config
from . import engine as engines
from .audio import AudioError, MiniaudioOutput
from .keys import KeyReader


def run(voice=None, speed=None, model=None) -> int:
    """Print one line per check. Returns 1 if anything needs fixing, else 0."""
    problems = 0

    def report(name, ok, detail, fix=None):
        nonlocal problems
        problems += not ok
        print(f"{name:9} {'ok' if ok else 'PROBLEM':8} {detail}")
        if fix:
            print(f"{'':18} fix: {fix}")

    print(f"simple-file-tts {__version__} · Python {platform.python_version()} · {platform.platform()}")

    path = config.config_path()
    try:
        settings = config.load(voice=voice, speed=speed, model=model)
        report("config", True, str(path) if path.exists() else f"{path} (not created; using defaults)")
    except config.ConfigError as e:
        report("config", False, str(e), f"edit or delete {path}")
        settings = config.Config()

    try:
        output = MiniaudioOutput(engines.SAMPLE_RATE)
        report("audio", True, output.backend)
        output.close()
    except AudioError as e:
        report("audio", False, str(e), "check that a sound output is connected and enabled")

    files = {"voices": engines.VOICES_FILE, "model": engines.MODEL_FILES[settings.model]}
    present = {}
    for name, filename in files.items():
        path = engines.cache_dir() / filename
        present[name] = path.exists()
        size = f"{path.stat().st_size / 1e6:.0f} MB at {path}" if present[name] else "not downloaded yet"
        report(name, True, size + ("" if present[name] else " (downloads on first use)"))

    if present["voices"]:
        if settings.voice in engines.available_voices():
            report("voice", True, f"{settings.voice} ({engines.describe(settings.voice)})")
        else:
            report("voice", False, f"unknown voice {settings.voice!r}", "pick one from `sftts --list-voices`")
            present["voices"] = False  # no point trying to speak with it

    if present["voices"] and present["model"]:
        try:
            tts = engines.KokoroEngine(settings.model)
            tts.synth("Warming up.", settings.voice, settings.speed)
            start = time.perf_counter()
            audio_s = (
                len(tts.synth("This is a short test.", settings.voice, settings.speed)) / tts.sample_rate
            )
            render_s = time.perf_counter() - start
            pace = audio_s / render_s
            detail = f"{pace:.1f}x real time ({render_s:.2f} s for {audio_s:.1f} s of audio)"
            report("speech", pace > 1.2, detail, None if pace > 1.2 else "this computer may be too slow")
        except Exception as e:  # noqa: BLE001 -- any failure here is worth showing as-is
            report("speech", False, f"{type(e).__name__}: {e}", "please report this, with the output above")

    try:
        KeyReader().close()
        report("keyboard", True, "controls available")
    except OSError:
        report("keyboard", True, "no terminal here; playback runs without controls")

    return 1 if problems else 0
