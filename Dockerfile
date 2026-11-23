FROM python:3.12-slim

LABEL org.opencontainers.image.title="GenniBot"
LABEL org.opencontainers.image.description="A modular self-hosted Discord bot for KingdomG."
ARG VERSION="0.2.2"
LABEL org.opencontainers.image.version="${VERSION}"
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

# Permit the unprivileged bot process to listen directly on port 80.
RUN apt-get update && apt-get install -y --no-install-recommends libcap2-bin \
    && setcap cap_net_bind_service=+ep "$(readlink -f /usr/local/bin/python3)" \
    && apt-get purge -y libcap2-bin && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt

RUN pip install \
        --no-cache-dir \
        --requirement /tmp/requirements.txt \
    && rm /tmp/requirements.txt

COPY --chown=1001:100 --chmod=0755 app/ /app/

USER bot

CMD ["python", "/app/bot.py"]