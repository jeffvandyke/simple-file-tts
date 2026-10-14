"""`simple-file-tts --rpc`: the protocol editors use. One JSON object per line, commands on stdin
and events on stdout; ARCHITECTURE.md lists them. Positions are [row, col]: 0-based rows, byte
columns, exclusive ends, which is what Neovim's extmarks take.
"""

import bisect
import json
import os
import sys
import threading

from . import __version__, config
from . import engine as engines
from .audio import AudioError, NullAudio
from .player import Player
from .text import segment

PROTOCOL = 1


class CommandError(Exception):
    pass


class Lines:
    """Converts between character offsets into `text` and [row, byte column] positions."""

    def __init__(self, text: str):
        self.text = text
        self.starts = [0, *(i + 1 for i, ch in enumerate(text) if ch == "\n")]

    def position(self, offset: int) -> list[int]:
        row = bisect.bisect_right(self.starts, offset) - 1
        return [row, len(self.text[self.starts[row] : offset].encode())]

    def offset(self, row: int, col: int) -> int:
        row = max(0, min(row, len(self.starts) - 1))
        start = self.starts[row]
        line = self.text[start:].split("\n", 1)[0]
        return start + len(line.encode()[: max(0, col)].decode(errors="ignore"))


def shifted(position: list[int], by: list[int]) -> list[int]:
    """A position in a selection -> the same position in the buffer the selection starts at `by`."""
    row, col = position
    return [row + by[0], col + by[1] if row == 0 else col]


class Server:
    def __init__(self, out, fake_engine=False, null_audio=False):
        self._out, self._write = out, threading.Lock()
        self._fake, self._null_audio = fake_engine, null_audio
        self._engine = self._model = None
        self._player = self._forwarder = None
        self._voice = self._speed = None

    def serve(self, lines) -> int:
        self.send("ready", version=__version__, protocol=PROTOCOL)
        for line in lines:
            if line.strip():
                self.handle(line)
        self._stop()  # stdin closed: the editor is gone
        return 0

    def send(self, event: str, **data):
        line = json.dumps({"event": event, **data}) + "\n"
        with self._write:
            self._out.write(line.encode())
            self._out.flush()

    def handle(self, line):
        try:
            message = json.loads(line)
            command = message.pop("cmd")
            handler = getattr(self, f"_cmd_{command}", None)
            if handler is None:
                raise CommandError(f"unknown command {command!r}")
            handler(**message)
        except (CommandError, config.ConfigError, engines.EngineError, AudioError) as e:
            self.send("error", text=str(e))
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            self.send("error", text=f"bad command {line.strip()[:200]}: {e}")
        except Exception as e:  # noqa: BLE001 -- report it and keep serving; the editor shows it
            self.send("error", text=f"internal error: {type(e).__name__}: {e}")

    # --- commands ---

    def _cmd_load(self, text, cursor=(0, 0), offset=(0, 0), voice=None, speed=None):
        """Read `text` from the segment at `cursor`. `offset` is where `text` starts in the buffer."""
        self._stop()
        settings = config.load(voice=voice, speed=speed)
        segments = segment(text)
        if not segments:
            raise CommandError("nothing to read")
        lines = Lines(text)
        at = lines.offset(*cursor)
        start = next((i for i, s in enumerate(segments) if s.end > at), None)
        if start is None:
            raise CommandError("nothing to read after the cursor")
        engine = self._engine_for(settings.model)
        self._check_voice(settings.voice)
        audio = NullAudio(engine.sample_rate, pace=50) if self._null_audio else None
        player = Player(engine, segments, settings.voice, settings.speed, audio)
        self._player, self._voice, self._speed = player, settings.voice, settings.speed
        ranges = [
            shifted(lines.position(s.start), offset) + shifted(lines.position(s.end), offset)
            for s in segments
        ]
        self.send("loaded", ranges=ranges, start=start)
        self._forwarder = threading.Thread(target=self._forward, args=(player,), daemon=True)
        self._forwarder.start()
        player.play(start)

    def _cmd_pause(self):
        if self._player:
            self._player.toggle_pause()

    def _cmd_skip(self, by):
        if self._player:
            self._player.skip(int(by))

    def _cmd_seek(self, to):
        if self._player:
            self._player.seek(int(to))

    def _cmd_set(self, voice=None, speed=None):
        """Change voice and/or speed. Checked even when nothing is playing, so typos show at once."""
        if speed is not None:
            speed = config.load(speed=speed).speed
        if voice is not None:
            self._check_voice(voice)
        if self._player:
            self._voice, self._speed = voice or self._voice, speed or self._speed
            self._player.configure(voice=voice, speed=speed)

    def _cmd_stop(self):
        self._stop()

    def _cmd_voices(self):
        self.send("voices", voices=self._voices())

    # --- internals ---

    def _stop(self):
        if self._player:
            self._player.close()
            self._forwarder.join()  # its last event is "stopped", which must go out before anything new
            self._player = None

    def _forward(self, player):
        """Sends one player's events until it's closed."""
        while True:
            kind, data = player.events.get()
            if kind == "playing":
                data = {**data, "voice": self._voice, "speed": self._speed}
            self.send(kind, **data)
            if kind == "stopped":
                return

    def _engine_for(self, model):
        if self._engine is None or self._model != model:
            self._engine = (
                engines.FakeEngine() if self._fake else engines.KokoroEngine(model, self._progress())
            )
            self._model = model
        return self._engine

    def _voices(self):
        if self._engine:
            return self._engine.voices()
        return engines.FakeEngine().voices() if self._fake else engines.available_voices(self._progress())

    def _check_voice(self, voice):
        if voice not in self._voices():
            raise config.ConfigError(f"unknown voice {voice!r}")

    def _progress(self):
        shown = {}

        def progress(name, done, total):
            percent = done * 100 // total if total else 0
            if shown.get(name) != percent:
                shown[name] = percent
                self.send("status", text=f"downloading {name} (one time only) {percent}%")

        return progress


def serve(fake_engine=False, null_audio=False) -> int:
    """Serve on stdin/stdout until stdin closes."""
    # Events need stdout to themselves. Anything else that writes there (a library's print, a C
    # library's warning) is sent to stderr instead, by pointing file descriptor 1 at it.
    out = os.fdopen(os.dup(sys.stdout.fileno()), "wb")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    lines = (line.decode("utf-8", errors="replace") for line in sys.stdin.buffer)
    return Server(out, fake_engine, null_audio).serve(lines)
