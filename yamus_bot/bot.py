import asyncio
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
import time
from dotenv import load_dotenv

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import TimedOut, NetworkError
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters
from telegram.request import HTTPXRequest

# Make imports work whether you run `python bot.py` from this folder
# or `python -m yamus_bot.bot` from the repo root.
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from yamus_bot.config import load_settings
from yamus_bot.formatters import format_artist_top_tracks
from yamus_bot.formatters import format_tracks_list
from yamus_bot.formatters import format_track_info
from yamus_bot.yandex_music import (
    TrackNotFoundError,
    YandexUnauthorizedError,
    YandexLegalRestrictionError,
    YandexMusicError,
    create_client,
    get_track_info,
    get_artist_popular_page,
    get_artist_similar_page,
    get_track_similar_page,
    parse_track_id,
    parse_artist_id,
)


logger = logging.getLogger(__name__)

PAGE_SIZE = 5


def _cb_artist(mode: str, artist_id: str, page: int) -> str:
    # Callback data <= 64 bytes. Keep it short.
    return f"ART|{mode}|{artist_id}|{page}"


def _cb_track_similar(track_id: str, page: int) -> str:
    return f"TR|SIM|{track_id}|{page}"


def _make_pagination_row(prev_cb: str | None, next_cb: str | None) -> list[InlineKeyboardButton]:
    row: list[InlineKeyboardButton] = []
    if prev_cb:
        row.append(InlineKeyboardButton(text="◀ Назад", callback_data=prev_cb))
    if next_cb:
        row.append(InlineKeyboardButton(text="Далее ▶", callback_data=next_cb))
    return row


def _make_artist_keyboard(mode: str, artist_id: str, page: int, total: int, page_size: int = PAGE_SIZE) -> InlineKeyboardMarkup:
    # mode: "SIM" or "POP"
    has_prev = page > 0
    has_next = (page + 1) * page_size < total

    next_cb = _cb_artist(mode, artist_id, page + 1) if has_next else None
    prev_cb = _cb_artist(mode, artist_id, page - 1) if has_prev else None

    # Mode switch button
    switch_mode = "POP" if mode == "SIM" else "SIM"
    switch_cb = _cb_artist(switch_mode, artist_id, 0)
    switch_text = "Популярное" if switch_mode == "POP" else "Похожие"

    buttons: list[list[InlineKeyboardButton]] = []
    buttons.append([InlineKeyboardButton(text=switch_text, callback_data=switch_cb)])

    pag_row = _make_pagination_row(prev_cb, next_cb)
    if pag_row:
        buttons.append(pag_row)

    return InlineKeyboardMarkup(buttons)


