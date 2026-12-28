"""Exercise assisted editing with synthetic media and a local mocked provider."""
from io import BytesIO
import json
from unittest.mock import AsyncMock
from uuid import uuid4
import wave

import httpx
import pytest
from fastapi import Response
from fastapi.testclient import TestClient

from services import policy
from services.gateway import tools
from services.gateway.main import app

client = TestClient(app, base_url="http://127.0.0.1:8000",
                    headers={"origin": "http://127.0.0.1:5173"})
pdf = b"%PDF-1.7\n" + b"0" * 66000 + b"%%EOF"
headers = {"content-type": "application/pdf"}


@pytest.fixture
def auth():
    client.headers["authorization"] = "Bearer " + client.post("/api/session").json()["token"]
    yield
    client.post("/api/discard")
    del client.headers["authorization"]


@pytest.fixture
def provider(monkeypatch, tmp_path, auth):
    monkeypatch.setattr(policy, "PRIVATE", tmp_path)
    monkeypatch.setenv("SARVAM_API_KEY", "fixture")
    monkeypatch.setenv("SAMVAAD_LIVE_REQUESTS", "1")
    requests, responses = [], []

    async def send(self, request, **kwargs):
        assert request.url.host == "api.sarvam.ai"
        assert request.headers["api-subscription-key"] == "fixture"
        await request.aread()
        requests.append(request)
        reply = responses.pop(0)
        if isinstance(reply, int):
            return httpx.Response(reply, request=request, text="private content")
        return httpx.Response(200, request=request, json=reply)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    return requests, responses


def test_writing_is_a_metered_preview(provider):
    requests, responses = provider
    brief = dict(idea="A train arrives", language="en-IN", cast="Mira", genre="", direction="")
    for invalid in (dict(brief, idea=" "), dict(brief, language="xx"), dict(brief, project="other")):
        assert client.post("/api/write", json=invalid).status_code == 422
    assert not requests
    responses.append({"choices": [{"message": {"content": "Mira: Just in time."}}]})
    assert client.post("/api/write", json=brief).json() == {"text": "Mira: Just in time."}
    assert requests[0].url.path == "/v2/chat/completions"
    assert client.post("/api/write", json=brief).status_code == 403
    assert len(requests) == 1


def analyze_mixed(monkeypatch, phrases=None):
    from services.director.script import split_script
    monkeypatch.setenv("SAMVAAD_SERVICE_TOKEN", "fixture")
    text = "Mira: [Softly] Hmm… tum kahan ho? The train is here.\n" * 2

    async def director(self, url, **kwargs):
        if url.endswith("/analyze"):
            return httpx.Response(200, request=httpx.Request("POST", url), json={
                "mode": "sarvam", "blocks": [dict(b.model_dump(), hindi_phrases=phrases) for b in split_script(text)]})
        return await self.request("POST", url, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "post", director)
    response = client.post("/api/analyze", json={"text": text, "mode": "sarvam"})
    assert response.status_code == 200
    assert "".join(b["text"] for b in response.json()["blocks"]) == text
    return response.json()


def test_model_selected_hindi_is_batched_and_validated(provider, monkeypatch):
    requests, responses = provider
    monkeypatch.setenv("SAMVAAD_LIVE_REQUESTS", "4")
    responses.append({"transliterated_text": "तुम कहाँ हो"})
    result = analyze_mixed(monkeypatch, ["Mira", "unrelated", "tum kahan ho", "The train is here"])
    assert len(requests) == 1 and json.loads(requests[0].content)["input"] == "tum kahan ho"
    for block in result["blocks"]:
        assert block["pronunciation"] == "Hmm… तुम कहाँ हो? The train is here."
        assert "hindi_phrases" not in block and block["language_hint"] == "hi-IN"


def test_ambiguous_and_multilingual_spans():
    from services.gateway.languages import selected_words
    text = "Hi Kal, Main office ja rahi hoon. Kal, 明日! नमस्ते।"
    matches = selected_words(text, ["Kal", "Main", "ja rahi hoon", "Kal"], {"kal"})
    assert [m[0] for m in matches] == ["Main", "ja", "rahi", "hoon"]


