from app.config import Settings


def test_live_mode_defaults_off(monkeypatch):
    monkeypatch.delenv("KEEPERHUB_LIVE_ENABLED", raising=False)
    settings = Settings(_env_file=None)

    assert settings.keeperhub_live_enabled is False
    assert str(settings.keeperhub_direct_api_url).rstrip("/") == "https://app.keeperhub.com/api"
    assert settings.default_chain_id == 11155111
    assert settings.demo_token_symbol == "ETH"
    assert settings.llm_provider == "deepseek"
    assert settings.llm_api_style == "chat_completions"
    assert str(settings.llm_base_url).rstrip("/") == "https://api.deepseek.com"
    assert settings.llm_model == "deepseek-v4-flash"
    assert settings.llm_reasoning_effort == "low"