def _make_track_similar_keyboard(track_id: str, page: int, total: int, page_size: int = PAGE_SIZE) -> InlineKeyboardMarkup:
    has_prev = page > 0
    has_next = (page + 1) * page_size < total
    prev_cb = _cb_track_similar(track_id, page - 1) if has_prev else None
    next_cb = _cb_track_similar(track_id, page + 1) if has_next else None
    pag_row = _make_pagination_row(prev_cb, next_cb)
    buttons: list[list[InlineKeyboardButton]] = []
    if pag_row:
        buttons.append(pag_row)
    return InlineKeyboardMarkup(buttons) if buttons else InlineKeyboardMarkup([])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Привет!\n\nПришли ссылку на трек или артиста Яндекс.Музыки — я верну информацию и топ треков.",
        disable_web_page_preview=True,
    )


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Отправь ссылку в одном из форматов:\n"
        "- https://music.yandex.ru/track/{trackId}\n"
        "- https://music.yandex.ru/album/{albumId}/track/{trackId}\n"
        "- https://music.yandex.ru/artist/{artistId}\n\n"
        "Если пришлешь другую ссылку — попрошу прислать корректную ссылку.",
        disable_web_page_preview=True,
    )


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return

    text = update.message.text
    user = update.effective_user
    chat = update.effective_chat
    logger.info(
        "MSG user_id=%s username=%s chat_id=%s text=%r",
        getattr(user, "id", None),
        getattr(user, "username", None),
        getattr(chat, "id", None),
        text[:200],
    )
    track_id = parse_track_id(text)
    artist_id = parse_artist_id(text)

    if not track_id and not artist_id:
        await update.message.reply_text("Пришли ссылку на трек или артиста Яндекс.Музыки.")
        return

    client = context.application.bot_data.get("yandex_client")
    if client is None:
        await update.message.reply_text("Сервис временно недоступен. Попробуй позже.")
        return

    try:
        if track_id:
            info = await asyncio.to_thread(get_track_info, client, track_id)
            reply = format_track_info(info)
            keyboard = InlineKeyboardMarkup(
                [[InlineKeyboardButton(text="Похожие ▶", callback_data=_cb_track_similar(track_id, 0))]]
            )
            if getattr(info, "cover_url", None):
                try:
                    await update.message.reply_photo(
                        photo=info.cover_url,
                        caption=reply,
                        parse_mode=ParseMode.MARKDOWN,
                        reply_markup=keyboard,
                    )
                    return
                except Exception:
                    # Telegram might not fetch the image; fallback to text only.
                    pass

            await update.message.reply_text(reply, parse_mode=ParseMode.MARKDOWN, reply_markup=keyboard)
            return

        artist, tracks, total = await asyncio.to_thread(
            get_artist_similar_page,
            client,
            artist_id,
            0,
            PAGE_SIZE,
        )
        reply = format_artist_top_tracks(artist, tracks, top_n=PAGE_SIZE, page=0)
        keyboard = _make_artist_keyboard("SIM", artist_id, 0, total, page_size=PAGE_SIZE)

        if artist.cover_url:
            try:
                await update.message.reply_photo(
                    photo=artist.cover_url,
                    caption=reply,
                    parse_mode=ParseMode.MARKDOWN,
                    reply_markup=keyboard,
                )
                return
            except Exception:
                # Telegram might not fetch the image; fallback to text only.
                pass

        await update.message.reply_text(reply, parse_mode=ParseMode.MARKDOWN, reply_markup=keyboard)
    except TrackNotFoundError:
        await update.message.reply_text("Ничего не найдено по этой ссылке.")
    except YandexUnauthorizedError:
        await update.message.reply_text(
            "Не получилось получить данные из Яндекс.Музыки (Unauthorized).\n\n"
            "Задай реальный `YANDEX_MUSIC_TOKEN` в `yamus_bot/.env` и перезапусти бот."
            ,
            parse_mode=ParseMode.MARKDOWN,
        )
    except YandexLegalRestrictionError:
        await update.message.reply_text(
            "Не удалось получить данные из Яндекс.Музыки (доступ ограничен).\n\n"
            "Похоже, что запрос блокируется на вашей стороне (код 451: *Unavailable For Legal Reasons*).\n\n"
            "Попробуйте VPN/прокси (другой IP) и повторите."
            ,
            parse_mode=ParseMode.MARKDOWN,
        )
    except YandexMusicError as e:
        # Do not print full stack trace to console for normal user-facing errors.
        logger.warning("Yandex Music error: %s", str(e))
        await update.message.reply_text("Не удалось получить данные. Попробуй позже.")
    except Exception:
        logger.exception("Unhandled error in handle_text")
        await update.message.reply_text("Произошла ошибка. Попробуй позже.")


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    data = query.data or ""
    user = update.effective_user
    chat = update.effective_chat
    logger.info(
        "CALL user_id=%s username=%s chat_id=%s data=%r",
        getattr(user, "id", None),
        getattr(user, "username", None),
        getattr(chat, "id", None),
        data[:120],
    )
    await query.answer()

    client = context.application.bot_data.get("yandex_client")
    if client is None:
        await query.message.reply_text("Сервис временно недоступен. Попробуй позже.")
        return

    try:
        parts = data.split("|")
        kind = parts[0] if parts else ""

        if kind == "ART":
            # ART|SIM|{artist_id}|{page}
            mode = parts[1]
            artist_id = parts[2]
            page = int(parts[3])

            if mode == "SIM":
                artist, tracks, total = await asyncio.to_thread(
                    get_artist_similar_page, client, artist_id, page, PAGE_SIZE
                )
            else:
                artist, tracks, total = await asyncio.to_thread(
                    get_artist_popular_page, client, artist_id, page, PAGE_SIZE
                )

            caption = format_artist_top_tracks(artist, tracks, top_n=PAGE_SIZE, page=page)
            keyboard = _make_artist_keyboard(mode, artist_id, page, total, page_size=PAGE_SIZE)

            if artist.cover_url:
                try:
                    await query.message.reply_photo(
                        photo=artist.cover_url,
                        caption=caption,
                        parse_mode=ParseMode.MARKDOWN,
                        reply_markup=keyboard,
                    )
                    return
                except Exception:
                    pass

            await query.message.reply_text(caption, parse_mode=ParseMode.MARKDOWN, reply_markup=keyboard)
            return

        if kind == "TR":
            # TR|SIM|{track_id}|{page}
            track_id = parts[2]
            page = int(parts[3])

            tracks, total = await asyncio.to_thread(
                get_track_similar_page, client, track_id, page, PAGE_SIZE
            )
            text = format_tracks_list("🧩 Похожие треки", tracks, top_n=PAGE_SIZE, page=page)
            keyboard = _make_track_similar_keyboard(track_id, page, total, page_size=PAGE_SIZE)
            await query.message.reply_text(text, parse_mode=ParseMode.MARKDOWN, reply_markup=keyboard)
            return

        # Unknown callback kind.
        await query.message.reply_text("Неизвестная команда.")

    except YandexUnauthorizedError:
        await query.message.reply_text(
            "Не получилось получить данные из Яндекс.Музыки (Unauthorized).\n\n"
            "Задай реальный `YANDEX_MUSIC_TOKEN` в `yamus_bot/.env` и перезапусти бот.",
            parse_mode=ParseMode.MARKDOWN,
        )
    except YandexLegalRestrictionError:
        await query.message.reply_text(
            "Не удалось получить данные из Яндекс.Музыки (доступ ограничен).\n\n"
            "Похоже, что запрос блокируется на вашей стороне (код 451: *Unavailable For Legal Reasons*)."
            " Попробуйте VPN/прокси (другой IP) и повторите.",
            parse_mode=ParseMode.MARKDOWN,
        )
    except YandexMusicError as e:
        logger.warning("Yandex Music error: %s", str(e))
        await query.message.reply_text("Не удалось получить данные. Попробуй позже.")
    except Exception:
        logger.exception("Unhandled callback error")
        await query.message.reply_text("Произошла ошибка. Попробуй позже.")