def test_language_enrichment_separates_spans_and_reuses_results(provider, monkeypatch):
    requests, responses = provider
    monkeypatch.setenv("SAMVAAD_LIVE_REQUESTS", "7")
    responses.extend([{"language_code": "hi-IN", "script_code": "Latn"},
                      {"transliterated_text": "तुम कहाँ हो"}])
    result = analyze_mixed(monkeypatch)
    for b in result["blocks"]:
        assert b["language_hint"] == "hi-IN"
        assert b["pronunciation"] == "Hmm… तुम कहाँ हो? The train is here."
    assert [r.url.path for r in requests] == ["/text-lid", "/transliterate"]
    assert json.loads(requests[1].content) == {
        "input": "tum kahan ho", "source_language_code": "en-IN", "target_language_code": "hi-IN"}
    assert policy.remaining_requests() == 4


@pytest.mark.parametrize("reply", [429, {"transliterated_text": "<shout>rewritten"}])
def test_language_failure_falls_back_without_rewriting(provider, monkeypatch, reply):
    requests, responses = provider
    monkeypatch.setenv("SAMVAAD_LIVE_REQUESTS", "7")
    responses.extend([{"language_code": "hi-IN", "script_code": "Latn"}, reply])
    result = analyze_mixed(monkeypatch)
    assert result["language_fallback"] and len(requests) == 2
    assert all("pronunciation" not in b for b in result["blocks"])


def test_language_assistance_leaves_room_for_voice(provider, monkeypatch):
    monkeypatch.setenv("SAMVAAD_LIVE_REQUESTS", "3")
    result = analyze_mixed(monkeypatch)
    assert not provider[0] and policy.remaining_requests() == 2
    assert all("pronunciation" not in b for b in result["blocks"])


def test_english_dominant_mixed_line_checks_hindi_clause_only(provider, monkeypatch):
    requests, replies = provider
    monkeypatch.setenv("SAMVAAD_LIVE_REQUESTS", "7")
    replies.extend([{"language_code": "en-IN", "script_code": "Latn"},
                    {"language_code": "hi-IN", "script_code": "Latn"},
                    {"transliterated_text": "तुम कहाँ हो"}])
    result = analyze_mixed(monkeypatch)
    assert [r.url.path for r in requests] == ["/text-lid", "/text-lid", "/transliterate"]
    assert json.loads(requests[1].content)["input"] == "tum kahan ho"
    assert result["blocks"][0]["pronunciation"] == "Hmm… तुम कहाँ हो? The train is here."


def test_incomplete_draft_is_not_returned(provider):
    _, responses = provider
    responses.append({"choices": [{"message": {"content": "partial"}, "finish_reason": "length"}]})
    result = client.post("/api/write", json=dict(idea="Rain", language="hi-IN", cast="", genre="", direction=""))
    assert result.status_code == 502
    assert "partial" not in result.text


def test_alternate_preserves_lines_and_budget(provider):
    requests, responses = provider
    lines = [dict(id="one", language="hi-IN", text="हाँ"), dict(id="two", language="en-IN", text="No")]
    responses.append({"translated_text": "Yes"})
    response = client.post("/api/translate", json=dict(lines=lines, target="en-IN"))
    assert response.json()["lines"] == [dict(id="one", language="en-IN", text="Yes"), lines[1]]
    assert len(requests) == 1 and b"sarvam-translate:v1" in requests[0].content
    assert policy.remaining_requests() == 0


def test_no_partial_spend_on_invalid_or_over_budget_translation(provider):
    lines = [dict(id=str(i), language="hi-IN", text="हाँ") for i in range(2)]
    for payload, code in [(lines, 403), ([lines[0]] * 2, 422), ([dict(lines[0], language="??")], 422)]:
        assert client.post("/api/translate", json=dict(lines=payload, target="en-IN")).status_code == code
    assert not provider[0] and policy.remaining_requests() == 1


def test_compare_combining_marks_repeats_and_unavailable_metadata():
    result = tools.compare("माँ! DON’T go go.", {"transcript": "माँ dont go"})
    assert result["missing"] == ["go"] and result["review"]
    assert result["timestamps"] == [] and result["confidence"] is None
    assert tools.compare("दिन", {"transcript": "दीन"})["unexpected"] == ["दीन"]
    assert not tools.compare("HI।", {"transcript": "hi"})["review"]
    assert tools.compare("HI", {"transcript": "hi", "language_probability": .3})["review"]


def wav(seconds):
    buffer = BytesIO()
    with wave.open(buffer, "wb") as stream:
        stream.setparams((1, 2, 8000, 0, "NONE", ""))
        stream.writeframes(bytes(16000 * seconds))
    return Response(buffer.getvalue())


