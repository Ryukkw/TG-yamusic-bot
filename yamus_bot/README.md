# YaMusicBot (Telegram)

Бот принимает ссылку на трек Яндекс.Музыки и возвращает название, артистов, длительность, альбом и год.

## Ссылки, которые поддерживаются

- `https://music.yandex.ru/track/{trackId}`
- `https://music.yandex.ru/album/{albumId}/track/{trackId}`
- `https://music.yandex.ru/artist/{artistId}`

## Установка и запуск (локально)

1. Установи Python 3.11+
2. Перейди в папку проекта:
   - `cd yamus_bot`
3. Установи зависимости:
   - `pip install -r requirements.txt`
4. Создай `.env` из примера:
   - `cp .env.example .env` (или вручную скопируй содержимое)
5. Запусти:
   - `python bot.py`

## Конфигурация `.env`

```env
BOT_TOKEN=your_telegram_bot_token
YANDEX_MUSIC_TOKEN=optional_token  # если без него будет `Unauthorized` — укажи реальный токен
LOG_LEVEL=INFO
```

## Docker

В корне репозитория:

```bash
docker build -t yamus-bot .
docker run -d --env-file .env yamus-bot
```

