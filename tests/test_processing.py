import asyncio
from pathlib import Path

import edge_tts


def _make_fake_communicate(calls, payload=b"chunk-audio", fail=False):
    class FakeCommunicate:
        def __init__(self, text, voice):
            self.text = text
            self.voice = voice
            calls.append((text, voice))

        async def save(self, path):
            if fail:
                raise RuntimeError("tts service unavailable")
            Path(path).write_bytes(payload)

    return FakeCommunicate


def test_process_tts_splits_chunks_and_writes_cache(app_module, monkeypatch):
    calls = []
    monkeypatch.setattr(edge_tts, "Communicate", _make_fake_communicate(calls))
    monkeypatch.setattr(app_module, "CHUNK_SIZE", 3)
    monkeypatch.setattr(app_module, "MAX_CONCURRENT", 2)
    cache_file = app_module.CACHE_DIR / "result.mp3"

    asyncio.run(
        app_module.process_tts(
            "task-1", "one two three four five six seven", "en-US-AriaNeural", cache_file
        )
    )

    assert sorted(text for text, _ in calls) == sorted(
        ["one two three", "four five six", "seven"]
    )
    assert all(voice == "en-US-AriaNeural" for _, voice in calls)
    assert cache_file.read_bytes() == b"chunk-audio" * 3
    status = app_module.tasks["task-1"]
    assert status["status"] == "done"
    assert status["progress"] == 100
    assert status["file"] == str(cache_file)
    assert not cache_file.with_suffix(".mp3.tmp").exists()


def test_process_tts_empty_text_uses_single_empty_chunk(app_module, monkeypatch):
    calls = []
    monkeypatch.setattr(edge_tts, "Communicate", _make_fake_communicate(calls, payload=b"x"))
    cache_file = app_module.CACHE_DIR / "empty.mp3"

    asyncio.run(app_module.process_tts("task-2", "   ", "en-US-AriaNeural", cache_file))

    assert [text for text, _ in calls] == [""]
    assert cache_file.read_bytes() == b"x"
    assert app_module.tasks["task-2"]["status"] == "done"


def test_process_tts_records_error_and_cleans_temp_file(app_module, monkeypatch):
    calls = []
    monkeypatch.setattr(
        edge_tts, "Communicate", _make_fake_communicate(calls, fail=True)
    )
    cache_file = app_module.CACHE_DIR / "failed.mp3"

    asyncio.run(app_module.process_tts("task-3", "hello", "en-US-AriaNeural", cache_file))

    status = app_module.tasks["task-3"]
    assert status["status"] == "error"
    assert "tts service unavailable" in status["error"]
    assert not cache_file.exists()
    assert not cache_file.with_suffix(".mp3.tmp").exists()
