"""Make a cloned Sarvam voice say any text you give it.

Easiest (it asks you questions):
    .venv\\Scripts\\python.exe speak.py

Or all in one line:
    .venv\\Scripts\\python.exe speak.py --speaker 1 --text "नमस्ते, आप कैसे हैं?"
    .venv\\Scripts\\python.exe speak.py --speaker 2 --file my_text.txt

Options:
    --speaker 1|2        which cloned voice (from voices.json)
    --text "..."         the text to speak
    --file path.txt      read the text from a UTF-8 text file instead (good for long text)
    --lang hi-IN         language of the text (default hi-IN; e.g. en-IN for English)
    --pace 1.0           speed, 0.5 (slow) to 2.0 (fast)
    --out name.wav       output file name (default: output/speakerN_<date-time>.wav)
"""
import argparse
import base64
import json
import os
import sys
import wave
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from sarvamai import SarvamAI

from app.audio_utils import join_wavs, split_text  # shared with the HTTP API

sys.stdout.reconfigure(encoding="utf-8")
HERE = Path(__file__).parent
load_dotenv(HERE / ".env")
KEY = os.getenv("SARVAM_API_KEY", "").strip()


def hide_key(text: str) -> str:
    return text.replace(KEY, "***HIDDEN***") if KEY else text


def main() -> int:
    ap = argparse.ArgumentParser(description="Speak text in a cloned Sarvam voice.")
    ap.add_argument("--speaker", choices=["1", "2"])
    ap.add_argument("--text")
    ap.add_argument("--file")
    ap.add_argument("--lang", default="hi-IN")
    ap.add_argument("--pace", type=float, default=1.0)
    ap.add_argument("--out")
    args = ap.parse_args()

    if not KEY:
        print("SARVAM_API_KEY is missing in .env")
        return 1
    voices = json.loads((HERE / "voices.json").read_text(encoding="utf-8"))

    speaker = args.speaker or input("Which voice? Type 1 or 2: ").strip()
    entry = voices.get(f"speaker{speaker}", {})
    voice_id = entry.get("sarvam_voice_id")
    if not voice_id:
        print(f"No Sarvam voice saved for speaker {speaker!r}. Choose 1 or 2.")
        return 1

    if args.file:
        text = Path(args.file).read_text(encoding="utf-8")
    elif args.text:
        text = args.text
    else:
        text = input("Type the text to speak, then press Enter:\n> ")
    text = text.strip()
    if not text:
        print("No text given.")
        return 1

    parts = split_text(text)
    print(f"Voice: speaker {speaker} ({voice_id})  |  {len(text)} characters"
          + (f", split into {len(parts)} parts" if len(parts) > 1 else ""))

    client = SarvamAI(api_subscription_key=KEY)
    audio_chunks = []
    for i, part in enumerate(parts, 1):
        if len(parts) > 1:
            print(f"  generating part {i}/{len(parts)} ...")
        try:
            res = client.voice_cloning.convert(
                voice_id=voice_id, text=part, language_code=args.lang,
                pace=args.pace, output_audio_codec="wav")
        except Exception as e:
            status = getattr(e, "status_code", None)
            body = getattr(e, "body", None) or e
            print(f"❌ Sarvam error" + (f" (HTTP {status})" if status else "") + ":")
            print("   " + hide_key(str(body))[:1500])
            return 1
        audio_chunks.append(base64.b64decode(res.audio_b64 or res.audio))

    out = Path(args.out) if args.out else (
        HERE / "output" / f"speaker{speaker}_{datetime.now():%Y%m%d_%H%M%S}.wav")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(join_wavs(audio_chunks))
    with wave.open(str(out)) as w:
        secs = w.getnframes() / w.getframerate()
    print(f"✅ Saved {out} ({secs:.1f} seconds)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nCancelled.")
        sys.exit(1)
