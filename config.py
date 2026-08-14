from __future__ import annotations

import hashlib

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict  # type: ignore
from typing import Dict, Optional


class TelegramBotSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    BOT_NAME_REGISTRY: Dict[str, str] = Field(
        default_factory=lambda: {
            "noreply": "NOPOREPLY_BOT_TOKEN",
            "customer_service": "CUSTOMER_SERVICE_BOT_TOKEN",
            "announcement": "ANNOUNCEMENT_BOT_TOKEN",
            "global": "GLOBAL_BOT_TOKEN",
            "moderator": "MODERATOR_BOT_TOKEN",
            "advert": "ADVERT_BOT_TOKEN",
            "review": "REVIEW_BOT_TOKEN",
            "community_management": "COMMUNITY_MANAGEMENT_BOT_TOKEN",
            "admin": "ADMIN_BOT_TOKEN",
            "link": "LINK_BOT_TOKEN",
        }
    )

    NOPOREPLY_BOT_TOKEN: Optional[str] = None
    CUSTOMER_SERVICE_BOT_TOKEN: Optional[str] = None
    ANNOUNCEMENT_BOT_TOKEN: Optional[str] = None
    GLOBAL_BOT_TOKEN: Optional[str] = None
    MODERATOR_BOT_TOKEN: Optional[str] = None
    ADVERT_BOT_TOKEN: Optional[str] = None
    REVIEW_BOT_TOKEN: Optional[str] = None
    COMMUNITY_MANAGEMENT_BOT_TOKEN: Optional[str] = None
    ADMIN_BOT_TOKEN: Optional[str] = None
    LINK_BOT_TOKEN: Optional[str] = None

    TELEGRAM_WEBHOOK_SECRET: Optional[str] = None
    TELEGRAM_WEBHOOK_URL_PREFIX: Optional[str] = None

    def get_token(self, bot_name: str) -> Optional[str]:
        env_var = self.BOT_NAME_REGISTRY.get(bot_name)
        if not env_var:
            return None
        return getattr(self, env_var, None)

    def get_secret_token(self, bot_name: str) -> str:
        token = self.get_token(bot_name) or ""
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        return f"{bot_name}_secret_{digest}"

    def validate_all(self) -> None:
        missing = []
        for name, env_var in self.BOT_NAME_REGISTRY.items():
            if not getattr(self, env_var, None):
                missing.append(f"{name} ({env_var})")
        if missing:
            raise ValueError(f"Missing Telegram bot tokens: {', '.join(missing)}")


telegram_settings = TelegramBotSettings()
