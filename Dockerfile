FROM caddy:2.10-alpine AS proxy
FROM python:3.12-slim
COPY --from=proxy /usr/bin/caddy /tmp/caddy
RUN cat /tmp/caddy > /usr/local/bin/caddy \
    && chmod 755 /usr/local/bin/caddy \
    && rm /tmp/caddy \
    && caddy version
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg patch && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py engine.py start_web.py Caddyfile studio_web.py studio.html ./
COPY studio-5.4.5.patch studio-5.4.6.patch studio-5.4.7.patch studio-5.4.8.patch studio-5.4.9.patch studio-5.4.10.patch studio-5.4.11.patch studio-ui-5.4.10.patch studio-ui-5.4.11-clean-manual.patch studio-5.4.12-visual-followup.patch studio-ui-5.4.12-picker.patch ./
# Apply reviewed release deltas to the checksum-verified 5.4.4 backend.
RUN echo '56da5bca2a59f4219fd4ec8894529a343898187212287f61ed1b47a746870816  studio_web.py' | sha256sum -c - \
    && patch --batch --forward --fuzz=0 studio_web.py studio-5.4.5.patch \
    && echo 'ce2def424bdda54451660aab2a9b19dccb0634ec043a136e708bd953555b6551  studio_web.py' | sha256sum -c - \
    && patch --batch --forward --fuzz=0 studio_web.py studio-5.4.6.patch \
    && echo 'a43d5be772ce2c9db7f0b8e5ecf0bfacb906ad11d456ac31460e0a9da5cb8f35  studio_web.py' | sha256sum -c - \
    && patch --batch --forward --fuzz=0 studio_web.py studio-5.4.7.patch \
    && echo '6fd6e5a1902610f5b2c46c137fb3b72657c354581e0d84bffe634e7e625debaa  studio_web.py' | sha256sum -c - \
    && patch --batch --forward --fuzz=0 studio_web.py studio-5.4.8.patch \
    && echo '5140be9836e0d73c9cefc155ded4009c9c7e352480531f5279d030a3b3be3b14  studio_web.py' | sha256sum -c - \
    && patch --batch --forward --fuzz=0 studio_web.py studio-5.4.9.patch \
    && echo '3ce718e862931ec1b649647e5ffe100dee80326c6eb9336dc16975b24634b687  studio_web.py' | sha256sum -c - \
    && patch --batch --forward --fuzz=0 studio_web.py studio-5.4.10.patch \
    && echo '148069665650ac1f2bb62e963cfdc5e4aee591a68446e18429239650e4388504  studio_web.py' | sha256sum -c - \
    && patch --batch --forward --fuzz=0 studio_web.py studio-5.4.11.patch \
    && echo '873d5f21a4c12038cd8b9f887a5fa98e81cbd0f37289b61972c6044d49018d55  studio_web.py' | sha256sum -c - && patch --batch --forward --fuzz=0 studio_web.py studio-5.4.12-visual-followup.patch && echo 'e038fed476c22aeb1d6c77bc1e51447f006f6d7b6cfd40518396bcc6908daab7  studio_web.py' | sha256sum -c -
RUN echo 'c7a8a6bb1287a18fd1514430b6708e91504c6666f0f0cc98928e5efec7b5ad72  studio.html' | sha256sum -c - && patch --batch --forward --fuzz=0 studio.html studio-ui-5.4.10.patch && echo '0682d15186ad4cab6000d8293a38003efe637deafc5c71e88fae7f111ad1cdac  studio.html' | sha256sum -c - && patch --batch --forward --fuzz=0 studio.html studio-ui-5.4.11-clean-manual.patch && echo '9152441172da955aa0d963875e0e1fbd793a395442598c3153d0673a18d49b1c  studio.html' | sha256sum -c - && patch --batch --forward --fuzz=0 studio.html studio-ui-5.4.12-picker.patch && echo 'ab78e5af5670e72181e093a682081962007b56702680cdb6d1feff8425e06d88  studio.html' | sha256sum -c -
COPY streamlit-config.toml ./.streamlit/config.toml
RUN python -m py_compile app.py engine.py start_web.py studio_web.py
ENV PYTHONUNBUFFERED=1 DEXY_DATA_DIR=/var/data/projects
EXPOSE 10000
CMD ["python","start_web.py"]
