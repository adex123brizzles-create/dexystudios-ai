FROM caddy:2.10-alpine AS proxy
FROM python:3.12-slim
COPY --from=proxy /usr/bin/caddy /tmp/caddy
RUN cat /tmp/caddy > /usr/local/bin/caddy \
    && chmod 755 /usr/local/bin/caddy \
    && rm /tmp/caddy \
    && caddy version
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg patch fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py engine.py start_web.py Caddyfile studio_web.py director_v2.py studio.html autofilm.py autopublisher.py autopublisher.html movie_intelligence.py film_editor.py ./
# Release patches are consolidated into studio_web.py director_v2.py and studio.html.
COPY streamlit-config.toml ./.streamlit/config.toml
RUN python -m py_compile app.py engine.py start_web.py studio_web.py director_v2.py autofilm.py autopublisher.py movie_intelligence.py film_editor.py
ENV PYTHONUNBUFFERED=1 DEXY_DATA_DIR=/var/data/projects
EXPOSE 10000
CMD ["python","start_web.py"]
