"""Spike for simple-file-tts: startup latency, real-time factor, sample audio, playback control.

Run from this directory:
  uv run --frozen python bench.py cold-all   # time to first sound, fresh process each run
  uv run --frozen python bench.py rtf        # synthesis speed vs. thread count, stall simulation
  uv run --frozen python bench.py samples    # WAVs for listening / quality scoring (out/)
  uv run --frozen python bench.py audio      # plays ~8 s: pause/resume/seek latency
"""

import time

T0 = time.time()  # taken before heavy imports, for the cold-start breakdown

import argparse
import json
import resource
import statistics
import subprocess
import sys
import threading
import wave
from pathlib import Path

HERE = Path(__file__).parent
CACHE = Path.home() / ".cache" / "simple-file-tts"
MODELS = {"int8": CACHE / "kokoro-v1.0.int8.onnx", "fp32": CACHE / "kokoro-v1.0.onnx"}
VOICES = CACHE / "voices-v1.0.bin"
OUT = HERE / "out"
SR = 24000

# Already-cleaned sentences, as text.py would produce them from a typical README.
SENTENCES = [
    "Simple file TTS reads your notes aloud, starting wherever your cursor is.",
    "When you open a long markdown document in Neovim and run the read command, the plugin sends "
    "the whole buffer to a small background process, which splits it into sentences, renders the "
    "first one immediately, and keeps a few more ready ahead of time.",
    "Installation.",
    "Run uv tool install simple-file-tts, then try it on any file.",
    "On Linux, you also need PortAudio, which most desktop distributions already ship.",
    "The first run downloads the voice model once; after that, everything works offline.",
    "Version 1.2 added speed control, so 1.5x playback no longer sounds like a chipmunk.",
    "Why sentences? Because they're the smallest unit that still sounds natural when you skip around.",
    "You can pause, jump ten percent ahead, or go back a sentence at any time.",
    "Dr. Smith's team measured a real-time factor of 0.2 on a four-year-old laptop, which is plenty.",
    "If something goes wrong, run sftts --check and it'll tell you exactly what to fix.",
    "That's it!",
    "Happy listening.",
]
FIRST = {"short": SENTENCES[0], "long": SENTENCES[1]}
LANG = {"a": "en-us", "b": "en-gb"}


def load(model, threads=0):
    import onnxruntime as rt
    from kokoro_onnx import Kokoro

    opts = rt.SessionOptions()
    if threads:
        opts.intra_op_num_threads = threads
        opts.inter_op_num_threads = 1
    session = rt.InferenceSession(str(MODELS[model]), opts, providers=["CPUExecutionProvider"])
    return Kokoro.from_session(session, str(VOICES))


def synth(kokoro, text, voice="af_heart"):
    audio, _ = kokoro.create(text, voice=voice, speed=1.0, lang=LANG[voice[0]])
    return audio


def cold_child(model, first, threads):
    import kokoro_onnx  # noqa: F401
    import numpy  # noqa: F401
    import miniaudio
    import onnxruntime  # noqa: F401

    t_import = time.time()
    kokoro = load(model, threads)
    t_load = time.time()
    audio = synth(kokoro, FIRST[first])
    t_synth = time.time()
    device = open_device()
    silence = frames_from(lambda n: bytes(4 * n))  # nothing audible
    device.start(silence)
    t_stream = time.time()
    device.close()
    rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    print(json.dumps(dict(t0=T0, t_import=t_import, t_load=t_load, t_synth=t_synth,
                          t_stream=t_stream, rss_mb=rss_mb, audio_s=len(audio) / SR)))


def cold_all(runs):
    steps = ["uv+python", "imports", "load model", "1st sentence", "open audio", "TOTAL"]
    print(f"{'model':5} {'thr':>3} {'first':5} | " + " | ".join(f"{s:>12}" for s in steps) + " | RSS MB")
    for model in MODELS:
        for threads in (0, 2):
            for first in FIRST:
                rows = []
                for _ in range(runs):
                    t_spawn = time.time()
                    out = subprocess.run(
                        ["uv", "run", "--frozen", "--project", str(HERE), "python", __file__,
                         "cold-child", model, first, str(threads)],
                        capture_output=True, text=True, check=True).stdout
                    r = json.loads(out.strip().splitlines()[-1])
                    rows.append([r["t0"] - t_spawn, r["t_import"] - r["t0"], r["t_load"] - r["t_import"],
                                 r["t_synth"] - r["t_load"], r["t_stream"] - r["t_synth"],
                                 r["t_stream"] - t_spawn, r["rss_mb"]])
                med = [statistics.median(col) for col in zip(*rows)]
                print(f"{model:5} {threads or 'all':>3} {first:5} | "
                      + " | ".join(f"{v:>11.2f}s" for v in med[:6]) + f" | {med[6]:6.0f}")


def simulate(synth_s, dur_s, lookahead=3):
    """Total playback stall (s) for a synth thread rendering at most `lookahead` sentences ahead."""
    start, end, stall, t = [0.0] * len(synth_s), [0.0] * len(synth_s), 0.0, 0.0
    for i, (s, d) in enumerate(zip(synth_s, dur_s)):
        gate = start[i - lookahead] if i >= lookahead else 0.0
        t = max(t, gate) + s
        start[i] = t if i == 0 else max(t, end[i - 1])
        if i:
            stall += start[i] - end[i - 1]
        end[i] = start[i] + d
    return stall


