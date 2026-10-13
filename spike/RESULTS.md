# Spike results (2026-10-10)

Machine: AMD Ryzen 9 9950X3D (16 cores / 32 threads), Manjaro, PipeWire 1.6.8.
Stack: kokoro-onnx 0.6.1, onnxruntime 1.31.0 (CPU), Python 3.12 (picked by uv), voice `af_heart`.
"2 threads" (onnxruntime capped at 2) stands in for a weak laptop. These cores are fast, so expect
an older laptop to take roughly 2x longer per thread.

Reproduce: `uv run --frozen python bench.py {cold-all|rtf|samples|audio}` and `uv run quality.py`.

## Time to first sound (fresh process each run, median of 3)

| model | threads | first sentence | uv+python | imports | load model | render 1st sentence | open audio | **total** | RSS |
|---|---|---|---|---|---|---|---|---|---|
| int8 | all | short (73 chars) | 0.01 s | 0.12 s | 0.32 s | 0.65 s | 0.02 s | **1.1 s** | 313 MB |
| int8 | all | long (250 chars) | 0.01 s | 0.12 s | 0.31 s | 1.63 s | 0.01 s | **2.1 s** | 580 MB |
| int8 | 2 | short | 0.01 s | 0.11 s | 0.30 s | 0.67 s | 0.01 s | **1.1 s** | 310 MB |
| int8 | 2 | long | 0.01 s | 0.11 s | 0.29 s | 2.44 s | 0.01 s | **2.9 s** | 574 MB |
| fp32 | all | short | 0.01 s | 0.11 s | 0.35 s | 0.55 s | 0.02 s | **1.1 s** | 566 MB |
| fp32 | all | long | 0.01 s | 0.09 s | 0.35 s | 1.44 s | 0.02 s | **1.9 s** | 787 MB |
| fp32 | 2 | short | 0.01 s | 0.09 s | 0.34 s | 0.83 s | 0.01 s | **1.3 s** | 566 MB |
| fp32 | 2 | long | 0.01 s | 0.09 s | 0.34 s | 2.57 s | 0.01 s | **3.0 s** | 795 MB |

The OS file cache was warm. A first run after boot also reads 92/326 MB from disk, which is well
under a second on an SSD. The cost is dominated by **the length of the first sentence**, because
render time scales with text length.

## Sustained speed (13 README-style sentences, ~60 s of audio)

| model | threads | × real time | worst sentence (render/audio) | playback stalls (3-sentence look-ahead) |
|---|---|---|---|---|
| int8 | all | 8.2× | 0.24 | none |
| int8 | 4 | 9.5× | 0.13 | none |
| int8 | 2 | 6.8× | 0.18 | none |
| int8 | 1 | 4.3× | 0.29 | none |
| fp32 | all | 9.3× | 0.18 | none |
| fp32 | 4 | 8.9× | 0.15 | none |
| fp32 | 2 | 5.8× | 0.24 | none |
| fp32 | 1 | 3.5× | 0.40 | none |

More than 4 threads buys nothing. int8 is faster than fp32 only at 1–2 threads.

## Quality, int8 vs fp32 (scored, not listened to)

UTMOS22 predicts a 1–5 naturalness score; real recorded speech typically scores around 4.0–4.5.
WER is the word error rate when Whisper base.en transcribes the audio back. These scores replace
listening, which I couldn't do. The WAVs are in `out/` for A/B listening.

| voice | int8 UTMOS mean (min) | fp32 UTMOS mean (min) | int8 WER | fp32 WER |
|---|---|---|---|---|
| af_heart (default) | **4.47** (4.30) | **4.49** (4.33) | 4.4% | 4.4% |
| af_bella | 4.07 (3.07) | 4.19 (3.08) | 5.0% | 5.0% |
| bm_george | 4.05 (3.43) | 4.19 (3.60) | 5.0% | 4.4% |

The default voice is effectively identical in both. Other voices lose about 0.1–0.15 MOS with
int8, which is measurable but small. The WER here is mostly Whisper and text normalization noise:
it's the same across models.

## Audio output

- **sounddevice/PortAudio failed on this machine.** With the ALSA `default` device, which
  `~/.asoundrc` routes through PulseAudio, blocking writes hang forever and callbacks never run.
  `aplay` works on the same device. The `pipewire`/`pulse` ALSA devices did work. ALSA configs like
  this are common, so PortAudio would need device-picking logic on top of the system package it
  already requires.
- **miniaudio worked out of the box.** It picked its PulseAudio backend itself (PipeWire serves
  that), with no system packages. The design under test was: miniaudio's thread pulls frames from
  a generator, seek moves the read position, and pause stops the device. Measured:

  | control | latency |
  |---|---|
  | pause / stop | 0.1–0.2 ms (device stopped) |
  | resume | 3–8 ms to first new frame |
  | seek | 37–42 ms to first new frame (one 40 ms buffer) |

  Frames were pulled at exactly real-time rate (6.28 s of audio in 6.2 s of playing time).

## Decisions

1. **Default model: int8** (92 MB + 28 MB voices = 120 MB first download, versus 354 MB). Quality
   for the default voice is the same as fp32, and it's faster on few cores. `model = "full"` opts
   into fp32.
2. **Audio: miniaudio** instead of sounddevice. That removes the PortAudio install step and the
   ALSA-device fragility, and drops one thread of our own (miniaudio's thread calls us).
3. **Cap onnxruntime at 4 threads.** Same speed, and it leaves the CPU free for everything else.
4. **Keep segments ≤ 300 chars.** A long first sentence is the only thing that approaches the
   budget on weak hardware (~3 s here at 2 threads). If real users report slow starts, split
   *only the first* segment at its first comma.

Model checksums (SHA-256, model-files-v1.0 release; the release itself doesn't publish them):
```
6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb  kokoro-v1.0.int8.onnx
7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5  kokoro-v1.0.onnx
bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d  voices-v1.0.bin
```
