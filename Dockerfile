FROM python:3.11-slim

WORKDIR /app

COPY yamus_bot/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY yamus_bot ./yamus_bot

CMD ["python", "-u", "yamus_bot/bot.py"]

