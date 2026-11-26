"""Local WAV replay, ALSA microphone capture and Thai Whisper transcription."""

import array
import contextlib
import math
import re
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

RATE = 16_000
WINDOW_S = 0.020
WINDOW_BYTES = 640
SILENCE_WINDOWS = 16
VOCABULARY = "ขวด แก้ว กล่อง สีแดง สีน้ำเงิน สีเขียว"


def audio_level(chunk):
    samples = array.array("h", chunk)
    if sys.byteorder != "little":
        samples.byteswap()
    return math.sqrt(sum(sample * sample for sample in samples) / len(samples))


@contextlib.contextmanager
def source(wav_path, device):
    if wav_path is not None:
        with wave.open(str(wav_path), "rb") as wav:
            if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (RATE, 1, 2):
                raise ValueError("WAV must be mono PCM16 at 16 kHz")

            def replay():
                started = time.monotonic()
                for index in range(500):
                    block = wav.readframes(WINDOW_BYTES // 2).ljust(WINDOW_BYTES, b"\x00")
                    time.sleep(max(0, started + (index + 1) * WINDOW_S - time.monotonic()))
                    yield block

            yield replay()
        return

    command = ["arecord", "-q", "-D", device, "-t", "raw", "-f", "S16_LE",
               "-r", str(RATE), "-c", "1", "-d", "10"]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as recorder:
        try:
            yield iter(lambda: recorder.stdout.read(WINDOW_BYTES), b"")
        finally:
            if recorder.poll() is None:
                recorder.terminate()


def utterance(blocks, threshold):
    captured = bytearray()
    last_speech = None
    voiced, quiet = 0, 0
    for block in blocks:
        if len(block) != WINDOW_BYTES:
            break
        received = time.monotonic()
        captured.extend(block)
        if audio_level(block) >= threshold:
            last_speech, quiet = received, 0
            voiced += 1
        elif last_speech is not None:
            quiet += 1
            if quiet >= SILENCE_WINDOWS and voiced >= 4:
                return captured, last_speech
    raise ValueError("no complete speech within 10 seconds")


def transcribe(samples, executable, model, threads):
    seconds = len(samples) / (2 * RATE)
    audio_context = min(1500, max(384, math.ceil(seconds * 50) + 64))
    with tempfile.TemporaryDirectory(prefix="rover-thai-") as folder:
        stem = Path(folder) / "utterance"
        wav_path = stem.with_suffix(".wav")
        with wave.open(str(wav_path), "wb") as out:
            out.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            out.writeframes(samples)
        result = subprocess.run(
            [executable, "-m", str(model), "-f", str(wav_path), "-l", "th", "-t", str(threads),
             "--audio-ctx", str(audio_context), "--prompt", VOCABULARY,
             "--no-gpu", "--no-prints", "--no-timestamps", "--output-txt", "--output-file", str(stem)],
            capture_output=True, text=True, timeout=40,
        )
        if result.returncode != 0:
            raise RuntimeError(f"Whisper exited {result.returncode}: {result.stderr[-800:]}")
        return stem.with_suffix(".txt").read_text(encoding="utf-8").strip()


def command_supported(text):
    normalized = re.sub(r"[\s.,!?…]", "", text).rstrip("ๆ")
    for polite in ("ครับ", "ค่ะ", "คะ"):
        normalized = normalized.removesuffix(polite)
    return normalized == "ไปที่ขวดสีแดง"
