from app.config import Settings


def test_live_mode_defaults_off(monkeypatch):
    monkeypatch.delenv("KEEPERHUB_LIVE_ENABLED", raising=False)
    settings = Settings(_env_file=None)

    assert settings.keeperhub_live_enabled is False
    assert str(settings.keeperhub_direct_api_url).rstrip("/") == "https://app.keeperhub.com/api"
    assert settings.default_chain_id == 11155111
    assert settings.demo_token_symbol == "ETH"
    assert settings.openai_model == "gpt-5.6-sol"
    assert settings.openai_reasoning_effort == "low"
