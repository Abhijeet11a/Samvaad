"""Exercise the HTTP boundary without DNS, credentials or real messages."""
import json

import httpx
import pytest

from services import brevo, email_auth


@pytest.fixture
def sender(monkeypatch):
    monkeypatch.setenv("PUBLIC_ORIGIN", "https://studio.example")
    monkeypatch.setenv("BREVO_API_KEY", "synthetic")
    monkeypatch.setenv("BREVO_SENDER_EMAIL", "accounts@example.com")
    monkeypatch.setenv("EMAIL_AUTH", "enabled")
    return brevo.configured_sender()


@pytest.mark.parametrize("setting", ["EMAIL_AUTH", "BREVO_API_KEY", "BREVO_SENDER_EMAIL", "PUBLIC_ORIGIN"])
def test_missing_setting_disables_sender(sender, monkeypatch, setting):
    monkeypatch.delenv(setting)
    assert brevo.configured_sender() is None


@pytest.mark.parametrize("purpose", ["verify-email", "reset-password"])
def test_message(sender, monkeypatch, purpose):
    code = "x" * 43
    nonce = "n" * 43
    page = "https://studio.example/" + purpose
    requests = []

    def send(client, request, **kwargs):
        requests.append(request)
        assert request.method == "POST" and str(request.url) == brevo.ENDPOINT
        assert not client.follow_redirects and request.headers["api-key"] == "synthetic"
        body = json.loads(request.content)
        assert body["sender"] == {"name": "Samvaad", "email": "accounts@example.com"}
        assert body["to"] == [{"email": "test@example.com"}]
        for part in ("textContent", "htmlContent"):
            text = body[part]
            assert page in text and code in text and "synthetic" not in text
            assert "#" + code not in text and page + "#" + nonce in text and "<img" not in text
        assert f'href="{page}#{nonce}"' in body["htmlContent"]
        return httpx.Response(201, json={"messageId": "accepted"})

    monkeypatch.setattr(httpx.Client, "send", send)
    sender.send("test@example.com", purpose, page + "#" + nonce, code)
    assert len(requests) == 1
    with pytest.raises(ValueError):
        sender.send("test@example.com", purpose, "https://other.example/" + purpose + "#" + nonce, code)


@pytest.mark.parametrize("status", [201, 302, 400, 401, 429, 500, None])
def test_failure_is_private_and_bounded(sender, monkeypatch, caplog, status):
    calls = []

    def fail(client, request, **kwargs):
        calls.append(1)
        if not status:
            raise httpx.ReadTimeout("private-content")
        return httpx.Response(status, json={"error": "private-content"})

    monkeypatch.setattr(httpx.Client, "send", fail)
    email_auth.deliver(sender, "test@example.com", "reset-password",
                       "https://studio.example/reset-password#" + "z" * 43, "c" * 43)
    assert calls == [1]
    assert "could not be sent" in caplog.text
    for private in ("private-content", "test@example.com", "synthetic", "z" * 43):
        assert private not in caplog.text
