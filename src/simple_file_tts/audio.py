"""Where the samples go: the sound card, or nowhere (tests).

An output has start(fill), stop() and close(). Once started, it keeps calling fill(frames) on its
own thread, and fill returns that many float32 mono samples as bytes.
"""

import threading
import time


class AudioError(Exception):
    pass


class MiniaudioOutput:
    """The sound card through miniaudio: PulseAudio/PipeWire or ALSA on Linux, CoreAudio on macOS,
    WASAPI on Windows. No system packages needed."""

    BUFFER_MS = 40  # also the worst-case delay for a seek to be heard

    def __init__(self, sample_rate: int):
        import miniaudio

        try:
            self._device = miniaudio.PlaybackDevice(
                output_format=miniaudio.SampleFormat.FLOAT32,
                nchannels=1,
                sample_rate=sample_rate,
                buffersize_msec=self.BUFFER_MS,
                app_name="simple-file-tts",
            )
        except miniaudio.MiniaudioError as e:
            raise AudioError(f"no audio output available ({e})") from None
        self.backend = self._device.backend
        self._stream = None

    def start(self, fill):
        if self._stream is None:
            self._stream = _pull(fill)
        self._device.start(self._stream)

    def stop(self):
        self._device.stop()

    def close(self):
        self._device.close()


def _pull(fill):
    """The primed generator miniaudio reads from: it sends a frame count, we yield that much audio."""

    def frames():
        wanted = yield b""
        while True:
            wanted = yield fill(wanted)

    stream = frames()
    next(stream)
    return stream


class NullAudio:
    """Pulls frames like a sound card, silently. `pace` > 1 runs faster than real time (tests)."""

    backend = "null"

    def __init__(self, sample_rate: int, pace: float = 1.0, block_ms: int = 40):
        self._block = sample_rate * block_ms // 1000
        self._interval = block_ms / 1000 / pace
        self._running = threading.Event()
        self._thread = None

    def start(self, fill):
        self._running.set()
        self._thread = threading.Thread(target=self._run, args=(fill,), daemon=True)
        self._thread.start()

    def _run(self, fill):
        while self._running.is_set():
            fill(self._block)
            time.sleep(self._interval)

    def stop(self):
        self._running.clear()
        if self._thread:
            self._thread.join()

    close = stop
