"""Reading the proof: payment screenshots (OCR) and voice notes (speech to text).

These are the agent's tools. Each returns plain text plus an id, so every amount the agent
records later can point back to the exact words it came from.
"""

from __future__ import annotations

import functools
import hashlib
from dataclasses import dataclass, field
from pathlib import Path

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".ogg", ".opus"}


@dataclass
class Source:
    """One piece of proof the worker sent."""

    id: str
    path: Path
    kind: str  # "screenshot" or "voice_note"
    text: str = ""
    sha256: str = ""
    meta: dict = field(default_factory=dict)


def kind_of(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in IMAGE_EXT:
        return "screenshot"
    if ext in AUDIO_EXT:
        return "voice_note"
    raise ValueError(f"Comprova reads screenshots and voice notes, not {ext} files")


def file_hash(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@functools.lru_cache(maxsize=1)
def _ocr():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


@functools.lru_cache(maxsize=2)
def _whisper(size: str):
    from faster_whisper import WhisperModel

    return WhisperModel(size, device="cpu", compute_type="int8")


def read_screenshot(path: Path) -> str:
    """Text on a payment screenshot, one line per row, top to bottom."""
    result, _ = _ocr()(str(path))
    if not result:
        return ""
    # Each item: [box, text, score]. Group boxes into rows by their vertical centre.
    items = []
    for box, text, score in result:
        ys = [p[1] for p in box]
        xs = [p[0] for p in box]
        items.append(((min(ys) + max(ys)) / 2, min(xs), max(ys) - min(ys), text))
    items.sort()
    rows: list[list[tuple]] = []
    for it in items:
        if rows and abs(rows[-1][0][0] - it[0]) < max(8, 0.5 * it[2]):
            rows[-1].append(it)
        else:
            rows.append([it])
    return "\n".join(" ".join(t for *_, t in sorted(r, key=lambda x: x[1])) for r in rows)


def _pcm16k(path: Path):
    """Decode any audio to 16 kHz mono float32 with ffmpeg (as WhatsApp voice notes are .opus/.ogg)."""
    import subprocess

    import numpy as np

    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", "16000", "-"],
        check=True, capture_output=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.float32)


def transcribe(path: Path, size: str = "small", language: str | None = None) -> tuple[str, dict]:
    """Words of a voice note, and how sure the model was."""
    segments, info = _whisper(size).transcribe(_pcm16k(path), language=language, beam_size=5, vad_filter=True)
    text = " ".join(s.text.strip() for s in segments).strip()
    return text, {"language": info.language, "language_probability": round(info.language_probability, 3)}