def test_verify_project_scoped_completed_audio(monkeypatch, provider):
    requests, responses = provider
    data = dict(project=str(uuid4()), take=str(uuid4()))
    job = dict(id=data["take"], state="done", text="Welcome home")
    monkeypatch.setattr(tools.production, "jobs", AsyncMock(return_value=[job]))
    audio = AsyncMock(side_effect=[wav(31), wav(1)])
    monkeypatch.setattr(tools.production, "audio", audio)
    assert client.post("/api/verify", json=dict(data, take=str(uuid4()))).status_code == 404
    assert client.post("/api/verify", json=data).status_code == 422
    assert not requests
    responses.append(dict(transcript="Welcome", language_probability=.97,
                          words=[dict(text="Welcome", start=.2, end=.9)]))
    result = client.post("/api/verify", json=data).json()
    assert result == dict(transcript="Welcome", confidence=.97, review=True,
                          missing=["home"], unexpected=[], timestamps=[dict(word="Welcome", start=.2, end=.9)])
    assert requests[0].url.path == "/speech-to-text"
    assert b"RIFF" in requests[0].content and b"saaras:v4" in requests[0].content


def test_pdf_reading_order_and_charge_only_submission(provider):
    requests, responses = provider
    pages = [dict(page_num=2, blocks=[dict(reading_order=1, text="C")]),
             dict(page_num=1, blocks=[dict(reading_order=2, text="B"), dict(reading_order=1, text="A")])]
    responses.extend([dict(job_id="doc-1"), dict(status="completed"), dict(documents=[dict(pages=pages)])])
    response = client.post("/api/document", content=pdf, headers=headers)
    assert response.json() == {"text": "A\nB\nC"}
    assert [r.url.path for r in requests] == ["/doc-ai/v1/job/" + key for key in
                                             ("parse", "doc-1/status", "doc-1/results")]
    assert pdf in requests[0].content and b"mixed" in requests[0].content
    assert policy.remaining_requests() == 0


def test_pdf_validation_before_spend(provider):
    assert client.post("/api/document", content=pdf).status_code == 422
    assert client.post("/api/document", content=b"fake", headers=headers).status_code == 422
    assert client.post("/api/document", content=bytes(4_000_001), headers=headers).status_code == 413
    assert not provider[0]


@pytest.mark.parametrize("replies,code", [([429], 429), ([{}], 502),
                                           ([dict(job_id="test"), dict(status="partially_completed")], 502)])
def test_safe_document_errors(provider, replies, code):
    provider[1].extend(replies)
    response = client.post("/api/document", content=pdf, headers=headers)
    assert response.status_code == code
    assert "private content" not in response.text


def test_prism_scopes_questions_and_preserves_direction(provider, monkeypatch):
    from services.gateway import assistance
    line = dict(id=str(uuid4()), character="a", text="Mira: Wait!", emotion="neutral", direction=None)
    project = dict(lines=[line], characters=[dict(id="a", name="Mira")])
    monkeypatch.setattr(assistance, "get_project", AsyncMock(return_value=project))
    body = dict(project=str(uuid4()), line=str(uuid4()))
    assert client.post("/api/review", json=body).status_code == 404
    scores = dict(speaker=.1, emotion=.8, intent=.25)
    provider[1].append({"answers": {key: {"noul": v} for key, v in scores.items()}})
    assert client.post("/api/review", json=dict(body, line=line["id"])).json() == scores
    assert provider[0][0].url.path == "/v2/systemone"
    assert line["emotion"] == "neutral"


@pytest.mark.parametrize("degraded,status", [(None, 200), ("unavailable", 502)])
def test_dictate_distinct_endpoint_and_finished_text(provider, degraded, status, monkeypatch):
    monkeypatch.setattr("services.gateway.assistance.clips", lambda *_: [b"clip"])
    headers = {"content-type": "audio/webm"}
    assert client.post("/api/dictate", content=b"wrong", headers=headers).status_code == 422
    provider[1].append(dict(text="Hello.", transcript="Um hello", degraded=degraded))
    response = client.post("/api/dictate", content=bytes.fromhex("1a45dfa3")+bytes(70000), headers=headers)
    assert response.status_code == status
    if not degraded:
        assert response.json() == {"text": "Hello."}
    assert provider[0][0].url.path == "/v2/dictate"


def test_disconnect_stops_followup_requests(provider, monkeypatch):
    requests, responses = provider
    monkeypatch.setenv("SAMVAAD_LIVE_REQUESTS", "3")
    monkeypatch.setattr(tools.Request, "is_disconnected", AsyncMock(side_effect=[False, True, True]))
    lines = [dict(id=str(i), language="hi-IN", text="A") for i in range(2)]
    responses.extend([dict(translated_text="A"), dict(job_id="doc-2")])
    assert client.post("/api/translate", json=dict(lines=lines, target="en-IN")).status_code == 409
    assert client.post("/api/document", content=pdf, headers=headers).status_code == 409
    assert len(requests) == 2 and policy.remaining_requests() == 1


