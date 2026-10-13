"""Playback: renders a few sentences ahead and plays them, with pause, seek and voice/speed changes.

Two threads share the state below under one lock: ours renders audio (`_render_loop`), and the
audio device's thread pulls frames (`_fill`). Controls only change that state, or stop/start the
device, so they never wait for audio. Front-ends learn what happened by reading `events`.
"""

import itertools
import queue
import threading

import numpy as np

from .audio import MiniaudioOutput

LOOKAHEAD = 3  # sentences rendered ahead of the one playing
BLOCK_PAUSE = 0.3  # seconds of silence after a paragraph, heading, list item or table row
CHARS_PER_SECOND = 15  # first guess for "time left", until real audio has been measured


class Player:
    """Plays `segments` once `play()` is called.

    `events` receives (kind, data) tuples:
      ("playing", {"index", "total", "left"})  a segment started; left = estimated seconds to go
      ("buffering", {})  the next segment isn't rendered yet (silence until it is)
      ("paused", {}) / ("resumed", {}) / ("finished", {}) / ("stopped", {})
      ("error", {"text"})  a segment couldn't be rendered and is skipped
    """

    def __init__(self, engine, segments, voice, speed, audio=None):
        if not segments:
            raise ValueError("nothing to play")
        self.engine, self.segments = engine, segments
        self.events = queue.SimpleQueue()
        self._audio = audio or MiniaudioOutput(engine.sample_rate)
        self._lock = threading.Lock()
        self._changed = threading.Condition(self._lock)  # wakes the renderer
        self._voice, self._speed = voice, speed
        self._cache = {}  # segment index -> rendered audio
        self._generation = 0  # bumped by configure() so renders in flight are discarded
        self._index = 0  # the segment playing, or about to
        self._pos = 0  # frames of it already played
        self._state = "idle"  # idle -> playing <-> paused -> finished | closed
        self._announced = None  # index of the last "playing" event
        self._buffering = False
        self._rendered_chars, self._rendered_seconds = 0, 0.0
        n = len(segments)
        self._ends_block = [i == n - 1 or segments[i + 1].block != segments[i].block for i in range(n)]
        chars = itertools.accumulate((len(s.speech) for s in reversed(segments)), initial=0)
        self._chars_from = list(chars)[::-1]  # characters from segment i to the end
        self._renderer = threading.Thread(target=self._render_loop, daemon=True)

    # --- controls (any thread) ---

    @property
    def index(self) -> int:
        return min(self._index, len(self.segments) - 1)

    @property
    def state(self) -> str:
        return self._state

    def play(self, index: int = 0):
        """Start playing from segment `index`. Call once."""
        with self._lock:
            self._seek(index)
            self._state = "playing"
        self._renderer.start()
        self._audio.start(self._fill)

    def toggle_pause(self):
        with self._lock:
            if self._state not in ("playing", "paused"):
                return
            self._state = "paused" if self._state == "playing" else "playing"
            resumed = self._state == "playing"
        if resumed:
            self._audio.start(self._fill)
        else:
            self._audio.stop()
        self.events.put(("resumed" if resumed else "paused", {}))

    def seek(self, index: int):
        """Jump to segment `index` (clamped to the text). Also works when paused or finished."""
        with self._lock:
            self._seek(index)
            if self._state == "finished":
                self._state = "playing"

    def skip(self, by: int):
        with self._lock:
            index = self._index
        self.seek(index + by)

    def configure(self, voice: str | None = None, speed: float | None = None):
        """Change voice and/or speed. The current sentence restarts with the new settings."""
        with self._lock:
            self._voice, self._speed = voice or self._voice, speed or self._speed
            self._generation += 1
            self._cache.clear()
            self._rendered_chars, self._rendered_seconds = 0, 0.0
            self._seek(self._index)

    def close(self):
        with self._lock:
            if self._state == "closed":
                return
            self._state = "closed"
            self._changed.notify_all()
        self._audio.close()
        if self._renderer.is_alive():
            self._renderer.join()  # let a render finish: exiting mid-render aborts onnxruntime
        self.events.put(("stopped", {}))

    # --- internals (lock held unless noted) ---

    def _seek(self, index):
        self._index = max(0, min(index, len(self.segments) - 1))
        self._pos = 0
        self._announced = None  # announce it again, even if it's the same segment
        self._changed.notify_all()

    def _time_left(self):
        if self._rendered_chars:
            per_char = self._rendered_seconds / self._rendered_chars
        else:
            per_char = 1 / CHARS_PER_SECOND / self._speed
        return round(self._chars_from[self._index] * per_char)

    def _fill(self, frames: int) -> bytes:
        """Called on the audio device's thread: the next `frames` samples. Never blocks for long."""
        out = np.zeros(frames, np.float32)
        try:
            with self._lock:
                filled = 0
                while filled < frames and self._state == "playing":
                    if self._index >= len(self.segments):
                        self._state = "finished"
                        self.events.put(("finished", {}))
                        break
                    audio = self._cache.get(self._index)
                    if audio is None:
                        if not self._buffering:
                            self._buffering = True
                            self.events.put(("buffering", {}))
                        break
                    if self._announced != self._index:
                        self._announced, self._buffering = self._index, False
                        data = {"index": self._index, "total": len(self.segments), "left": self._time_left()}
                        self.events.put(("playing", data))
                    chunk = audio[self._pos : self._pos + frames - filled]
                    out[filled : filled + len(chunk)] = chunk
                    filled += len(chunk)
                    self._pos += len(chunk)
                    if self._pos >= len(audio):
                        self._index, self._pos = self._index + 1, 0
                        self._changed.notify_all()
        except Exception as e:  # noqa: BLE001 -- nothing may escape onto the audio thread
            self.events.put(("error", {"text": f"playback failed: {e}"}))
        return out.tobytes()

    def _next_job(self):
        last = min(self._index + LOOKAHEAD, len(self.segments) - 1)
        for i in range(self._index, last + 1):
            if i not in self._cache:
                return i, self._voice, self._speed, self._generation
        return None

    def _render_loop(self):  # our thread; renders without holding the lock
        rate = self.engine.sample_rate
        while True:
            with self._lock:
                while self._state != "closed" and (job := self._next_job()) is None:
                    self._changed.wait()
                if self._state == "closed":
                    return
            index, voice, speed, generation = job
            text = self.segments[index].speech
            try:
                audio = self.engine.synth(text, voice, speed)
            except Exception as e:  # noqa: BLE001 -- a sentence that fails is skipped, not fatal
                self.events.put(("error", {"text": f"couldn't say {text!r}: {e}"}))
                audio = np.zeros(0, np.float32)
            if self._ends_block[index]:
                audio = np.concatenate([audio, np.zeros(int(BLOCK_PAUSE * rate), np.float32)])
            with self._lock:
                if generation != self._generation:
                    continue
                self._cache[index] = audio
                self._rendered_chars += len(text)
                self._rendered_seconds += len(audio) / rate
                for stale in [i for i in self._cache if not self._index - 1 <= i <= self._index + LOOKAHEAD]:
                    del self._cache[stale]
