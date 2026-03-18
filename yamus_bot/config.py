import logging
import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    bot_token: str
    yandex_music_token: str | None
    log_level: str


def load_settings(dotenv_path: str | None = None) -> Settings:
    """
    Load configuration from .env (if present) and environment variables.
    """

    load_dotenv(dotenv_path=dotenv_path)

    bot_token = os.getenv("BOT_TOKEN", "").strip()
    if not bot_token:
        raise RuntimeError("BOT_TOKEN is not set. Create a .env file or set BOT_TOKEN env var.")

    raw_yandex_music_token = os.getenv("YANDEX_MUSIC_TOKEN")
    # Support common placeholders from templates (.env.example).
    # This way "YANDEX_MUSIC_TOKEN=optional_token" won't trigger Unauthorized.
    if raw_yandex_music_token is not None:
        raw_yandex_music_token = raw_yandex_music_token.strip()
    yandex_music_token = (
        None
        if not raw_yandex_music_token
        or raw_yandex_music_token in {"optional_token", "your_yandex_music_token", "CHANGE_ME"}
        else raw_yandex_music_token
    )
    log_level = os.getenv("LOG_LEVEL", "INFO").strip().upper()
    # Validate log level early so the bot fails fast on misconfiguration.
    if not hasattr(logging, log_level):
        raise RuntimeError(f"Invalid LOG_LEVEL={log_level}. Use one of: DEBUG, INFO, WARNING, ERROR, CRITICAL.")

    return Settings(
        bot_token=bot_token,
        yandex_music_token=yandex_music_token,
        log_level=log_level,
    )

