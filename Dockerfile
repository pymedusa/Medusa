# syntax=docker/dockerfile:1

# Python and Alpine versions
ARG PYTHON_VERSION=3.11
ARG ALPINE_VERSION=3.21
FROM python:${PYTHON_VERSION}-alpine${ALPINE_VERSION} AS builder

# Keep the toolchain independent of UnRAR versions and compiler options.
WORKDIR /unrar
RUN apk add --no-cache build-base curl linux-headers

ARG UNRAR_VERSION=7.1.6
RUN wget "https://www.rarlab.com/rar/unrarsrc-${UNRAR_VERSION}.tar.gz" \
      -O /tmp/unrar.tar.gz && \
    tar xf /tmp/unrar.tar.gz -C /unrar --strip-components=1 && \
    rm /tmp/unrar.tar.gz

# Declare build arguments where they are first needed so tuning a build does
# not invalidate the toolchain or source download.
ARG TARGETARCH
ARG CXXFLAGS
# Use all cores to compile, set JOBS=1 to disable
ARG JOBS
RUN \
  sed -i 's|LDFLAGS=-pthread|LDFLAGS=-pthread -static|' makefile && \
  if [ -z "$CXXFLAGS" ]; then \
    if [ "$TARGETARCH"x = "amd64"x ]; then \
      CXXFLAGS='-march=x86-64'; \
    elif [ "$TARGETARCH"x = "arm64"x ]; then \
      CXXFLAGS='-march=armv8-a+crypto+crc'; \
    elif [ "$TARGETARCH"x = "arm"x ]; then \
      CXXFLAGS='-march=armv7-a -mfloat-abi=hard -mfpu=neon'; \
    fi; \
  fi && \
  printf '\nCXXFLAGS += $(EXTRA_CXXFLAGS)\n' >> makefile && \
  make -j ${JOBS} EXTRA_CXXFLAGS="$CXXFLAGS"

# Final image
FROM python:${PYTHON_VERSION}-alpine${ALPINE_VERSION}
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN apk add --no-cache mediainfo p7zip ffmpeg libstdc++ patch
COPY --link --from=builder /unrar/unrar /usr/local/bin/

WORKDIR /app/medusa
COPY requirements.txt ./
RUN apk add --no-cache --virtual .python-build-deps build-base libffi-dev openssl-dev cargo && \
    PBR_VERSION=0.1.0 pip install --no-cache-dir -r requirements.txt && \
    apk del .python-build-deps
COPY medusa/patches/ ./medusa/patches/
COPY runscripts/apply_dependency_patches.py ./runscripts/
RUN python runscripts/apply_dependency_patches.py
# Built themes change less often than application code.
COPY --link themes/ ./themes/
COPY --link medusa/ ./medusa/
COPY --link runscripts/ ./runscripts/
COPY --link docs/ ./docs/
COPY --link *.py *.txt *.md *.toml *.cfg *.ini *.json *.lock \
    MANIFEST.in .codecov.yml .editorconfig .yarnrc ./

EXPOSE 8081
VOLUME /config /downloads /tv /anime
ENTRYPOINT ["runscripts/init.docker"]

# CI changes these on every build. Keep them after all filesystem layers.
ARG GIT_BRANCH
ARG GIT_COMMIT
ARG BUILD_DATE
LABEL maintainer="pymedusa"
LABEL build_version="Branch: ${GIT_BRANCH} | Commit: ${GIT_COMMIT} | Build-Date: ${BUILD_DATE}"
ENV MEDUSA_COMMIT_BRANCH=$GIT_BRANCH \
    MEDUSA_COMMIT_HASH=$GIT_COMMIT
