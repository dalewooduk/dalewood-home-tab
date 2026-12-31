# syntax=docker/dockerfile:1
# Multi-arch image for Dalewood Home Tab (linux/amd64 and linux/arm64).
# TARGETARCH is set by BuildKit. On a plain docker build it falls back to uname.
# Build stages run on BUILDPLATFORM so Go cross-compiles and go2rtc is fetched
# without emulating the target CPU.

FROM --platform=$BUILDPLATFORM golang:1.22-bookworm AS gobuild
ARG TARGETARCH
WORKDIR /src
COPY camera/go.mod camera/go.sum ./camera/
WORKDIR /src/camera
RUN go mod download
WORKDIR /src
COPY camera/ ./camera/
WORKDIR /src/camera
RUN set -eux; \
    arch="${TARGETARCH:-}"; \
    if [ -z "$arch" ]; then \
      case "$(uname -m)" in \
        x86_64) arch=amd64 ;; \
        aarch64|arm64) arch=arm64 ;; \
        *) echo "unsupported architecture: $(uname -m)"; exit 1 ;; \
      esac; \
    fi; \
    CGO_ENABLED=0 GOOS=linux GOARCH="$arch" go build -trimpath -ldflags="-s -w" -o /out/dalewood-cameras ./cmd/dalewood

FROM --platform=$BUILDPLATFORM debian:bookworm-slim AS go2rtc
ARG TARGETARCH
ARG GO2RTC_VERSION=1.10.0
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
RUN set -eux; \
    arch="${TARGETARCH:-}"; \
    if [ -z "$arch" ]; then \
      case "$(uname -m)" in \
        x86_64) arch=amd64 ;; \
        aarch64|arm64) arch=arm64 ;; \
        *) echo "unsupported architecture: $(uname -m)"; exit 1 ;; \
      esac; \
    fi; \
    case "$arch" in \
      amd64) asset="go2rtc_linux_amd64"; sum="4446615151954aa0dd107f69f93cbc643058d891c685c02ac93c385c67c5b922" ;; \
      arm64) asset="go2rtc_linux_arm64"; sum="60cf1bd3fa7fe6fbcbcba94fc61fc628a7576b14e4b485609b68160c86900b58" ;; \
      *) echo "unsupported architecture: $arch"; exit 1 ;; \
    esac; \
    curl -fsSL -o /go2rtc "https://github.com/AlexxIT/go2rtc/releases/download/v${GO2RTC_VERSION}/${asset}"; \
    echo "$sum  /go2rtc" | sha256sum -c -; \
    chmod 755 /go2rtc

FROM python:3.12-slim-bookworm
LABEL org.opencontainers.image.source="https://github.com/dalewooduk/dalewood-home-tab" \
      org.opencontainers.image.title="Dalewood Home Tab" \
      org.opencontainers.image.description="Home dashboard for Dalewood Farm"
ENV PYTHONUNBUFFERED=1 \
    TZ=Europe/London \
    DALEWOOD_DOCKER=1 \
    DALEWOOD_HOST=0.0.0.0 \
    DALEWOOD_PORT=8090 \
    DALEWOOD_CONFIG=/config/config.json \
    DALEWOOD_CAMERAS=http://127.0.0.1:8787 \
    DALEWOOD_GO2RTC=http://127.0.0.1:1984
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates tzdata ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir pillow \
    && ln -snf /usr/share/zoneinfo/$TZ /etc/localtime \
    && echo $TZ > /etc/timezone
WORKDIR /app
COPY VERSION ./
COPY dashboard/ ./dashboard/
COPY extension/ ./extension/
COPY --from=gobuild /out/dalewood-cameras /usr/local/bin/dalewood-cameras
COPY --from=go2rtc /go2rtc /usr/local/bin/go2rtc
COPY docker/entrypoint.sh /usr/local/bin/dalewood-entrypoint
RUN chmod 755 /usr/local/bin/dalewood-cameras /usr/local/bin/go2rtc /usr/local/bin/dalewood-entrypoint \
    && mkdir -p /config
VOLUME ["/config"]
EXPOSE 8090
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8090/api/health', timeout=3).read()"
ENTRYPOINT ["/usr/local/bin/dalewood-entrypoint"]
