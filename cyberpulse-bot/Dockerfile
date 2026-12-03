FROM python:3.14-slim-bookworm@sha256:e60ad028afdcdd14772a3d46decf0eaf616720f9102aeb4397a2045ff6718c3d

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /bot

COPY requirements.txt .
RUN python -m pip install --disable-pip-version-check -r requirements.txt \
    && playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system cyberpulse \
	&& useradd --system --gid cyberpulse --create-home --home-dir /home/cyberpulse cyberpulse \
	&& mkdir -p /bot/data /bot/media/imagenes /bot/media/videos \
	&& chown -R cyberpulse:cyberpulse /bot

COPY --chown=cyberpulse:cyberpulse . .

USER cyberpulse

CMD ["python", "-m", "app.bot_cyberpulse"]
