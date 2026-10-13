"""Command line: `sftts FILE`, `sftts -`, or text piped to `sftts`."""

import argparse
import queue
import sys
from pathlib import Path

from . import __version__, config
from . import engine as engines
from .audio import AudioError, NullAudio
from .player import Player
from .text import segment


class InputError(Exception):
    pass


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        return _run(args, parser)
    except (InputError, config.ConfigError, engines.EngineError, AudioError) as e:
        print(f"{parser.prog}: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Read a text or markdown file aloud with a local voice.",
        epilog=f"Defaults can be set in {config.config_path()}",
    )
    p.add_argument("file", nargs="?", help="file to read; '-' or no file reads standard input")
    p.add_argument("--voice", help="voice name, e.g. af_heart (see --list-voices)")
    p.add_argument("--speed", type=float, help="speaking speed from 0.5 to 2.0 (default 1.0)")
    p.add_argument("--model", choices=config.MODELS, help="small (default, 92 MB) or full (326 MB)")
    p.add_argument("-q", "--quiet", action="store_true", help="don't print sentences as they're read")
    p.add_argument("--list-voices", action="store_true", help="list the available voices and exit")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    # For tests and plumbing checks: no model, no sound card.
    p.add_argument("--engine", choices=["kokoro", "fake"], default="kokoro", help=argparse.SUPPRESS)
    p.add_argument("--audio", choices=["device", "null"], default="device", help=argparse.SUPPRESS)
    return p


def _run(args, parser) -> int:
    settings = config.load(voice=args.voice, speed=args.speed, model=args.model)
    fake = args.engine == "fake"
    progress = _download_progress()

    if args.list_voices:
        for voice in engines.FakeEngine().voices() if fake else engines.available_voices(progress):
            print(f"{voice:12} {engines.describe(voice)}")
        return 0

    name, text = _read_input(args.file, parser)
    segments = segment(text)
    if not segments:
        raise InputError(f"{name}: nothing to read")
    voices = engines.FakeEngine().voices() if fake else engines.available_voices(progress)
    if settings.voice not in voices:
        raise config.ConfigError(f"unknown voice {settings.voice!r} (see --list-voices)")

    tts = engines.FakeEngine() if fake else engines.KokoroEngine(settings.model, progress)
    audio = NullAudio(tts.sample_rate, pace=50) if args.audio == "null" else None
    player = Player(tts, segments, settings.voice, settings.speed, audio)
    try:
        player.play()
        _wait_until_finished(player, parser.prog, echo=not args.quiet and sys.stdout.isatty())
    finally:
        player.close()
    return 0


def _read_input(path: str | None, parser) -> tuple[str, str]:
    if path in (None, "-"):
        if path is None and sys.stdin.isatty():
            parser.print_usage(sys.stderr)
            raise SystemExit(2)
        return "standard input", sys.stdin.buffer.read().decode("utf-8-sig", errors="replace")
    try:
        return path, Path(path).read_text(encoding="utf-8-sig", errors="replace")
    except OSError as e:
        raise InputError(f"{path}: {e.strerror or e}") from None


def _wait_until_finished(player: Player, prog: str, echo: bool):
    while True:
        try:  # a timeout keeps Ctrl-C responsive on every platform
            kind, data = player.events.get(timeout=0.25)
        except queue.Empty:
            continue
        if kind == "playing" and echo:
            print(player.segments[data["index"]].speech, flush=True)
        elif kind == "error":
            print(f"{prog}: {data['text']}", file=sys.stderr)
        elif kind == "finished":
            return


def _download_progress():
    started = set()

    def progress(name, done, total):
        if name not in started:
            started.add(name)
            print(f"Downloading {name} (one time only)", file=sys.stderr)
        if total and sys.stderr.isatty():
            end = "\n" if done >= total else ""
            print(
                f"\r  {done * 100 // total:3d}% of {total / 1e6:.0f} MB", end=end, file=sys.stderr, flush=True
            )

    return progress
