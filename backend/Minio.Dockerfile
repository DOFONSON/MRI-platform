FROM golang:1.25-bookworm AS build
ENV CGO_ENABLED=0 GOMAXPROCS=2
RUN go install -p 2 github.com/minio/minio@RELEASE.2025-10-15T17-29-55Z
RUN go install -p 2 github.com/minio/mc@RELEASE.2025-08-13T08-35-41Z

FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10002 storage \
    && useradd --system --uid 10002 --gid storage storage \
    && install -d -o storage -g storage /data
COPY --from=build /go/bin/minio /go/bin/mc /usr/local/bin/
ENV MC_CONFIG_DIR=/tmp/mc MINIO_BROWSER=off
USER storage
CMD ["minio", "server", "/data"]

