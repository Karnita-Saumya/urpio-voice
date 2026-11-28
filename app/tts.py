"""Generate speech in a cloned Sarvam voice."""
import asyncio
import base64
import logging

import httpx
from sarvamai import AsyncSarvamAI
from sarvamai.core.api_error import ApiError

from .audio_utils import join_wavs, split_text

log = logging.getLogger("tts")


class TTSError(Exception):
    """A Sarvam failure, already translated into an HTTP status + safe message."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _translate(err: Exception) -> TTSError:
    if isinstance(err, ApiError):
        status = err.status_code or 502
        detail = err.body
        if isinstance(detail, dict):
            detail = detail.get("error") or detail.get("detail") or detail.get("message") or detail
        log.warning("Sarvam API error %s: %s", status, str(detail)[:500])
        if status in (400, 422):
            return TTSError(400, f"Sarvam rejected the request: {detail}")
        if status in (401, 403):
            return TTSError(502, "Speech provider rejected our credentials or plan (check SARVAM_API_KEY).")
        if status == 429:
            return TTSError(503, "Speech provider rate limit reached. Retry shortly.")
        return TTSError(502, f"Speech provider error (HTTP {status}).")
    if isinstance(err, (httpx.TimeoutException, asyncio.TimeoutError)):
        return TTSError(504, "Speech provider timed out.")
    log.exception("Unexpected TTS error")
    return TTSError(502, "Speech provider request failed.")


async def synthesize(client: AsyncSarvamAI, voice_id: str, text: str,
                     language_code: str, pace: float) -> tuple[bytes, list[str]]:
    """Return (wav_bytes, sarvam_request_ids). Long text is split and re-joined."""
    chunks, request_ids = [], []
    for part in split_text(text):
        try:
            res = await client.voice_cloning.convert(
                voice_id=voice_id, text=part, language_code=language_code,
                pace=pace, output_audio_codec="wav")
        except Exception as e:  # noqa: BLE001 - translated to a safe HTTP error
            raise _translate(e) from e
        chunks.append(base64.b64decode(res.audio_b64 or res.audio))
        if getattr(res, "request_id", None):
            request_ids.append(res.request_id)
    return join_wavs(chunks), request_ids
