import pytest
from fastapi.testclient import TestClient
from services.projects import main
from services.director.script import split_script
from services.policy import VOICES, LANGUAGES


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "PRIVATE", tmp_path)
    monkeypatch.setenv("SAMVAAD_SERVICE_TOKEN", "fixture")
    return TestClient(main.app, headers={"x-service-token": "fixture"})


def scene(text, **extra):
    return dict(text=text, blocks=[b.model_dump() for b in split_script(text)],
                mode="local", title="Scene", **extra)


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
