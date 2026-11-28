"""Create cloned voices on Sarvam and ElevenLabs, then test each voice.

Run:  .venv\\Scripts\\python.exe clone_voices.py              (Sarvam only - the default)
      .venv\\Scripts\\python.exe clone_voices.py --elevenlabs (also do ElevenLabs)
      add --regenerate to make the test audio again even if it already exists

- Reads API keys from .env (never prints them).
- Saves voice IDs in voices.json, so re-running does NOT create duplicates.
- Saves test audio in the output/ folder.
"""
import base64
import json
import os
import sys
import traceback
from pathlib import Path

from dotenv import load_dotenv
from elevenlabs.client import ElevenLabs
from sarvamai import SarvamAI

sys.stdout.reconfigure(encoding="utf-8")
HERE = Path(__file__).parent
load_dotenv(HERE / ".env")

SARVAM_KEY = os.getenv("SARVAM_API_KEY", "").strip()
ELEVEN_KEY = (os.getenv("ELEVENLABS_API_KEY") or os.getenv("ELEVEN_API_KEY") or "").strip()

# Default Hindi test sentence.
TEST_TEXT = "नमस्ते! यह मेरी आवाज़ का एक छोटा सा परीक्षण है। आज का दिन बहुत अच्छा है।"

SPEAKERS = [
    {"key": "speaker1", "name": "Speaker 1 (audio 1)",
     "sarvam_clip": "clips/audio1_sarvam_13s.wav",
     "eleven_clip": "clips/audio1_elevenlabs_2min.wav"},
    {"key": "speaker2", "name": "Speaker 2 (Audio 2)",
     "sarvam_clip": "clips/audio2_sarvam_14s.wav",
     "eleven_clip": "clips/audio2_elevenlabs_80s.wav"},
]

USE_ELEVENLABS = "--elevenlabs" in sys.argv
REGENERATE = "--regenerate" in sys.argv

VOICES_FILE = HERE / "voices.json"
OUT_DIR = HERE / "output"


def hide_keys(text: str) -> str:
    """Remove API keys from any text before it is printed."""
    for k in (SARVAM_KEY, ELEVEN_KEY):
        if k:
            text = text.replace(k, "***HIDDEN***")
    return text


def explain_error(where: str, err: Exception) -> None:
    status = getattr(err, "status_code", None)
    body = getattr(err, "body", None)
    print(f"  ❌ {where} failed: {type(err).__name__}"
          + (f" (HTTP {status})" if status else ""))
    print("     " + hide_keys(str(body if body is not None else err))[:1500])


def load_voices() -> dict:
    return json.loads(VOICES_FILE.read_text(encoding="utf-8")) if VOICES_FILE.exists() else {}


def save_voices(v: dict) -> None:
    VOICES_FILE.write_text(json.dumps(v, indent=2), encoding="utf-8")


def sarvam_step(client: SarvamAI, sp: dict, voices: dict) -> bool:
    entry = voices.setdefault(sp["key"], {})
    if entry.get("sarvam_voice_id"):
        print(f"  Sarvam voice already exists, reusing: {entry['sarvam_voice_id']}")
    else:
        print(f"  Sarvam: uploading {sp['sarvam_clip']} ...")
        try:
            with open(HERE / sp["sarvam_clip"], "rb") as f:
                res = client.voice_cloning.create_voice(file=f, name=sp["name"], language="hi-IN")
        except Exception as e:
            explain_error("Sarvam create voice", e)
            return False
        entry["sarvam_voice_id"] = res.data.voice_id
        save_voices(voices)
        print(f"  ✅ Sarvam voice created: {res.data.voice_id}")

    out = OUT_DIR / f"{sp['key']}_sarvam.wav"
    if out.exists() and not REGENERATE:
        print(f"  Test audio already exists, skipping: {out.relative_to(HERE)}")
        return True
    print("  Sarvam: generating test sentence ...")
    try:
        res = client.voice_cloning.convert(
            voice_id=entry["sarvam_voice_id"], text=TEST_TEXT, language_code="hi-IN")
    except Exception as e:
        explain_error("Sarvam generate speech", e)
        return False
    out.write_bytes(base64.b64decode(res.audio_b64 or res.audio))
    print(f"  ✅ Saved {out.relative_to(HERE)}")
    return True


def eleven_step(client: ElevenLabs, sp: dict, voices: dict) -> bool:
    entry = voices.setdefault(sp["key"], {})
    if entry.get("elevenlabs_voice_id"):
        print(f"  ElevenLabs voice already exists, reusing: {entry['elevenlabs_voice_id']}")
    else:
        print(f"  ElevenLabs: uploading {sp['eleven_clip']} ...")
        try:
            with open(HERE / sp["eleven_clip"], "rb") as f:
                res = client.voices.ivc.create(
                    name=sp["name"], files=[f],
                    description="Cloned from phone-quality (8 kHz) Hindi recording",
                    labels={"language": "hi"})
        except Exception as e:
            explain_error("ElevenLabs create voice", e)
            return False
        entry["elevenlabs_voice_id"] = res.voice_id
        save_voices(voices)
        print(f"  ✅ ElevenLabs voice created: {res.voice_id}")

    print("  ElevenLabs: generating test sentence ...")
    try:
        audio = client.text_to_speech.convert(
            voice_id=entry["elevenlabs_voice_id"], text=TEST_TEXT,
            model_id="eleven_multilingual_v2", output_format="mp3_44100_128")
        out = OUT_DIR / f"{sp['key']}_elevenlabs.mp3"
        out.write_bytes(b"".join(audio))
    except Exception as e:
        explain_error("ElevenLabs generate speech", e)
        return False
    print(f"  ✅ Saved {out.relative_to(HERE)}")
    return True


def main() -> int:
    needed = [("SARVAM_API_KEY", SARVAM_KEY)]
    if USE_ELEVENLABS:
        needed.append(("ELEVENLABS_API_KEY / ELEVEN_API_KEY", ELEVEN_KEY))
    missing = [n for n, k in needed if not k]
    if missing:
        print("Missing in .env:", ", ".join(missing))
        return 1
    OUT_DIR.mkdir(exist_ok=True)
    voices = load_voices()
    sarvam = SarvamAI(api_subscription_key=SARVAM_KEY)
    eleven = ElevenLabs(api_key=ELEVEN_KEY) if USE_ELEVENLABS else None
    if not USE_ELEVENLABS:
        print("ElevenLabs is OFF (run with --elevenlabs to include it).")

    ok = True
    for sp in SPEAKERS:
        print(f"\n=== {sp['name']} ===")
        ok &= sarvam_step(sarvam, sp, voices)
        if eleven:
            ok &= eleven_step(eleven, sp, voices)

    print("\n=== Voice IDs (also saved in voices.json) ===")
    for sp in SPEAKERS:
        e = voices.get(sp["key"], {})
        print(f"  {sp['name']}:")
        print(f"     Sarvam:     {e.get('sarvam_voice_id', '(not created)')}")
        if USE_ELEVENLABS:
            print(f"     ElevenLabs: {e.get('elevenlabs_voice_id', '(not created)')}")
    print("\nAll steps succeeded." if ok else "\nSome steps failed - see ❌ messages above.")
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print(hide_keys(traceback.format_exc()))
        sys.exit(1)
