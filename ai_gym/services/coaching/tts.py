from io import BytesIO

try:
    from gtts import gTTS
except ImportError:
    gTTS = None


class TextToSpeech:
    """Converts coaching text to MP3 bytes via gTTS with safe fallback."""

    def speak(self, text, lang="en"):
        cleaned = (text or "").strip()
        if not cleaned or gTTS is None:
            return None

        try:
            buffer = BytesIO()
            gTTS(text=cleaned, lang=lang).write_to_fp(buffer)
            buffer.seek(0)
            return buffer.read()
        except Exception:
            return None
