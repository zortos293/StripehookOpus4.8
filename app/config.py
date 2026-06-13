"""Application configuration loaded from environment variables."""
from __future__ import annotations

import os


class Settings:
    """Runtime settings sourced from environment variables."""

    def __init__(self) -> None:
        self.stripe_webhook_secret: str = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
        self.discord_webhook_url: str = os.environ.get("DISCORD_WEBHOOK_URL", "")
        self.database_path: str = os.environ.get("DATABASE_PATH", "stripe_events.db")

    @property
    def stripe_configured(self) -> bool:
        return bool(self.stripe_webhook_secret)

    @property
    def discord_configured(self) -> bool:
        return bool(self.discord_webhook_url)


settings = Settings()
