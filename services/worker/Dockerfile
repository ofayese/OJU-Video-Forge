FROM python:3.12-alpine3.22@sha256:a190708a2dec1bd18b1decb539f8e8f5407abaa9bf39cacda583f7f8c11db322
# Build-arg defaults keep this buildable without arguments; CI/operators pass the
# commit the image was actually built from so the OCI label is not stale evidence.
ARG OCI_REVISION=0f942f8c51908bb526e2d0672957ec44797db205
ARG OCI_VERSION=0.1.0+checkpoint.9cf5173
WORKDIR /opt/forge
RUN apk update && apk upgrade --no-cache \
 && apk add --no-cache ffmpeg=6.1.2-r2 ca-certificates font-dejavu=2.37-r6 gosu espeak-ng=1.52.0-r0 \
 && adduser -D -u 10001 forge \
 && mkdir -p /artifacts/projects && chown -R forge:forge /artifacts \
 && rm -rf /var/cache/apk/*
COPY requirements.lock.txt .
# setuptools is removed only after the install: pip bootstraps an isolated build env for
# any sdist it has to build, so deleting it beforehand makes pip reinstall it.
RUN pip install --no-cache-dir --require-hashes -r requirements.lock.txt \
 && rm -rf /usr/local/lib/python3.12/site-packages/setuptools* \
 && rm -rf /usr/local/lib/python3.12/site-packages/pip* \
 && rm -f /usr/local/bin/pip /usr/local/bin/pip3 /usr/local/bin/pip3.12
COPY app/ ./app/
# Writable, persistent telemetry-state directory for replay-state + lock files.
# Owned by forge in-image; entrypoint re-chowns after named-volume mount (volumes are root-owned).
RUN mkdir -p /opt/forge/telemetry-state && chown forge:forge /opt/forge/telemetry-state
# Read-only signed observation mount point (parent dir for observation.json).
# Owned by forge; the observation file itself is mounted read-only at runtime.
RUN mkdir -p /opt/forge/telemetry/observation && chown forge:forge /opt/forge/telemetry/observation
LABEL org.opencontainers.image.revision="$OCI_REVISION" \
      org.opencontainers.image.source="https://github.com/OJU-Video-Forge/OJU-Video-Forge" \
      org.opencontainers.image.version="$OCI_VERSION"
EXPOSE 8000
# Pattern A: direct non-root startup. USER forge (UID 10001) is declared; no gosu
# entrypoint is used. Named volumes must already be owned by 10001.
USER forge
CMD ["python","-m","app.worker"]
