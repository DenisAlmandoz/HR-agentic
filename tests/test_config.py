from backend.core.config import Settings


def test_settings_environment(monkeypatch) -> None:
    monkeypatch.setenv("HR_ENVIRONMENT", "test")
    monkeypatch.setenv("HR_LLM_TEMPERATURE", "0.2")
    settings = Settings()
    assert settings.environment.value == "test"
    assert settings.llm_temperature == 0.2


def test_settings_api_keys() -> None:
    settings = Settings(
        api_keys={"key": {"role": "hr_admin", "tenant": "acme"}},
        cors_origins=["http://localhost:3000", "http://localhost:5173"],
    )
    assert settings.api_keys["key"]["role"] == "hr_admin"
    assert len(settings.cors_origins) == 2
