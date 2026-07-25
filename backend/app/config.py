from typing import Literal

from pydantic import AnyHttpUrl, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    llm_api_key: SecretStr | None = None
    llm_provider: str = Field(
        default="deepseek", pattern=r"^[a-z0-9][a-z0-9_-]{0,31}$"
    )
    llm_api_style: Literal["responses", "chat_completions"] = "chat_completions"
    llm_base_url: AnyHttpUrl = "https://api.deepseek.com"
    llm_model: str = "deepseek-v4-flash"
    llm_reasoning_effort: Literal[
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
