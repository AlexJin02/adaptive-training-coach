from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi.testclient import TestClient

from app.services import media, uploads


def _media_import_count(client: TestClient) -> int:
    response = client.get("/api/v1/data/backup")
    assert response.status_code == 200
    return len(response.json()["data"]["media_imports"])


def test_upload_limits_are_explicit() -> None:
    assert uploads.SCREENSHOT_MAX_BYTES == 10 * 1024 * 1024
    assert uploads.AUDIO_MAX_BYTES == 25 * 1024 * 1024
    assert uploads.RESTORE_MAX_BYTES == 25 * 1024 * 1024


def test_screenshot_rejects_oversize_before_persistence_or_provider(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(uploads, "SCREENSHOT_MAX_BYTES", 8)
    monkeypatch.setattr(
        media,
        "extract_image",
        lambda *_args, **_kwargs: pytest.fail("provider service must not be called"),
    )
    response = client.post(
        "/api/v1/ai/workouts/extract-image",
        data={"retain_raw": "true"},
        files={"image": ("run.png", b"\x89PNG\r\n\x1a\nX", "image/png")},
    )
    assert response.status_code == 413
    assert _media_import_count(client) == 0


def test_screenshot_rejects_spoofed_image_before_persistence_or_provider(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        media,
        "extract_image",
        lambda *_args, **_kwargs: pytest.fail("provider service must not be called"),
    )
    response = client.post(
        "/api/v1/ai/workouts/extract-image",
        data={"retain_raw": "true"},
        files={"image": ("not-an-image.png", b"arbitrary bytes", "image/png")},
    )
    assert response.status_code == 415
    assert _media_import_count(client) == 0


def test_audio_rejects_oversize_before_persistence_or_provider(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(uploads, "AUDIO_MAX_BYTES", 4)
    monkeypatch.setattr(
        media,
        "transcribe_audio",
        lambda *_args, **_kwargs: pytest.fail("provider service must not be called"),
    )
    response = client.post(
        "/api/v1/ai/workouts/transcribe",
        data={"retain_raw": "true"},
        files={"audio": ("note.webm", b"\x1aE\xdf\xa3X", "audio/webm")},
    )
    assert response.status_code == 413
    assert _media_import_count(client) == 0


def test_audio_rejects_spoofed_mime_before_persistence_or_provider(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        media,
        "transcribe_audio",
        lambda *_args, **_kwargs: pytest.fail("provider service must not be called"),
    )
    response = client.post(
        "/api/v1/ai/workouts/transcribe",
        data={"retain_raw": "true"},
        files={"audio": ("note.webm", b"arbitrary bytes", "audio/webm")},
    )
    assert response.status_code == 415
    assert _media_import_count(client) == 0


def test_restore_rejects_wrong_type_before_parsing(client: TestClient) -> None:
    response = client.post(
        "/api/v1/data/restore",
        files={"backup": ("backup.txt", b"{}", "text/plain")},
    )
    assert response.status_code == 415


def test_restore_rejects_oversize_before_parsing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(uploads, "RESTORE_MAX_BYTES", 8)
    response = client.post(
        "/api/v1/data/restore",
        files={
            "backup": (
                "backup.json",
                json.dumps({"schema_version": "1.0", "data": {}}),
                "application/json",
            )
        },
    )
    assert response.status_code == 413


@pytest.mark.parametrize("retain", [False, True])
def test_audio_preview_keeps_text_out_of_storage(client, monkeypatch, retain):
    monkeypatch.setattr(media, "transcribe_running_feedback", lambda *_: "private preview")
    response = client.post(
        "/api/v1/ai/running-feedback/transcribe",
        data={"retain_raw": str(retain)},
        files={"audio": ("run.webm", b"\x1aE\xdf\xa3audio", "audio/webm")},
    )
    assert response.json() == {"transcript": "private preview"}
    backup = client.get("/api/v1/data/backup")
    assert "private preview" not in backup.text
    assert len(backup.json()["data"]["media_imports"]) == int(retain)


def test_audio_permission_error_is_actionable(client, monkeypatch):
    def denied(*_args):
        raise PermissionError("private local path")

    monkeypatch.setattr(media, "transcribe_running_feedback", denied)
    response = client.post(
        "/api/v1/ai/running-feedback/transcribe",
        files={"audio": ("run.webm", b"\x1aE\xdf\xa3audio", "audio/webm")},
    )
    assert response.status_code == 503
    assert "private local path" not in response.text
    assert _media_import_count(client) == 0


def test_slow_transcription_does_not_block_health(client, monkeypatch):
    started, finish = Event(), Event()

    def slow_transcription(*_args):
        started.set()
        assert finish.wait(5)
        return "preview"

    monkeypatch.setattr(media, "transcribe_running_feedback", slow_transcription)
    with ThreadPoolExecutor(max_workers=2) as pool:
        request = pool.submit(
            client.post,
            "/api/v1/ai/running-feedback/transcribe",
            files={"audio": ("run.webm", b"\x1aE\xdf\xa3audio", "audio/webm")},
        )
        try:
            assert started.wait(2)
            health = pool.submit(client.get, "/api/v1/health")
            assert health.result(timeout=2).status_code == 200
        finally:
            finish.set()
        assert request.result().json() == {"transcript": "preview"}