def rtf():
    print(f"{'model':5} {'thr':>3} | x real time | worst sentence RTF | stalls | 1st long sentence")
    for model in MODELS:
        for threads in (0, 4, 2, 1):
            kokoro = load(model, threads)
            synth(kokoro, "Warm up.")
            synth_s, dur_s = [], []
            for s in SENTENCES:
                t = time.perf_counter()
                a = synth(kokoro, s)
                synth_s.append(time.perf_counter() - t)
                dur_s.append(len(a) / SR)
            print(f"{model:5} {threads or 'all':>3} | {sum(dur_s) / sum(synth_s):10.1f}x | "
                  f"{max(s / d for s, d in zip(synth_s, dur_s)):18.2f} | {simulate(synth_s, dur_s):5.2f}s | "
                  f"{synth_s[1]:.2f}s for {dur_s[1]:.1f}s of audio")


def write_wav(path, audio):
    import numpy as np

    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def samples():
    import numpy as np

    (OUT / "sentences").mkdir(parents=True, exist_ok=True)
    (OUT / "reference.json").write_text(json.dumps(SENTENCES, indent=1))
    for model in MODELS:
        kokoro = load(model)
        for voice in ("af_heart", "af_bella", "bm_george"):
            parts = []
            for i, s in enumerate(SENTENCES):
                a = synth(kokoro, s, voice)
                write_wav(OUT / "sentences" / f"{voice}-{model}-{i:02}.wav", a)
                parts += [a, np.zeros(int(0.3 * SR), np.float32)]
            write_wav(OUT / f"{voice}-{model}.wav", np.concatenate(parts))
            print("wrote", OUT / f"{voice}-{model}.wav")


def open_device():
    import miniaudio

    return miniaudio.PlaybackDevice(output_format=miniaudio.SampleFormat.FLOAT32, nchannels=1,
                                    sample_rate=SR, buffersize_msec=40)


def frames_from(fill):
    """miniaudio pulls audio from a primed generator: it sends a frame count, we yield bytes."""

    def gen():
        frames = yield b""
        while True:
            frames = yield fill(frames)

    g = gen()
    next(g)
    return g


class MiniPlayer:
    """The planned playback design: miniaudio's audio thread pulls frames; seek just moves the read
    position, pause stops the device. Commands never wait on the audio thread."""

    def __init__(self, clips):
        self.clips = clips
        self.lock = threading.Lock()
        self.index, self.pos, self.pulled = 0, 0, 0
        self.pending = None  # (kind, t_request) until the first frame of the new audio is pulled
        self.timings = []
        self.device = open_device()
        self.stream = frames_from(self._fill)

    def _fill(self, frames):  # runs on miniaudio's audio thread
        import numpy as np

        out = []
        with self.lock:
            while frames:
                clip = self.clips[self.index]
                if self.pos >= len(clip):  # crossing into the next sentence fills the same request
                    self.index, self.pos = (self.index + 1) % len(self.clips), 0
                    continue
                chunk = clip[self.pos:self.pos + frames]
                self.pos += len(chunk)
                frames -= len(chunk)
                out.append(chunk)
            if self.pending:
                kind, t = self.pending
                self.timings.append((kind, time.perf_counter() - t))
                self.pending = None
            data = np.concatenate(out)
            self.pulled += len(data)
        return data.tobytes()

    def request(self, kind, arg=None):
        t = time.perf_counter()
        if kind in ("pause", "stop"):
            self.device.stop()
            self.timings.append((kind, time.perf_counter() - t))
            if kind == "stop":
                self.device.close()
            return
        with self.lock:
            if kind == "seek":
                self.index, self.pos = arg, 0
            self.pending = (kind, t)
        if kind == "resume":
            self.device.start(self.stream)


def audio():
    kokoro = load("int8")
    clips = [synth(kokoro, s) for s in SENTENCES[:5]]
    player = MiniPlayer(clips)
    print("miniaudio backend:", player.device.backend)
    player.device.start(player.stream)
    script = [(1.2, "pause"), (0.5, "resume"), (1.0, "seek", 3), (1.0, "pause"), (0.5, "resume"),
              (1.0, "seek", 0), (1.0, "seek", 4), (1.0, "stop")]
    for wait, *cmd in script:
        time.sleep(wait)
        player.request(*cmd)
    for kind, dt in player.timings:
        print(f"{kind:6} -> {'device stopped' if kind in ('pause', 'stop') else 'new audio pulled'} "
              f"after {dt * 1000:5.1f} ms")
    playing_s = sum(w for w, *_ in script) - 1.0  # minus the two 0.5 s pauses
    print(f"frames pulled: {player.pulled} = {player.pulled / SR:.2f} s of audio "
          f"in {playing_s:.1f} s of playing time (should match, plus ~40 ms of buffer)")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("what", choices=["cold-child", "cold-all", "rtf", "samples", "audio"])
    p.add_argument("args", nargs="*")
    a = p.parse_args()
    if a.what == "cold-child":
        cold_child(a.args[0], a.args[1], int(a.args[2]))
    elif a.what == "cold-all":
        cold_all(runs=3)
    else:
        globals()[a.what]()
    sys.stdout.flush()