def test_draft_token_exhaustion_keeps_reasoning_private(provider):
    requests, responses = provider
    responses.append({"choices": [{"message": {"content": None, "reasoning_content": "private"},
                                     "finish_reason": "length"}]})
    brief = dict(idea="A train arrives", language="en-IN", cast="Mira", genre="", direction="")
    response = client.post("/api/write", json=brief)
    assert response.status_code == 502
    assert response.json() == {"detail": "Incomplete draft. Try a shorter brief."}
    assert len(requests) == 1


def test_long_dictation(provider, monkeypatch):
    import subprocess
    from imageio_ffmpeg import get_ffmpeg_exe
    from services.gateway.assistance import clips
    audio = subprocess.check_output([get_ffmpeg_exe(), "-loglevel", "error", "-f", "lavfi",
        "-i", "sine=frequency=220:duration=65", "-c:a", "libopus", "-f", "webm", "-"])
    parts = clips(audio, "audio/webm")
    frames = [wave.open(BytesIO(part)).getnframes() for part in parts]
    assert len(parts) == 3 and sum(frames) == 65 * 16000 and max(frames) <= 29 * 16000
    headers = {"content-type": "audio/webm"}
    assert client.post("/api/dictate", content=audio, headers=headers).status_code == 403
    assert not provider[0]
    monkeypatch.setenv("SAMVAAD_LIVE_REQUESTS", "3")
    provider[1].extend({"text": word} for word in ("One", "two", "three"))
    assert client.post("/api/dictate", content=audio, headers=headers).json() == {"text": "One two three"}
    assert len(provider[0]) == 3


@pytest.mark.parametrize("duration", [179, 182])
def test_seekable_mp4_limit(duration, tmp_path):
    import subprocess
    from fastapi import HTTPException
    from imageio_ffmpeg import get_ffmpeg_exe
    from services.gateway.assistance import clips
    source = tmp_path / "recording.mp4"
    subprocess.check_call([get_ffmpeg_exe(), "-v", "error", "-f", "lavfi",
        "-i", f"sine=frequency=310:duration={duration}", "-c:a", "aac", "-b:a", "64k",
        str(source)])
    audio = source.read_bytes()
    if duration > 180:
        with pytest.raises(HTTPException) as error:
            clips(audio, "audio/mp4")
        assert error.value.status_code == 422 and "three minutes" in error.value.detail
    else:
        parts = clips(audio, "audio/mp4")
        assert len(parts) == 7
        assert 179 <= sum(len(part) - 44 for part in parts) / 32000 <= 180


def test_supported_languages_and_ambiguity(monkeypatch):
    import asyncio
    from services.gateway import languages
    from services.director.performance import language
    monkeypatch.setattr(languages, "remaining_requests", lambda: 100)
    submit = AsyncMock(return_value={"language_code": "xx-IN", "script_code": "Latn"})
    monkeypatch.setattr(tools, "submit", submit)
    samples = ["Main office", "आप कैसे हैं", "ভালো আছি", "வணக்கம் நண்பா", "మీరు ఎలా",
               "તમે કેમ", "ನೀವು ಹೇಗಿದ್ದೀರಿ", "സുഖം ആണോ", "तुम्ही कसे आहात", "ਤੁਸੀਂ ਕਿਵੇਂ", "ଆପଣ କେମିତି"]
    cases = list(zip(samples, policy.LANGUAGES)) + [("Vanakkam! Naan nalla irukken. Welcome aboard!", "ta-IN"), ("Nomoshkar kemon acho? Come sit here.", "bn-IN"),
        ("Hi Dev", "bn-IN"), ("Naan", "ta-IN"), ("Kemon acho naan irukken", "ta-IN"),
        ("Vanakkam naan irukken", "xx-IN")]
    blocks = [dict(text=text, speaker="Dev", language_hint=code, hindi_phrases=[]) for text, code in cases]
    body = dict(blocks=blocks)
    asyncio.run(languages.enrich(body, AsyncMock(is_disconnected=AsyncMock(return_value=False))))
    for block, (text, code) in zip(blocks[:13], cases):
        assert block["text"] == text and block.get("language_hint", language(text)) == code
    assert all("language_hint" not in block for block in blocks[13:])
    assert body["language_fallback"]
