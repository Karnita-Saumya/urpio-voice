"""Cloned-voice TTS API.

Endpoints
  POST   /v1/tts/male              text -> speech in the male cloned voice
  POST   /v1/tts/female            text -> speech in the female cloned voice
  GET    /v1/audio/{audio_id}      download a stored WAV
  GET    /v1/audio/{audio_id}/info metadata of a stored WAV
  DELETE /v1/audio/{audio_id}      delete a stored WAV
  GET    /health                   liveness + MongoDB check (no auth)

Run locally:  uvicorn app.main:app --reload
Docs:         http://localhost:8000/docs
"""
import logging
import secrets
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from gridfs import AsyncGridFSBucket
from pydantic import BaseModel, Field
from pymongo import AsyncMongoClient
from sarvamai import AsyncSarvamAI

from .audio_utils import wav_info
from .config import Settings, get_settings
from .storage import AudioStore
from .tts import TTSError, synthesize

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("api")

Language = Literal["hi-IN", "en-IN", "bn-IN", "gu-IN", "kn-IN", "ml-IN",
                   "mr-IN", "od-IN", "pa-IN", "ta-IN", "te-IN", "as-IN"]
Voice = Literal["male", "female"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    mongo = AsyncMongoClient(s.mongodb_uri.get_secret_value(), serverSelectionTimeoutMS=5000)
    db = mongo[s.mongodb_db]
    app.state.store = AudioStore(AsyncGridFSBucket(db, bucket_name=s.gridfs_bucket))
    app.state.db = db
    app.state.sarvam = AsyncSarvamAI(api_subscription_key=s.sarvam_api_key.get_secret_value(),
                                     timeout=s.sarvam_timeout_seconds)
    try:
        await db.command("ping")
        await db[f"{s.gridfs_bucket}.files"].create_index([("metadata.voice", 1), ("uploadDate", -1)])
        log.info("Connected to MongoDB database '%s'", s.mongodb_db)
    except Exception as e:  # noqa: BLE001 - keep starting; /health will report it
        log.error("MongoDB not reachable at startup: %s", type(e).__name__)
    if not s.service_api_key:
        log.warning("SERVICE_API_KEY is not set: the API is OPEN to anyone. Set it before deploying.")
    yield
    await mongo.close()


app = FastAPI(title="Cloned Voice TTS API", version="1.0.0", lifespan=lifespan,
              description="Hindi (and other Indian languages) text-to-speech in two cloned voices, "
                          "powered by Sarvam AI. Generated WAV files are stored in MongoDB (GridFS).")


# ---------- auth ----------
# Required on POST (creates audio, spends Sarvam credit) and DELETE.
# GET endpoints are public: anyone with an audio_id can fetch that audio.
def require_api_key(x_api_key: Annotated[str | None, Header(
                        description="Your SERVICE_API_KEY (required)")] = None,
                    s: Settings = Depends(get_settings)) -> None:
    if not s.service_api_key:
        return
    if not x_api_key or not secrets.compare_digest(x_api_key, s.service_api_key.get_secret_value()):
        raise HTTPException(401, "Missing or invalid X-API-Key header.")


# ---------- models ----------
class TTSRequest(BaseModel):
    text: str = Field(..., min_length=1, description="Text to speak (native script, e.g. Devanagari for Hindi).",
                      examples=["नमस्ते! आप कैसे हैं?"])
    language_code: Language = Field("hi-IN", description="Language of the text.")
    pace: float = Field(1.0, ge=0.5, le=2.0, description="Speech speed. 1.0 = normal.")


class TTSResponse(BaseModel):
    audio_id: str
    audio_url: str
    voice: Voice
    language_code: str
    characters: int
    duration_seconds: float
    sample_rate: int
    size_bytes: int
    created_at: datetime


# ---------- endpoints ----------
async def _generate(voice: Voice, body: TTSRequest, request: Request,
                    response_format: str, s: Settings):
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "Text is empty.")
    if len(text) > s.max_text_chars:
        raise HTTPException(400, f"Text too long ({len(text)} chars). Max is {s.max_text_chars}.")

    voice_id = s.male_voice_id if voice == "male" else s.female_voice_id
    try:
        wav, request_ids = await synthesize(request.app.state.sarvam, voice_id, text,
                                            body.language_code, body.pace)
    except TTSError as e:
        raise HTTPException(e.status_code, e.message) from e

    duration, sample_rate = wav_info(wav)
    try:
        file_id, created_at = await request.app.state.store.save(
            wav, filename=f"{voice}_{datetime.now():%Y%m%d_%H%M%S}.wav",
            metadata={"voice": voice, "voice_id": voice_id, "text": text,
                      "language_code": body.language_code, "pace": body.pace,
                      "duration_seconds": round(duration, 3), "sample_rate": sample_rate,
                      "sarvam_request_ids": request_ids})
    except Exception as e:  # noqa: BLE001
        log.error("Saving audio to MongoDB failed: %s", e)
        raise HTTPException(503, "Audio was generated but could not be stored (database unavailable).") from e

    audio_id = str(file_id)
    audio_url = str(request.url_for("get_audio", audio_id=audio_id))
    log.info("Generated %s audio %s (%d chars, %.1fs)", voice, audio_id, len(text), duration)

    if response_format == "wav":
        return Response(wav, media_type="audio/wav",
                        headers={"X-Audio-Id": audio_id, "X-Audio-Url": audio_url,
                                 "Content-Disposition": f'attachment; filename="{audio_id}.wav"'})
    return TTSResponse(audio_id=audio_id, audio_url=audio_url, voice=voice,
                       language_code=body.language_code, characters=len(text),
                       duration_seconds=round(duration, 3), sample_rate=sample_rate,
                       size_bytes=len(wav), created_at=created_at)


