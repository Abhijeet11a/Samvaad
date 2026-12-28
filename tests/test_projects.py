from time import monotonic
from uuid import uuid4
from services.sessions import Scope
import pytest
from fastapi.testclient import TestClient
from services.projects import main
from services.director.script import split_script
from services.policy import VOICES, LANGUAGES


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("SAMVAAD_SERVICE_TOKEN", "fixture")
    scope = Scope(uuid4(), monotonic() + 60)
    with TestClient(main.app, headers=scope.headers()) as client:
        yield client
        assert client.post("/discard").status_code == 200


def scene(text, **extra):
    return dict(text=text, blocks=[b.model_dump() for b in split_script(text)],
                mode="local", title="Scene", **extra)


def test_landing_sample_cast_and_cues(client):
    from pathlib import Path
    from services.quota import word_count

    source = Path(__file__).parents[1] / "apps/web/src/Landing.tsx"
    text = source.read_text(encoding="utf8").split("const sample = `", 1)[1].split("`", 1)[0]
    project = client.post("/projects", json=scene(text, automatic=True)).json()
    assert {actor["name"] for actor in project["characters"]} == {"Narrator", "Aarav", "Maa"}
    assert len({actor["voice"] for actor in project["characters"]}) == 3
    lines = project["lines"]
    assert len(lines) == 10 and lines[2]["sound"] == "LAUGH"
    assert lines[4]["loudness"] < 1 and "…" in lines[6]["spoken"]
    assert all("[" not in line["spoken"] for line in lines)
    assert 90 <= sum(word_count(line["spoken"]) for line in lines) <= 120


def test_automatic_performance_preserves_authored_words(client):
    text = ('Mira: [Softly] Hmm… tum kahan ho? [Pause] The train is here.\n'
            'Kabir: [Angrily] Uh… wait!\nMira: [Laughs] Sure.\n'
            'Mira: [Whispering] Say “[Softly]” out loud.\n“Right?”')
    project = client.post("/projects", json=scene(text, automatic=True)).json()
    assert project["text"] == text
    a, b, c, d, e = project["lines"]
    assert a["spoken"] == "Hmm… tum kahan ho? … The train is here."
    assert a["loudness"] < 1 and a["pace"] < 1
    assert b["emotion"] == "angry" and b["spoken"] == "Uh… wait!"
    assert c["sound"] == "LAUGH" and c["spoken"] == "Sure."
    assert d["emotion"] == "whisper" and d["spoken"] == "Say “Softly” out loud."
    assert e["character"] and a["character"] == c["character"]
    assert "_enhi_" in project["characters"][0]["voice"] and c["language"] == "en-IN"


def test_native_languages_and_standalone_cue(client):
    text = "[Whispering]\nMira: வணக்கம்\nDev: নমস্কার\nMira: धन्यवाद"
    project = client.post("/projects", json=scene(text, automatic=True)).json()
    a, b, c = project["lines"]
    assert a["spoken"] == "வணக்கம்" and a["emotion"] == "whisper"
    assert [p["language"] for p in project["characters"]] == ["ta-IN", "bn-IN"]
    assert a["character"] == c["character"] and c["language"] == "hi-IN"
    assert "".join(line["text"] for line in project["lines"]) == text


def test_alternate_for_normalized_performance_preserves_source(client):
    data = scene("[Softly] Mira: tum kahan ho? [Pause] I'm here.\nDev: Yes.", automatic=True)
    data["blocks"][0].update(language_hint="hi-IN", pronunciation="तुम कहाँ हो? … I'm here.")
    source = client.post("/projects", json=data).json()
    first = source["lines"][0]
    assert first["spoken"] == "तुम कहाँ हो? … I'm here."
    draft = client.post("/alternate", json=dict(project=source["id"], revision=1,
        lines=[dict(id=first["id"], text="Where are you? I'm here.", language="en-IN")])).json()
    assert draft["text"] == "Mira: Where are you? I'm here.\nDev: Yes."
    assert client.get("/projects/" + source["id"]).json() == source


def test_bilingual_cast(client):
    assert len(set(VOICES)) == 222 and len(LANGUAGES) == 11
    body = scene("Mira: नमस्ते।\nMira: Good morning.\nKabir: Hello!\n“Where?”")
    p = client.post("/projects", json=body).json()
    a, b, c, d = p["lines"]
    assert a["character"] == b["character"] != c["character"]
    assert a["spoken"] == "नमस्ते।" and b["language"] == "en-IN"
    assert d["character"] is None
    assert p["text"] == body["text"]
    copy = client.post("/projects", json=dict(body, id=p["id"], revision=1)).json()
    assert copy["characters"] == p["characters"]
    assert copy["lines"] == p["lines"]
    assert client.post("/projects/"+p["id"], json=p).status_code == 409


