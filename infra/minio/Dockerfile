# MinIO không còn phát hành image trên Docker Hub/Quay -> tự build từ mã nguồn bằng `go install` ở đúng tag.
# Một image chứa cả `minio` (máy chủ) và `mc` (client, dùng cho minio-init).
#   docker build -t vin-day28/minio:RELEASE.2025-10-15T17-29-55Z infra/minio
ARG GO_IMAGE=golang:1.24-alpine
FROM ${GO_IMAGE} AS build
ARG MINIO_VERSION=RELEASE.2025-10-15T17-29-55Z
ARG MC_VERSION=RELEASE.2025-08-13T08-35-41Z
ENV CGO_ENABLED=0 GOBIN=/out GOFLAGS=-trimpath
# GOTOOLCHAIN=auto (mặc định) tự tải go1.24.8 nếu tag yêu cầu bản mới hơn
RUN apk add --no-cache git ca-certificates \
 && go install github.com/minio/minio@${MINIO_VERSION} \
 && go install github.com/minio/mc@${MC_VERSION}

FROM alpine:3.21
RUN apk add --no-cache ca-certificates curl tzdata \
 && adduser -D -u 10001 minio && mkdir -p /data && chown minio /data
COPY --from=build /out/minio /usr/local/bin/minio
COPY --from=build /out/mc /usr/local/bin/mc
USER minio
EXPOSE 9000 9001
VOLUME /data
ENTRYPOINT ["minio"]
CMD ["server", "/data", "--console-address", ":9001"]
