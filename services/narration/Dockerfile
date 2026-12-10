# syntax=docker/dockerfile:1
#
# REMEDIATED narration worker — CVE-2026-136270 (libc6, libc-bin) and
# CVE-2026-143951 (libdbus-1-3) fixes applied on top of the hardened base.
# This is a NEW candidate file; it does not overwrite the production
# services/narration/Dockerfile or Dockerfile.ffmpeg-hardened.

# ---- builder: compile a minimal ffmpeg from pinned source ----
FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS builder

ARG FFMPEG_VERSION=7.1.5
ARG FFMPEG_SHA256=de668509caf9e35e3cd162473441fdb29538c6d96ed080292b3cf9e6fc5d558f

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
     build-essential=12.12* \
     pkg-config=1.8.1-4* \
     ca-certificates \
     curl \
     xz-utils \
     nasm \
     libx264-dev=2:0.164.3108+git31e19f9-2+b1 \
     libfreetype-dev=2.13.3+dfsg-1+deb13u2 \
     libfontconfig1-dev=2.15.0-2.3 \
     libharfbuzz-dev=10.2.0-1+deb13u1 \
     zlib1g-dev=1:1.3.dfsg+really1.3.1-1+deb13u1 \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /src
RUN curl -fsSL -o ffmpeg.tar.xz "https://ffmpeg.org/releases/ffmpeg-${FFMPEG_VERSION}.tar.xz" \
 && echo "${FFMPEG_SHA256}  ffmpeg.tar.xz" | sha256sum -c - \
 && tar -xf ffmpeg.tar.xz \
 && cd "ffmpeg-${FFMPEG_VERSION}" \
 && ./configure \
       --prefix=/usr/local \
       --disable-everything \
       --disable-doc --disable-debug --disable-network --disable-autodetect \
       --enable-gpl --enable-version3 \
       --enable-libx264 --enable-libfreetype --enable-libfontconfig --enable-libharfbuzz \
       --enable-zlib \
       --enable-avdevice --enable-indev=lavfi \
       --enable-protocol=file,pipe \
       --enable-demuxer=mov,matroska,wav,mp3,concat,image2 \
       --enable-muxer=mp4,wav,hash,image2,rawvideo,null \
       --enable-decoder=h264,hevc,av1,mpeg4,mjpeg,aac,mp3,opus,vorbis,flac,pcm_s16le,pcm_s24le,pcm_s32le,pcm_f32le,pcm_u8,wrapped_avframe \
       --enable-encoder=libx264,aac,pcm_s16le,mjpeg,rawvideo \
       --enable-filter=showinfo,scale,drawtext,setpts,asetpts,fps,pad,setsar,format,concat,volume,volumedetect,amix,alimiter,loudnorm,apad,aresample,anullsrc,testsrc2,color,sine,select \
       --enable-parser=h264,hevc,aac,mpeg4video,mpegaudio,mjpeg,opus,vorbis,flac \
 && make -j"$(nproc)" \
 && make install

# ---- runtime: trixie + patched libs + minimal ffmpeg + narration deps ----
FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

WORKDIR /opt/forge

# Use a recent Debian snapshot so that published security fixes are available.
# This snapshot includes:
#   libc6 2.41-12+deb13u6 (fixes CVE-2026-136270)
#   libc-bin 2.41-12+deb13u6 (fixes CVE-2026-136270)
#   libdbus-1-3 1.16.6-0+deb13u1 (fixes CVE-2026-143951)
#   openssl 3.5.10-1~deb13u1 (already fixed in hardened base)
RUN sed -i 's/20261123T000000Z/20261205T000000Z/g' /etc/apt/sources.list.d/debian.sources \
 && mkdir -p /var/lib/apt/lists/partial
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      espeak-ng=1.52.0+dfsg-5 \
      libgomp1=14.2.0-19 \
      fonts-dejavu-core=2.37-8 \
      libx264-164=2:0.164.3108+git31e19f9-2+b1 \
      libfreetype6=2.13.3+dfsg-1+deb13u2 \
      libfontconfig1=2.15.0-2.3 \
      libharfbuzz0b=10.2.0-1+deb13u1 \
      zlib1g=1:1.3.dfsg+really1.3.1-1+deb13u1 \
      libzstd1=1.5.7+dfsg-1+deb13u1 \
      libssl3t64=3.5.10-1~deb13u1 \
      openssl=3.5.10-1~deb13u1 \
      openssl-provider-legacy=3.5.10-1~deb13u1 \
      libc6=2.41-12+deb13u6 \
      libc-bin=2.41-12+deb13u6 \
      libdbus-1-3=1.16.6-0+deb13u1 \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 10001 forge && useradd --uid 10001 --gid 10001 --create-home forge \
 && dpkg --remove --force-depends --force-remove-protected --force-remove-essential \
      login passwd login.defs adduser ncurses-bin perl-base \
 && dpkg --configure -a \
 && mkdir -p /artifacts/projects /models/asr /usr/share/fonts/dejavu \
 && ln -s /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf /usr/share/fonts/dejavu/DejaVuSans.ttf \
 && chown -R forge:forge /artifacts

COPY --from=builder /usr/local/bin/ffmpeg /usr/local/bin/ffmpeg
COPY --from=builder /usr/local/bin/ffprobe /usr/local/bin/ffprobe

RUN ln -s /usr/local/bin/ffmpeg /usr/bin/ffmpeg \
 && ln -s /usr/local/bin/ffprobe /usr/bin/ffprobe

COPY requirements.lock.txt requirements-narration.lock.txt ./
RUN pip install --no-cache-dir --require-hashes -r requirements.lock.txt -r requirements-narration.lock.txt

ARG SPACY_EN_WEB_SM_SHA256=1932429db727d4bff3deed6b34cfc05df17794f4a52eeb26cf8928f7c1a0fb85
COPY requirements-narration-tts.lock.txt ./
RUN pip install --no-cache-dir --require-hashes -r requirements-narration-tts.lock.txt \
 && pip install --no-cache-dir --only-binary=:all: \
     "https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl#sha256=${SPACY_EN_WEB_SM_SHA256}"

COPY app/ ./app/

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
