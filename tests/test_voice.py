import base64
import io
import wave

import pytest

from services.voice.smoke import decode


def test_decode_checks_full_pcm_frames():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as f:
        f.setparams((1, 2, 8000, 0, "NONE", ""))
        f.writeframes(bytes(16000))
    data = buffer.getvalue()
    assert decode(base64.b64encode(data)) == (data, 1)
    with pytest.raises(ValueError):
        decode(base64.b64encode(data[:-1]))