def test_many_cast_members_and_removal(client):
    p = client.post("/projects", json=scene("".join(f"Actor {chr(65+i)}: Hi\n" for i in range(16)))).json()
    assert len({c["voice"].split("_")[0] for c in p["characters"]}) == 16
    url = "/projects/"+p["id"]
    p["characters"].pop()
    assert client.post(url, json=p).status_code == 422
    p["lines"][-1]["character"] = None
    p["lines"][0]["emotion"] = "happy"
    assert client.post(url, json=p).status_code == 200
    saved = client.get(url).json()
    assert saved["lines"][0]["emotion"] == "happy"
    saved["lines"][0]["text"] = "changed"
    assert client.post(url, json=saved).status_code == 422
    assert client.get(url, headers={"x-service-token":"wrong"}).status_code == 403



def test_reanalysis_resolves_ambiguity_but_keeps_manual_choices(client):
    data = scene('“Are you here?”')
    project = client.post("/projects", json=data).json()
    data.update(id=project["id"], revision=1)
    data["blocks"][0].update(speaker="Mira", direction="happy: reunion")
    updated = client.post("/projects", json=data).json()
    line = updated["lines"][0]
    assert line["character"] == updated["characters"][0]["id"]
    assert line["emotion"] == "happy"
    line.update(emotion="fear", direction="Quiet, then surprised")
    assert client.post("/projects/" + project["id"], json=updated).status_code == 200
    data.update(revision=3)
    again = client.post("/projects", json=data).json()["lines"][0]
    assert again["emotion"] == "fear" and again["direction"] == "Quiet, then surprised"


def test_reanalysis_invalidates_stale_pronunciation_only(client):
    data = scene("Mira: [Softly] tum kahan ho? Call me.")
    project = client.post("/projects", json=data).json()
    before = project["lines"][0]
    before["selected"] = "take"
    saved = client.post("/projects/" + project["id"], json=project).json()
    data.update(id=project["id"], revision=saved["revision"], mode="sarvam")
    data["blocks"][0].update(pronunciation="तुम कहाँ हो? Call me.", language_hint="hi-IN")
    updated = client.post("/projects", json=data).json()
    line = updated["lines"][0]
    assert (line["id"], line["character"], line["text"]) == (before["id"], before["character"], before["text"])
    assert line["spoken"] == "तुम कहाँ हो? Call me." and line["selected"] is None
    assert updated["characters"] == project["characters"]


def test_alternate_isolated_cast_and_revision(client):
    source = client.post("/projects", json=scene("Mira: Mira!\nKai: Hello.")).json()
    a, b = source["lines"]
    body = dict(project=source["id"], revision=1,
                lines=[dict(id=a["id"], text="मीरा!", language="hi-IN")])
    draft = client.post("/alternate", json=body).json()
    assert draft["id"] != source["id"]
    assert draft["text"] == "Mira: मीरा!\nKai: Hello."
    assert draft["characters"] == source["characters"]
    assert draft["lines"][0]["language"] == "hi-IN"
    assert draft["lines"][0]["character"] == a["character"]
    assert draft["lines"][1] == b
    assert client.get("/projects/" + source["id"]).json() == source
    assert client.post("/alternate", json=dict(body, revision=0)).status_code == 409
    assert client.post("/alternate", json=dict(body, lines=body["lines"]*2)).status_code == 422


def test_contextual_cast_and_particles(client):
    text = "Aarav: Hi, Riya! Chai hi toh hai.\nRiya: Hi Aarav.\nAARAV: ठीक है।"
    data = scene(text, automatic=True)
    data["blocks"][1]["voice_type"] = "female"
    data["blocks"][2]["voice_type"] = "male"
    result = client.post("/projects", json=data).json()
    assert result["text"] == text
    assert [c["voice"].split("_")[0] for c in result["characters"]] == ["shubh", "ishita"]
    assert result["lines"][0]["spoken"] == "Hi, Riya! Chai ही toh hai."
    assert result["lines"][1]["spoken"] == "Hi Aarav."


def test_ambiguous_cast_and_english(client):
    data = scene("Sam: Say hi to him.\nSam: Hi there!", automatic=True)
    for block, hint in zip(data["blocks"], ("male", "female")):
        block["voice_type"] = hint
    result = client.post("/projects", json=data).json()
    assert result["characters"][0]["voice"] == main.cast("Sam", "en-IN", []).voice
    assert result["lines"][0]["spoken"] == "Say hi to him."
    assert main.particles("Hi, just tum hi", [1]) == "Hi, just tum ही"


