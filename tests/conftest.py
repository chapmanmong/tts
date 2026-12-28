import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def app_module(tmp_path, monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module, "CACHE_DIR", tmp_path)
    app_module.tasks.clear()
    app_module.rate_limiter._entries.clear()
    yield app_module
    app_module.tasks.clear()
    app_module.rate_limiter._entries.clear()


@pytest.fixture
def client(app_module):
    return TestClient(app_module.app)
