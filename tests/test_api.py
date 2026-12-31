import hashlib
import io

import fitz
import pytest
from docx import Document


def _fake_process_capture(monkeypatch, app_module, calls):
    async def fake_process_tts(task_id, text, voice, cache_file):
        calls.append({"task_id": task_id, "text": text, "voice": voice, "cache_file": cache_file})

    monkeypatch.setattr(app_module, "process_tts", fake_process_tts)


def test_index_serves_frontend(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "<html" in response.text.lower()


def test_voices_endpoint_maps_fields(client, monkeypatch):
    import edge_tts

    async def fake_list_voices():
        return [
            {
                "ShortName": "en-US-AriaNeural",
                "Locale": "en-US",
                "Gender": "Female",
                "FriendlyName": "Microsoft Aria Online (Natural)",
            }
        ]

    monkeypatch.setattr(edge_tts, "list_voices", fake_list_voices)
    response = client.get("/v1/voices")
    assert response.status_code == 200
    assert response.json() == {
        "voices": [
            {
                "name": "en-US-AriaNeural",
                "locale": "en-US",
                "gender": "Female",
                "description": "Microsoft Aria Online (Natural)",
            }
        ]
    }


def test_json_request_queues_synthesis(client, app_module, monkeypatch):
    calls = []
    _fake_process_capture(monkeypatch, app_module, calls)

    response = client.post(
        "/v1/tts",
        json={"text": "Hello from Local TTS", "voice": "en-US-AriaNeural"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "queued"
    task_id = body["task_id"]
    assert task_id in app_module.tasks
    assert calls[0]["text"] == "Hello from Local TTS"
    assert calls[0]["voice"] == "en-US-AriaNeural"


def test_cache_hit_returns_done_and_serves_file(client, app_module, monkeypatch):
    calls = []
    _fake_process_capture(monkeypatch, app_module, calls)
    text = "Cached text"
    voice = "en-US-AriaNeural"
    cache_key = hashlib.sha256(f"{voice}:{text}".encode()).hexdigest()
    cached = app_module.CACHE_DIR / f"{cache_key}.mp3"
    cached.write_bytes(b"fake-mp3-bytes")

    response = client.post("/v1/tts", json={"text": text, "voice": voice})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "done"
    assert calls == []

    file_response = client.get(f"/v1/tts/file/{body['task_id']}")
    assert file_response.status_code == 200
    assert file_response.content == b"fake-mp3-bytes"
    assert file_response.headers["content-type"] == "audio/mpeg"
    assert "output.mp3" in file_response.headers["content-disposition"]


def test_multipart_txt_upload_extracts_text(client, app_module, monkeypatch):
    calls = []
    _fake_process_capture(monkeypatch, app_module, calls)

    response = client.post(
        "/v1/tts",
        data={"voice": "en-GB-SoniaNeural"},
        files={"file": ("notes.txt", b"Plain text upload", "text/plain")},
    )
    assert response.status_code == 200
    assert calls[0]["text"] == "Plain text upload"
    assert calls[0]["voice"] == "en-GB-SoniaNeural"


def test_docx_upload_extracts_paragraphs(client, app_module, monkeypatch):
    calls = []
    _fake_process_capture(monkeypatch, app_module, calls)
    document = Document()
    document.add_paragraph("First paragraph")
    document.add_paragraph("Second paragraph")
    buffer = io.BytesIO()
    document.save(buffer)

    response = client.post(
        "/v1/tts",
        files={
            "file": (
                "story.docx",
                buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert response.status_code == 200
    assert calls[0]["text"] == "First paragraph\nSecond paragraph"


def test_pdf_upload_extracts_text(client, app_module, monkeypatch):
    calls = []
    _fake_process_capture(monkeypatch, app_module, calls)
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "Hello from PDF")
    raw = pdf.tobytes()

    response = client.post(
        "/v1/tts",
        files={"file": ("paper.pdf", raw, "application/pdf")},
    )
    assert response.status_code == 200
    assert "Hello from PDF" in calls[0]["text"]


def test_doc_upload_uses_antiword(client, app_module, monkeypatch):
    calls = []
    _fake_process_capture(monkeypatch, app_module, calls)
    monkeypatch.setattr(app_module, "has_antiword", lambda: True)
    invoked = []

    class FakeProc:
        returncode = 0

        async def communicate(self):
            return b"Legacy doc text", b""

    async def fake_exec(*args, **kwargs):
        invoked.append(args)
        return FakeProc()

    monkeypatch.setattr(app_module, "create_subprocess_exec", fake_exec)

    response = client.post(
        "/v1/tts",
        files={"file": ("old.doc", b"binary", "application/msword")},
    )
    assert response.status_code == 200
    assert invoked[0][0] == "antiword"
    assert calls[0]["text"] == "Legacy doc text"


def test_doc_upload_reports_antiword_failure(client, app_module, monkeypatch):
    monkeypatch.setattr(app_module, "has_antiword", lambda: True)

    class FakeProc:
        returncode = 1

        async def communicate(self):
            return b"", b"not a valid doc"

    async def fake_exec(*args, **kwargs):
        return FakeProc()

    monkeypatch.setattr(app_module, "create_subprocess_exec", fake_exec)

    response = client.post(
        "/v1/tts",
        files={"file": ("broken.doc", b"binary", "application/msword")},
    )
    assert response.status_code == 400
    assert "Failed to parse .doc" in response.json()["detail"]


def test_unsupported_file_type_returns_400(client):
    response = client.post(
        "/v1/tts",
        files={"file": ("image.png", b"not audio", "image/png")},
    )
    assert response.status_code == 400
    assert "Unsupported file type" in response.json()["detail"]


def test_formats_endpoint_reflects_antiword_availability(client, app_module, monkeypatch):
    monkeypatch.setattr(app_module, "has_antiword", lambda: True)
    response = client.get("/v1/formats")
    assert response.status_code == 200
    assert response.json() == {"extensions": ["pdf", "docx", "txt", "doc"]}

    monkeypatch.setattr(app_module, "has_antiword", lambda: False)
    response = client.get("/v1/formats")
    assert response.status_code == 200
    assert response.json() == {"extensions": ["pdf", "docx", "txt"]}


def test_doc_upload_without_antiword_returns_helpful_400(client, app_module, monkeypatch):
    app_module.tasks.clear()
    monkeypatch.setattr(app_module, "has_antiword", lambda: False)
    response = client.post(
        "/v1/tts",
        files={"file": ("old.doc", b"binary", "application/msword")},
    )
    assert response.status_code == 400
    assert "antiword" in response.json()["detail"]


def test_unknown_task_returns_404(client):
    assert client.get("/v1/tts/status/does-not-exist").status_code == 404
    assert client.get("/v1/tts/file/does-not-exist").status_code == 404


def test_file_not_ready_returns_400(client, app_module):
    app_module.tasks["pending"] = {"status": "synthesizing", "progress": 40}
    response = client.get("/v1/tts/file/pending")
    assert response.status_code == 400
    assert "not completed" in response.json()["detail"].lower()


def test_done_task_with_missing_file_returns_404(client, app_module):
    app_module.tasks["gone"] = {
        "status": "done",
        "progress": 100,
        "file": str(app_module.CACHE_DIR / "missing.mp3"),
    }
    response = client.get("/v1/tts/file/gone")
    assert response.status_code == 404


def test_analytics_injected_when_configured(client, app_module, monkeypatch):
    monkeypatch.setattr(app_module, "ANALYTICS_URL", "https://umami.example.com")
    monkeypatch.setattr(app_module, "ANALYTICS_WEBSITE_ID", "site-123")
    response = client.get("/")
    assert response.status_code == 200
    assert 'src="https://umami.example.com/script.js"' in response.text
    assert 'data-website-id="site-123"' in response.text


def test_oversized_request_body_returns_413(client, app_module, monkeypatch):
    monkeypatch.setattr(app_module, "MAX_UPLOAD_MB", 1)
    response = client.post("/v1/tts", json={"text": "x" * (1024 * 1024)})
    assert response.status_code == 413
    assert "limit" in response.json()["detail"].lower()


def test_rate_limit_returns_429_with_retry_after(client, app_module, monkeypatch):
    calls = []
    _fake_process_capture(monkeypatch, app_module, calls)
    monkeypatch.setattr(app_module, "RATE_LIMIT_PER_MINUTE", 2)

    for _ in range(2):
        response = client.post("/v1/tts", json={"text": "hello"})
        assert response.status_code == 200

    response = client.post("/v1/tts", json={"text": "hello again"})
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) >= 1
    assert "rate limit" in response.json()["detail"].lower()


def test_rate_limit_disabled_by_default(client, app_module, monkeypatch):
    calls = []
    _fake_process_capture(monkeypatch, app_module, calls)
    monkeypatch.setattr(app_module, "RATE_LIMIT_PER_MINUTE", 0)

    for i in range(5):
        response = client.post("/v1/tts", json={"text": f"hello {i}"})
        assert response.status_code == 200


def test_rate_limit_uses_proxy_headers_when_trusted(client, app_module, monkeypatch):
    calls = []
    _fake_process_capture(monkeypatch, app_module, calls)
    monkeypatch.setattr(app_module, "RATE_LIMIT_PER_MINUTE", 1)
    monkeypatch.setattr(app_module, "TRUST_PROXY_HEADERS", True)

    first = client.post(
        "/v1/tts", json={"text": "hello"}, headers={"CF-Connecting-IP": "203.0.113.1"}
    )
    second = client.post(
        "/v1/tts", json={"text": "hello"}, headers={"CF-Connecting-IP": "203.0.113.2"}
    )
    assert first.status_code == 200
    assert second.status_code == 200

    blocked = client.post(
        "/v1/tts", json={"text": "hello"}, headers={"CF-Connecting-IP": "203.0.113.1"}
    )
    assert blocked.status_code == 429


def test_api_token_required_when_configured(client, app_module, monkeypatch):
    calls = []
    _fake_process_capture(monkeypatch, app_module, calls)
    monkeypatch.setattr(app_module, "API_TOKEN", "secret-token")

    assert client.post("/v1/tts", json={"text": "hello"}).status_code == 401
    assert client.get("/v1/voices").status_code == 401
    assert client.get("/v1/tts/status/missing").status_code == 401

    bearer = client.post(
        "/v1/tts",
        json={"text": "hello"},
        headers={"Authorization": "Bearer secret-token"},
    )
    assert bearer.status_code == 200

    api_key = client.post(
        "/v1/tts",
        json={"text": "hello"},
        headers={"X-API-Key": "secret-token"},
    )
    assert api_key.status_code == 200

    wrong = client.post(
        "/v1/tts",
        json={"text": "hello"},
        headers={"Authorization": "Bearer wrong-token"},
    )
    assert wrong.status_code == 401

    assert client.get("/").status_code == 200
