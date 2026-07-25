from typing import Literal

from pydantic import AnyHttpUrl, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openai_api_key: SecretStr | None = None
    openai_model: str = "gpt-5.6-sol"
    openai_reasoning_effort: Literal[
        "none", "low", "medium", "high", "xhigh", "max"
    ] = "low"
    keeperhub_api_key: SecretStr | None = None
    keeperhub_mcp_url: AnyHttpUrl = "https://app.keeperhub.com/mcp"
    keeperhub_direct_api_url: AnyHttpUrl = "https://app.keeperhub.com/api"
    keeperhub_live_enabled: bool = False
    default_chain_id: int = 11155111
    demo_token_symbol: str = "ETH"
    demo_recipient_address: str | None = None
    database_url: str = "sqlite:///./vaultmind.db"
    keeperhub_poll_timeout_seconds: float = 30.0
    environment: Literal["development", "production"] = "development"
    frontend_origin: AnyHttpUrl | None = "http://localhost:5173"
