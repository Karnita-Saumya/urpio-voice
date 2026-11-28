# Cloned Voice TTS API

An HTTP API that turns text into speech in two cloned voices (**male** and **female**) using
Sarvam AI voice cloning. Every generated WAV is stored in **MongoDB** (GridFS), and can be
downloaded later by its `audio_id`.

- Default language: Hindi (`hi-IN`). Also: `en-IN, bn-IN, gu-IN, kn-IN, ml-IN, mr-IN, od-IN, pa-IN, ta-IN, te-IN, as-IN`
- Output: WAV, 24 kHz, mono, 16-bit
- Interactive docs (Swagger): `GET /docs`

## Endpoints

**POST and DELETE** need the header `X-API-Key: <SERVICE_API_KEY>`.
**GET endpoints are public**: anyone with an `audio_id` / `audio_url` can play it (e.g. open it in a browser).

| Method | Path | API key | What it does |
|---|---|---|---|
| POST | `/v1/tts/male` | required | Speak text in the male voice |
| POST | `/v1/tts/female` | required | Speak text in the female voice |
| GET | `/v1/audio/{audio_id}` | no | Play / download a stored WAV |
| GET | `/v1/audio/{audio_id}/info` | no | Stored metadata (text, voice, duration, ...) |
| DELETE | `/v1/audio/{audio_id}` | required | Delete a stored WAV |
| GET | `/health` | no | `{"status":"ok","mongodb":"ok"}` |

### Request body (both TTS endpoints)

```json
{ "text": "नमस्ते! आप कैसे हैं?", "language_code": "hi-IN", "pace": 1.0 }
```

| Field | Required | Notes |
|---|---|---|
| `text` | yes | Native script. Up to 5000 chars (split into 1000-char Sarvam calls and joined). |
| `language_code` | no | Default `hi-IN`. |
| `pace` | no | 0.5 – 2.0, default 1.0. |

### Two response styles

`?response_format=json` (default): metadata. The audio is already saved in MongoDB:
```json
{
  "audio_id": "6b0acf127558cf871b27691a",
  "audio_url": "https://your-host/v1/audio/6b0acf127558cf871b27691a",
  "voice": "male", "language_code": "hi-IN", "characters": 38,
  "duration_seconds": 3.088, "sample_rate": 24000, "size_bytes": 148280,
  "created_at": "2026-11-28T12:54:42.838508Z"
}
```

`?response_format=wav`: the WAV bytes directly (`Content-Type: audio/wav`). The id is in the
`X-Audio-Id` and `X-Audio-Url` response headers. This is best when the caller plays the audio right away.

### Errors

| Status | Meaning |
|---|---|
| 400 | Text too long / Sarvam rejected the text |
| 401 | Missing or wrong `X-API-Key` (POST / DELETE) |
| 404 | `audio_id` not found |
| 422 | Invalid body (empty text, bad language, pace out of range) |
| 502 | Sarvam failed or rejected our Sarvam key |
| 503 | Sarvam rate limit, or MongoDB unavailable |
| 504 | Sarvam timed out |

Error body: `{"detail": "human readable message"}`.

## Examples

**curl**
```bash
curl -X POST "https://your-host/v1/tts/female?response_format=wav" \
  -H "X-API-Key: $SERVICE_API_KEY" -H "Content-Type: application/json" \
  -d '{"text":"नमस्ते! आपका दिन शुभ हो।"}' --output hello.wav
```

**Python (e.g. inside an agent tool)**
```python
import httpx

def speak(text: str, voice: str = "female") -> bytes:
    """voice: 'male' or 'female'. Returns WAV bytes."""
    r = httpx.post(f"{BASE_URL}/v1/tts/{voice}", params={"response_format": "wav"},
                   headers={"X-API-Key": SERVICE_API_KEY}, json={"text": text}, timeout=120)
    r.raise_for_status()
    return r.content
```

**Agent tool definition (JSON schema)**
```json
{
  "name": "speak_in_cloned_voice",
  "description": "Convert text to speech in a cloned male or female voice. Returns an audio_id and audio_url.",
  "input_schema": {
    "type": "object",
    "properties": {
      "text":  {"type": "string", "description": "Text to speak, in native script (Hindi by default)"},
      "voice": {"type": "string", "enum": ["male", "female"]}
    },
    "required": ["text", "voice"]
  }
}
```

## Configuration (environment variables)

| Variable | Required | Description |
|---|---|---|
| `SARVAM_API_KEY` | yes | Must be from the Sarvam organization that owns the voices |
| `MALE_VOICE_ID` | yes | `svc-...` |
| `FEMALE_VOICE_ID` | yes | `svc-...` |
| `MONGO_DB_URI` (or `MONGODB_URI`) | yes | e.g. `mongodb+srv://user:pass@cluster/` |
| `MONGODB_DB` | no | Default `voice_clone` |
| `GRIDFS_BUCKET` | no | Default `tts_audio` → collections `tts_audio.files`, `tts_audio.chunks` |
| `SERVICE_API_KEY` | strongly recommended | Clients send it as `X-API-Key`. If empty, the API is open to anyone. |
| `MAX_TEXT_CHARS` | no | Default 5000 |
| `SARVAM_TIMEOUT_SECONDS` | no | Default 60 |
| `PORT` | no | Container port, default 8000 |

See `.env.example`.

## Run locally

```powershell
.venv\Scripts\python.exe -m uvicorn app.main:app --port 8010
# open http://127.0.0.1:8010/docs
.venv\Scripts\python.exe tests\smoke_test.py http://127.0.0.1:8010   # end-to-end check (2 small Sarvam calls)
```

## Deploy (Docker)

```bash
docker build -t voice-tts-api .
docker run -d -p 8000:8000 --env-file .env --name voice-tts-api voice-tts-api
```

Works on any container host (Render, Railway, Fly.io, Google Cloud Run, AWS ECS/App Runner,
Azure Container Apps, a VM). On managed platforms, set the variables above in the
platform's secrets/env settings instead of uploading `.env`.

Deployment checklist:
1. **MongoDB Atlas → Network Access:** allow the server's outbound IP. Without this, `/health` shows `mongodb: unreachable`.
2. Set a long random `SERVICE_API_KEY`. The service spends Sarvam credit, so don't leave it open.
3. Serve over **HTTPS** (most platforms do this automatically).
4. Health check path: `/health`.
5. After deploying, run `python tests/smoke_test.py https://your-host`.

## Notes

- Sarvam voice cloning is **Beta**. Billing is per character of text.
- Generated audio is kept in MongoDB until deleted (`DELETE /v1/audio/{id}`). To expire
  automatically, add a TTL index on `tts_audio.files.uploadDate`. Note that this only removes the
  `.files` documents, so a cleanup job should also remove orphaned `.chunks`.
- The stored metadata includes the input `text`, and `/info` is public. Remove that field in `app/main.py` if the text is sensitive.
- GET is public by design. Audio IDs are MongoDB ObjectIds, which are hard to guess but not secret-grade random, so don't put confidential speech in this service without adding auth to GET.
- These voices belong to real people: use them only with their consent, and consider telling
  listeners the voice is AI-generated.
