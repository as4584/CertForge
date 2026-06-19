from certforge.app.config import get_settings


def test_vector_backend_env(monkeypatch):
    monkeypatch.setenv("CERTFORGE_VECTOR_BACKEND", "sqlite")
    monkeypatch.setenv("CERTFORGE_EMBEDDING_MODEL", "custom-model")
    monkeypatch.setenv("CERTFORGE_QDRANT_URL", "http://localhost:9999")

    settings = get_settings()

    assert settings.vector_backend == "sqlite"
    assert settings.embedding_model == "custom-model"
    assert settings.qdrant_url == "http://localhost:9999"


def test_legacy_use_qdrant_env(monkeypatch):
    monkeypatch.delenv("CERTFORGE_VECTOR_BACKEND", raising=False)
    monkeypatch.setenv("CERTFORGE_USE_QDRANT", "0")

    assert get_settings().vector_backend == "sqlite"

