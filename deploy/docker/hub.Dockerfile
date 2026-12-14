# syntax=docker/dockerfile:1
# The hub's image: docs/architecture/deployment.md#the-image
# Build from the repo's root: docker build -f deploy/docker/hub.Dockerfile .

# The hub and the plugins it runs; tests/repo checks the list against the plugins.
ARG PACKAGES="\
    --package poltergeist-hub \
    --package poltergeist-embedding-fastembed \
    --package poltergeist-langid-lingua \
    --package poltergeist-skill-clock \
    --package poltergeist-stt-gladia \
    --package poltergeist-tts-elevenlabs"

FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv

FROM python:3.14-slim-trixie@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e AS python
ENV VIRTUAL_ENV=/opt/poltergeist \
    UV_PROJECT_ENVIRONMENT=/opt/poltergeist \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    PATH=/opt/poltergeist/bin:$PATH

# Layers go from the rarest change to the most frequent: an update of our code alone
# pulls a few MB. Third-party packages first, changing only with uv.lock.
FROM python AS requirements
ARG PACKAGES
RUN --mount=from=uv,source=/uv,target=/bin/uv \
    --mount=type=bind,target=/src \
    uv export --project /src --frozen --no-dev --no-emit-workspace $PACKAGES \
        --output-file /requirements.txt

FROM python AS packages
# Copied, not mounted: the copy's cache key is the file's content, the same across commits.
COPY --from=requirements /requirements.txt /tmp/requirements.txt
RUN --mount=from=uv,source=/uv,target=/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    uv venv /opt/poltergeist \
    && uv pip install --compile-bytecode --require-hashes --requirements /tmp/requirements.txt

# Models need our code to fetch them, but not the other way round: a stage of their own.
FROM packages AS models
ARG PACKAGES
RUN --mount=from=uv,source=/uv,target=/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,target=/src,rw \
    uv sync --project /src --locked --no-dev --no-editable $PACKAGES \
    && XDG_CACHE_HOME=/models polter prepare
# Downloads land as root's alone, and the hub runs as another user. Fixed times: the same
# model gives the same layer, which an update then doesn't pull again.
RUN chmod -R a+rX /models/poltergeist \
    && find /models/poltergeist -exec touch --no-dereference --date=@0 {} +

FROM packages AS hub
ARG PACKAGES
# Only Polter's own cache: libraries leave logs and IDs beside it.
COPY --from=models /models/poltergeist /var/cache/poltergeist
# Our code last, compiled here: a read-only container can't write its bytecode.
RUN --mount=from=uv,source=/uv,target=/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,target=/src,rw \
    uv sync --project /src --locked --no-dev --no-editable $PACKAGES \
    && python -m compileall -q /opt/poltergeist/lib/python3.14/site-packages/poltergeist_*

# The hub's state, the joined nodes: a volume mounts here and takes its owner.
RUN install --directory --owner 10001 --group 10001 --mode 700 /var/lib/poltergeist

LABEL org.opencontainers.image.title="poltergeist-hub" \
      org.opencontainers.image.description="Poltergeist's hub: nodes connect to it and Polter answers them" \
      org.opencontainers.image.source="https://github.com/iliagrig/Poltergeist" \
      org.opencontainers.image.licenses="AGPL-3.0-only"
ENV XDG_CONFIG_HOME=/config \
    XDG_CACHE_HOME=/var/cache \
    XDG_STATE_HOME=/var/lib \
    PYTHONDONTWRITEBYTECODE=1 \
    ORT_DISABLE_TELEMETRY=1
USER 10001:10001
# Python stops cleanly on SIGINT and closes the nodes' connections; on SIGTERM it just dies.
STOPSIGNAL SIGINT
ENTRYPOINT ["polter"]
CMD ["hub"]