def test_brief_hesitation():
    from services.voice.worker import segments
    job = dict(text="Hmmmm... chai", emotion="neutral", sound="none")
    assert list(segments(job)) == ["Hm, chai"]
    assert job["text"] == "Hmmmm... chai"


@pytest.mark.parametrize("cue", ["Whispers", "whisper", "WHISPERING", "WhisPers", "wispers", "whispring",
                                  "in a soft whisper", "whispers very nervously"])
def test_whisper_variants(client, cue):
    source = f"Riya: [{cue}] Haan, yaad hai."
    data = scene(source, automatic=True)
    data["blocks"][0]["direction"] = "angry: An inconsistent suggestion."
    line = client.post("/projects", json=data).json()["lines"][0]
    assert line["text"] == source and line["spoken"] == "Haan, yaad hai."
    assert line["emotion"] == "whisper" and line["loudness"] < 1 and line["pace"] < 1


def test_cue_composition_and_literal_text(client):
    source = ('[Whispers]\nRiya: [Nervously] Haan, [long pause] yaad hai. [Laughs] Really?\n'
              'Dev: [Angrily and slowly] Wait[Softly] here.\n'
              'Riya: [distant station bell] Read [A12] and[thunder] say "[Whispers]".\n'
              'Dev: [with a trembling voice] Hello.')
    data = scene(source, automatic=True)
    data["blocks"][-1]["direction"] = "fear: Unsteady reply."
    a, b, c, d = client.post("/projects", json=data).json()["lines"]
    assert a["spoken"] == "Haan, … yaad hai. Really?"
    assert a["emotion"] == "whisper" and a["sound"] == "LAUGH"
    assert b["spoken"] == "Wait here." and b["emotion"] == "angry" and b["pace"] < 1
    assert c["spoken"] == 'Read A12 and say "Whispers".'
    assert c["emotion"] == "neutral" and c["sound"] == "none" and "station bell" in c["direction"]
    assert d["emotion"] == "fear" and d["spoken"] == "Hello."


@pytest.mark.parametrize("raw", ["[Whispers", "[[Whispers]]", "[<script>]", "<whisper>", "[ ]"])
def test_malformed_markup_still_reaches_safety_guard(raw):
    from services.director.performance import speech
    spoken, _ = speech("Dev: " + raw + " Hello.", "Dev")
    assert any(character in spoken for character in "<>[]")


def test_delivery_before_colon_keeps_cast_and_spoken_text(client):
    source = ("Arushi [Nervously]: Are you sure?\nKabir [Reassuring]: Yes.\n"
              "Arushi (Whispering): Sach batao, tumhe lagta hai hum kar payenge?\n"
              "Kabir: (Warmly) Haan, bilkul.\nArushi [Laughing softly]: Really?\n"
              "Kabir: [Excitedly] Listen: it works!\nArushi [Softly]: All right.\n"
              "Kabir [Confidently]: Let's begin.")
    project = client.post("/projects", json=scene(source, automatic=True)).json()
    actors = {c["name"]: c["id"] for c in project["characters"]}
    assert set(actors) == {"Arushi", "Kabir"}
    assert len({c["voice"] for c in project["characters"]}) == 2
    lines = project["lines"]
    assert [line["character"] for line in lines] == [actors["Arushi"], actors["Kabir"]] * 4
    assert "".join(line["text"] for line in lines) == source
    assert [line["spoken"] for line in lines] == [
        "Are you sure?", "Yes.", "Sach batao, tumhe lagta hai hum kar payenge?",
        "Haan, bilkul.", "Really?", "Listen: it works!", "All right.", "Let's begin."]
    assert lines[2]["emotion"] == "whisper"
    assert lines[4]["sound"] == "LAUGH" and lines[4]["loudness"] < 1
    assert lines[5]["emotion"] == "happy"


def test_roman_hint_preserves_manual_language_and_voice(client):
    data = scene("Dev: Nomoshkar kemon acho? Come sit here.")
    project = client.post("/projects", json=data).json()
    actor = project["characters"][0]
    project["lines"][0]["language"] = "ta-IN"
    saved = client.post("/projects/" + project["id"], json=project).json()
    data.update(id=project["id"], revision=saved["revision"], mode="sarvam")
    data["blocks"][0]["language_hint"] = "bn-IN"
    updated = client.post("/projects", json=data).json()
    assert updated["lines"][0]["language"] == "ta-IN"
    assert updated["characters"][0]["voice"] == actor["voice"]