FORMAT_QUERY = Query("json", pattern="^(json|wav)$",
                     description="`json` = return metadata + audio_url (default); `wav` = return the audio file directly.")
RESPONSES = {200: {"content": {"audio/wav": {}}, "description": "JSON metadata, or WAV audio if response_format=wav"}}


@app.post("/v1/tts/male", response_model=TTSResponse, responses=RESPONSES,
          dependencies=[Depends(require_api_key)], tags=["tts"], summary="Speak text in the male voice")
async def tts_male(body: TTSRequest, request: Request, response_format: str = FORMAT_QUERY,
                   s: Settings = Depends(get_settings)):
    return await _generate("male", body, request, response_format, s)


@app.post("/v1/tts/female", response_model=TTSResponse, responses=RESPONSES,
          dependencies=[Depends(require_api_key)], tags=["tts"], summary="Speak text in the female voice")
async def tts_female(body: TTSRequest, request: Request, response_format: str = FORMAT_QUERY,
                     s: Settings = Depends(get_settings)):
    return await _generate("female", body, request, response_format, s)


@app.get("/v1/audio/{audio_id}", name="get_audio", tags=["audio"],
         summary="Play / download a stored WAV (no API key needed)", response_class=Response,
         responses={200: {"content": {"audio/wav": {}}}, 404: {"description": "Not found"}})
async def get_audio(audio_id: str, request: Request):
    found = await request.app.state.store.get(audio_id)
    if not found:
        raise HTTPException(404, "Audio not found.")
    data, _ = found
    # inline: browsers (and the /docs player) play it directly from audio_url
    return Response(data, media_type="audio/wav",
                    headers={"Content-Disposition": f'inline; filename="{audio_id}.wav"'})


@app.get("/v1/audio/{audio_id}/info", tags=["audio"],
         summary="Metadata of a stored WAV (no API key needed)")
async def get_audio_info(audio_id: str, request: Request):
    found = await request.app.state.store.get(audio_id)
    if not found:
        raise HTTPException(404, "Audio not found.")
    _, meta = found
    return {"audio_id": audio_id, **meta}


@app.delete("/v1/audio/{audio_id}", dependencies=[Depends(require_api_key)], tags=["audio"],
            summary="Delete a stored WAV", status_code=204)
async def delete_audio(audio_id: str, request: Request):
    if not await request.app.state.store.delete(audio_id):
        raise HTTPException(404, "Audio not found.")
    return Response(status_code=204)


@app.get("/health", tags=["health"], summary="Health check (no auth)")
async def health(request: Request):
    try:
        await request.app.state.db.command("ping")
        return {"status": "ok", "mongodb": "ok"}
    except Exception:  # noqa: BLE001
        return JSONResponse({"status": "degraded", "mongodb": "unreachable"}, status_code=503)
