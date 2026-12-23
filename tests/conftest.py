from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolate_local_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep tests from reading real votes, writing the real token cache, or calling Gemini."""
    monkeypatch.setattr("application.feedback_bias_service._FEEDBACK_PATH", tmp_path / "no-feedback.json")
    monkeypatch.setattr("application.resume_profile_builder._CACHE_PATH", tmp_path / "tertiary_cache.json")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
