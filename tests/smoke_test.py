"""End-to-end check of a running API.

    .venv\\Scripts\\python.exe tests\\smoke_test.py [base_url]

Default base_url: http://127.0.0.1:8000. Reads SERVICE_API_KEY from .env.
Makes 2 real (small) Sarvam calls. Saves the audio in output/.
"""
import os
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
KEY = os.getenv("SERVICE_API_KEY", "")
H = {"X-API-Key": KEY}
results = []


def check(name, cond, extra=""):
    results.append(cond)
    print(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"  ({extra})" if extra else ""))


c = httpx.Client(base_url=BASE, timeout=120)

for _ in range(15):  # wait for the server to start
    try:
        if c.get("/health").status_code in (200, 503):
            break
    except httpx.TransportError:
        time.sleep(1)
else:
    print(f"FAIL  cannot reach the server at {BASE}. Is it running? (.\\run_server.ps1)")
    sys.exit(1)

r = c.get("/health")
check("GET /health", r.status_code == 200 and r.json().get("mongodb") == "ok", r.text)

r = c.post("/v1/tts/male", json={"text": "नमस्ते"})
check("no API key -> 401", r.status_code == 401, str(r.status_code))

r = c.post("/v1/tts/male", headers=H, json={"text": "नमस्ते! मैं आपकी कैसे मदद कर सकता हूँ?"})
ok = r.status_code == 200
check("POST /v1/tts/male (json)", ok, r.text[:300])
male = r.json() if ok else {}

if male:
    r = c.get(f"/v1/audio/{male['audio_id']}")  # public: no key
    good = r.status_code == 200 and r.content[:4] == b"RIFF"
    check("GET /v1/audio/{id} (no key) returns WAV from MongoDB", good, f"{len(r.content)} bytes")
    if good:
        (ROOT / "output" / "api_male_test.wav").write_bytes(r.content)
    r = c.get(f"/v1/audio/{male['audio_id']}/info")  # public: no key
    check("GET /v1/audio/{id}/info (no key)", r.status_code == 200 and r.json().get("voice") == "male", r.text[:200])
    r = c.delete(f"/v1/audio/{male['audio_id']}")
    check("DELETE without key -> 401", r.status_code == 401, str(r.status_code))

r = c.post("/v1/tts/female?response_format=wav", headers=H,
           json={"text": "नमस्ते! मैं आपकी कैसे मदद कर सकती हूँ?", "pace": 1.1})
good = r.status_code == 200 and r.headers.get("content-type") == "audio/wav" and "x-audio-id" in r.headers
check("POST /v1/tts/female?response_format=wav", good,
      f"{r.status_code}, {len(r.content)} bytes" if good else r.text[:300])
female_id = r.headers.get("x-audio-id") if good else None
if good:
    (ROOT / "output" / "api_female_test.wav").write_bytes(r.content)

r = c.get("/v1/audio/not-a-real-id")
check("bad audio id -> 404", r.status_code == 404, str(r.status_code))

r = c.post("/v1/tts/female", headers=H, json={"text": ""})
check("empty text -> 422", r.status_code == 422, str(r.status_code))

r = c.post("/v1/tts/female", headers=H, json={"text": "क" * 6000})
check("too-long text -> 400 (no Sarvam call)", r.status_code == 400, r.text[:120])

r = c.post("/v1/tts/female", headers=H, json={"text": "hello", "language_code": "xx-XX"})
check("invalid language -> 422", r.status_code == 422, str(r.status_code))

if male:
    r = c.delete(f"/v1/audio/{male['audio_id']}", headers=H)
    check("DELETE /v1/audio/{id} -> 204", r.status_code == 204, str(r.status_code))
    r = c.get(f"/v1/audio/{male['audio_id']}")
    check("deleted audio -> 404", r.status_code == 404, str(r.status_code))

if female_id:  # clean up: don't leave test audio in MongoDB
    c.delete(f"/v1/audio/{female_id}", headers=H)

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
