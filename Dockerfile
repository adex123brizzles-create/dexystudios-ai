FROM caddy:2.10-alpine AS proxy
FROM python:3.12-slim

COPY --from=proxy /usr/bin/caddy /tmp/caddy
RUN cat /tmp/caddy > /usr/local/bin/caddy \
    && chmod 755 /usr/local/bin/caddy \
    && rm /tmp/caddy \
    && caddy version

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py engine.py start_web.py Caddyfile ./
COPY streamlit-config.toml ./.streamlit/config.toml

ENV PYTHONUNBUFFERED=1 DEXY_DATA_DIR=/var/data/projects

EXPOSE 10000
CMD ["python","start_web.py"]
