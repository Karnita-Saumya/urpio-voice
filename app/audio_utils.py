"""Small helpers for splitting text and joining WAV audio."""
import io
import re
import wave

SARVAM_MAX_CHARS = 1000  # Sarvam's limit per request


def split_text(text: str, limit: int = SARVAM_MAX_CHARS) -> list[str]:
    """Split text into pieces under `limit` chars, preferring sentence ends (। . ! ?)."""
    sentences = re.split(r"(?<=[।.!?])\s+", text.strip())
    parts, cur = [], ""
    for s in sentences:
        while len(s) > limit:  # a single very long sentence: cut at a space
            cut = s.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            parts.append(s[:cut].strip())
            s = s[cut:].strip()
        if len(cur) + len(s) + 1 > limit:
            parts.append(cur.strip())
            cur = s
        else:
            cur = f"{cur} {s}"
    if cur.strip():
        parts.append(cur.strip())
    return [p for p in parts if p]


def join_wavs(chunks: list[bytes]) -> bytes:
    """Concatenate WAV files that share the same format into one WAV."""
    if len(chunks) == 1:
        return chunks[0]
    buf = io.BytesIO()
    with wave.open(io.BytesIO(chunks[0])) as first, wave.open(buf, "wb") as out:
        out.setparams(first.getparams())
        for c in chunks:
            with wave.open(io.BytesIO(c)) as w:
                out.writeframes(w.readframes(w.getnframes()))
    return buf.getvalue()


def wav_info(data: bytes) -> tuple[float, int]:
    """Return (duration_seconds, sample_rate) of a WAV."""
    with wave.open(io.BytesIO(data)) as w:
        return w.getnframes() / w.getframerate(), w.getframerate()
