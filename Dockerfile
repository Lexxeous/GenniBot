FROM python:3.12-slim

LABEL org.opencontainers.image.title="GenniBot"
LABEL org.opencontainers.image.description="A modular self-hosted Discord bot for KingdomG."
LABEL org.opencontainers.image.version="0.2.0"
LABEL org.opencontainers.image.authors="Alex Gibson"
LABEL org.opencontainers.image.licenses="MIT"
LABEL org.opencontainers.image.source="https://github.com/Lexxeous/GenniBot"

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

RUN useradd \
    --uid 1001 \
    --gid 100 \
    --create-home \
    --shell /usr/sbin/nologin \
    bot

COPY requirements.txt /tmp/requirements.txt

RUN pip install \
        --no-cache-dir \
        --requirement /tmp/requirements.txt \
    && rm /tmp/requirements.txt

COPY --chown=1001:100 --chmod=0755 app/ /app/

USER bot

CMD ["python", "/app/bot.py"]