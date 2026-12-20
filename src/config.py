"""Runtime configuration loaded from environment variables."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings. Solana is the default chain."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    app_env: str = Field(default="development", alias="APP_ENV")
    app_host: str = Field(default="0.0.0.0", alias="APP_HOST")
    app_port: int = Field(default=8000, alias="APP_PORT")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    default_chain: str = "solana"
    solana_network: str = Field(default="devnet", alias="SOLANA_NETWORK")
    solana_rpc_url: str = Field(
        default="https://api.devnet.solana.com",
        alias="SOLANA_RPC_URL",
    )
    solana_timeout_seconds: float = Field(default=10.0, alias="SOLANA_TIMEOUT_SECONDS")
    solana_commitment: str = Field(default="confirmed", alias="SOLANA_COMMITMENT")

    exocoin_mint: str = Field(default="", alias="EXOCOIN_MINT")
    exocoin_symbol: str = Field(default="EXO", alias="EXOCOIN_SYMBOL")
    exocoin_decimals: int = Field(default=9, alias="EXOCOIN_DECIMALS")

    database_url: str = Field(default="", alias="DATABASE_URL")
    redis_url: str = Field(default="", alias="REDIS_URL")

    @property
    def exocoin_configured(self) -> bool:
        return bool(self.exocoin_mint.strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
