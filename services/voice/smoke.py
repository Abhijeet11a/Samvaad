"""Explicit, local synthetic speech check. Run with python -m services.voice.smoke."""
import base64
import io
import os
import wave

from dotenv import load_dotenv

from services.policy import PRIVATE, reserve

SAMPLES = {"happy": "Happy", "sad": "Sad"}

LINE = "I thought you would never come back."


def decode(audio):
    data = base64.b64decode(audio, validate=True)
    with wave.open(io.BytesIO(data)) as wav:
        duration = wav.getnframes() / wav.getframerate()
        expected = wav.getnframes() * wav.getsampwidth() * wav.getnchannels()
        if not 0.2 < duration < 30 or len(wav.readframes(wav.getnframes())) != expected:
            raise ValueError("Invalid audio")
    return data, duration


def main():
    load_dotenv(PRIVATE.parent / ".env", interpolate=False)
    if not all(os.getenv(k) for k in ("SARVAM_API_KEY", "SARVAM_TTS_MODEL", "SARVAM_SPEAKER")):
        raise SystemExit("Configure the provider in the local environment first.")
    from sarvamai import SarvamAI
    client = SarvamAI(api_subscription_key=os.environ["SARVAM_API_KEY"], timeout=90,
                      follow_redirects=False)
    for key, label in SAMPLES.items():
        path = PRIVATE / f"{key}.wav"
        if path.exists():
            try:
                decode(base64.b64encode(path.read_bytes()))
            except Exception:
                raise SystemExit(f"Invalid cached {label} WAV. Move it aside before retrying.") from None
            print(f"{label} already present, skipping.")
            continue
        if not reserve():
            raise SystemExit("Live budget disabled or exhausted.")
        try:
            result = client.text_to_speech.convert(
                text=f"<{key}>{LINE}", language_code="en-IN",
                model=os.environ["SARVAM_TTS_MODEL"], speaker=os.environ["SARVAM_SPEAKER"],
                request_options={"max_retries": 0})
            data, duration = decode(result.audios[0])
        except Exception as exc:
            code = getattr(exc, "status_code", None)
            raise SystemExit(f"{label} failed ({type(exc).__name__}, HTTP {code}).") from None
        temporary = path.with_suffix(".part")
        temporary.write_bytes(data)
        temporary.replace(path)
        print(f"{label} synthetic sample: {duration:.2f}s")


if __name__ == "__main__":
    main()