def build_application() -> Application:
    settings = load_settings()
    log_level = getattr(logging, settings.log_level)
    log_format = "%(asctime)s %(levelname)s %(name)s: %(message)s"
    logging.basicConfig(level=log_level, format=log_format)

    # File logging (best-effort) for "what users do".
    try:
        logs_dir = os.path.join(os.path.dirname(__file__), "logs")
        os.makedirs(logs_dir, exist_ok=True)
        handler = RotatingFileHandler(
            os.path.join(logs_dir, "bot.log"),
            maxBytes=1_000_000,
            backupCount=5,
            encoding="utf-8",
        )
        handler.setLevel(log_level)
        handler.setFormatter(logging.Formatter(log_format))
        logging.getLogger().addHandler(handler)
    except Exception:
        pass

    # Security: `httpx` logs full request URLs, and Telegram bot tokens are part of that URL.
    # Keep libraries quiet so tokens never appear in console logs.
    # (If you really need debug logs, temporarily change LOG_LEVEL=DEBUG yourself.)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("telegram").setLevel(logging.WARNING)

    # Increase bootstrap timeouts so transient slow networks don't abort immediately.
    # (Still fails fast enough to show a useful error.)
    request = HTTPXRequest(
        connect_timeout=30.0,
        read_timeout=60.0,
        write_timeout=60.0,
        pool_timeout=20.0,
    )

    application = Application.builder().token(settings.bot_token).request(request).build()

    # Shared synchronous client for yandex-music.
    application.bot_data["yandex_client"] = create_client(settings.yandex_music_token)

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_cmd))
    application.add_handler(CallbackQueryHandler(handle_callback))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    return application


def main() -> None:
    # Load .env before reading env vars for proxy auto-start.
    load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), ".env"))

    backoff_s = 3
    max_backoff_s = int(os.getenv("BOT_RECONNECT_MAX_BACKOFF", "60"))

    # Keep the process alive and retry polling on transient Telegram network errors.
    while True:
        app = build_application()
        logger.info("Bot started (polling loop)")
        try:
            app.run_polling()
            # run_polling returned => bot stopped gracefully; exit loop.
            break
        except (TimedOut, NetworkError) as e:
            logger.warning("Telegram polling error (%s). Reconnecting in %ss...", type(e).__name__, backoff_s)
            time.sleep(backoff_s)
            backoff_s = min(backoff_s * 2, max_backoff_s)
            continue
        except Exception:
            logger.exception("Unhandled polling error. Reconnecting in %ss...", backoff_s)
            time.sleep(backoff_s)
            backoff_s = min(backoff_s * 2, max_backoff_s)
            continue
        finally:
            pass


if __name__ == "__main__":
    main()

