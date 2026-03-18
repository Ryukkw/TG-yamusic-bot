# Техническое задание — Telegram-бот Яндекс.Музыки
> Промпт для Cursor AI

---

## 1. Общая информация

| Параметр | Значение |
|---|---|
| Название | YaMusicBot |
| Платформа | Telegram (Bot API) |
| Язык | Python 3.11+ |
| Библиотеки | python-telegram-bot v20+, yandex-music, python-dotenv |
| Ссылка на бота | t.me/YaMusicInfoBot |

---

## 2. Цель

Бот принимает ссылку на трек в Яндекс.Музыке и возвращает информацию о нём: название, артист, длительность, альбом, год.

### Поддерживаемые форматы ссылок

```
https://music.yandex.ru/album/{albumId}/track/{trackId}
https://music.yandex.ru/track/{trackId}
```

### Формат ответа бота

```
🎵 Название: Название трека
🎤 Артист: Имя исполнителя
⏱ Длительность: 3:45
💿 Альбом: Название альбома
📅 Год: 2024
```

---

## 3. Структура проекта

```
yamus_bot/
├── bot.py              # Точка входа, handlers
├── yandex_music.py     # Логика получения данных
├── formatters.py       # Форматирование ответа
├── config.py           # Конфигурация через .env
├── .env.example        # Шаблон переменных окружения
├── requirements.txt    # Зависимости
├── Dockerfile          # Контейнеризация
└── README.md           # Инструкция по запуску
```

---

## 4. Промпт для Cursor

> Скопируй целиком в Cursor Composer (`Ctrl+I`)

---

Создай Telegram-бота на Python 3.11 с использованием библиотеки `python-telegram-bot` (v20+, async). Бот принимает от пользователя ссылку на трек Яндекс.Музыки и возвращает информацию о нём.

**Функциональность:**

1. Команда `/start` — приветственное сообщение с инструкцией.
2. Команда `/help` — справка по использованию.
3. Обработка любого текстового сообщения: если это ссылка Яндекс.Музыки — вернуть инфо, иначе — попросить прислать ссылку.
4. Парсить `trackId` из ссылок обоих форматов (с `albumId` и без).
5. Получать данные через библиотеку `yandex-music` (`pip install yandex-music`). Использовать анонимный клиент (без токена) или токен из `.env`, если задан.
6. Форматировать длительность трека из миллисекунд в `MM:SS`.
7. Обрабатывать ошибки: трек не найден, неверная ссылка, недоступность API.

**Формат ответа бота (Markdown):**

```
🎵 *Название:* Название трека
🎤 *Артист:* Имя(ена) через запятую
⏱ *Длительность:* MM:SS
💿 *Альбом:* Название альбома
📅 *Год выпуска:* YYYY
```

**Конфигурация `.env`:**

```
BOT_TOKEN=your_telegram_bot_token
YANDEX_MUSIC_TOKEN=optional_token
LOG_LEVEL=INFO
```

**Технические требования:**

- Архитектура: `async/await` (python-telegram-bot `Application`).
- Логирование через стандартный модуль `logging`.
- Разбить код на модули: `bot.py`, `yandex_music.py`, `formatters.py`, `config.py`.
- `requirements.txt` с точными версиями библиотек.
- `README.md` с инструкцией: установка, настройка `.env`, запуск `python bot.py`.
- `Dockerfile` для контейнеризации.

---

## 5. Деплой

### Локально

```bash
git clone <repo>
cd yamus_bot
pip install -r requirements.txt
cp .env.example .env   # заполни BOT_TOKEN
python bot.py
```

### Docker

```bash
docker build -t yamus-bot .
docker run -d --env-file .env yamus-bot
```

---

## 6. Ссылка на бота

```
t.me/YaMusicInfoBot
```

> Замените `YaMusicInfoBot` на актуальное имя, зарегистрированное через @BotFather.