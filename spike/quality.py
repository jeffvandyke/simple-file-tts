# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["torch", "torchaudio", "faster-whisper", "numpy"]
# [tool.uv.sources]
# torch = { index = "pytorch-cpu" }
# torchaudio = { index = "pytorch-cpu" }
# [[tool.uv.index]]
# name = "pytorch-cpu"
# url = "https://download.pytorch.org/whl/cpu"
# explicit = true
# ///
"""Score the WAVs from `bench.py samples` without listening.

UTMOS22 predicts a 1-5 naturalness MOS (per sentence, averaged); Whisper round-trip WER checks
intelligibility. Run: uv run quality.py
"""

import json
import re
import statistics
import wave
from pathlib import Path

import numpy as np
import torch
import torchaudio

OUT = Path(__file__).parent / "out"
SENTENCES = json.loads((OUT / "reference.json").read_text())
VOICES = ("af_heart", "af_bella", "bm_george")
MODELS = ("int8", "fp32")


def read_wav(path):
    with wave.open(str(path)) as w:
        pcm = np.frombuffer(w.readframes(w.getnframes()), "<i2")
        return pcm.astype(np.float32) / 32768, w.getframerate()


def words(text):
    text = text.lower().replace("-", " ")
    return re.sub(r"[^\w\s.]|(?<!\d)\.|\.(?!\d)", " ", text).split()


def wer(ref, hyp):
    r, h = words(ref), words(hyp)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
    return d[-1] / len(r)


def main():
    from faster_whisper import WhisperModel

    utmos = torch.hub.load("tarepan/SpeechMOS:v1.2.0", "utmos22_strong", trust_repo=True)
    asr = WhisperModel("base.en", device="cpu", compute_type="int8")
    reference = " ".join(SENTENCES)
    print(f"{'voice':10} {'model':5} | UTMOS mean (min) | Whisper WER")
    for voice in VOICES:
        for model in MODELS:
            scores = []
            for i in range(len(SENTENCES)):
                audio, sr = read_wav(OUT / "sentences" / f"{voice}-{model}-{i:02}.wav")
                with torch.no_grad():
                    scores.append(float(utmos(torch.from_numpy(audio).unsqueeze(0), sr)))
            audio, sr = read_wav(OUT / f"{voice}-{model}.wav")
            audio16k = torchaudio.functional.resample(torch.from_numpy(audio), sr, 16000).numpy()
            segments, _ = asr.transcribe(audio16k, beam_size=5)
            hyp = " ".join(s.text for s in segments)
            print(f"{voice:10} {model:5} | {statistics.mean(scores):5.2f} ({min(scores):.2f})     | "
                  f"{wer(reference, hyp):6.1%}")


if __name__ == "__main__":
    main()
