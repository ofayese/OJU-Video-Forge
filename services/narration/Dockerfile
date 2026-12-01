FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

WORKDIR /opt/forge

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
    ffmpeg=7:7.1.5-0+deb13u1 \
    espeak-ng=1.52.0+dfsg-5 \
    libgomp1=14.2.0-19 \
    fonts-dejavu-core=2.37-8 \
    zlib1g=1:1.3.dfsg+really1.3.1-1+deb13u1 \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 10001 forge && useradd --uid 10001 --gid 10001 --create-home forge \
 && mkdir -p /artifacts/projects /models/asr /usr/share/fonts/dejavu \
 && ln -s /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf /usr/share/fonts/dejavu/DejaVuSans.ttf \
 && chown -R forge:forge /artifacts

COPY requirements.lock.txt requirements-narration.lock.txt ./
RUN pip install --no-cache-dir --require-hashes -r requirements.lock.txt -r requirements-narration.lock.txt

# Local neural text-to-speech (Kokoro-82M). CPU-only torch from the PyTorch CPU
# index; the default PyPI wheel is the CUDA build and would add ~2.5 GB of
# nvidia-* packages this worker never uses. The spaCy English pipeline is baked in
# from a pinned release wheel with a fixed hash, because misaki downloads it at
# import time when absent - impossible on a read-only, offline container.
ARG SPACY_EN_WEB_SM_SHA256=1932429db727d4bff3deed6b34cfc05df17794f4a52eeb26cf8928f7c1a0fb85
COPY requirements-narration-tts.lock.txt ./
RUN pip install --no-cache-dir --require-hashes -r requirements-narration-tts.lock.txt \
 && pip install --no-cache-dir --only-binary=:all: \
    "https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl#sha256=${SPACY_EN_WEB_SM_SHA256}"

COPY app/ ./app/

# Provenance: pass --build-arg OCI_REVISION=<commit> so the image records the
# source it was actually built from. The default keeps argument-free builds working.
ARG OCI_REVISION=unknown
ARG OCI_VERSION=0.1.0
LABEL org.opencontainers.image.revision="$OCI_REVISION" \
      org.opencontainers.image.source="https://github.com/OJU-Video-Forge/OJU-Video-Forge" \
      org.opencontainers.image.version="$OCI_VERSION"

ENV HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 DO_NOT_TRACK=1 \
    OMP_NUM_THREADS=2 NARRATION_ASR_MODEL=/models/asr/faster-whisper-tiny \
    TTS_KOKORO_MODEL_DIR=/models/kokoro

USER 10001:10001
CMD ["python", "-m", "app.worker"]