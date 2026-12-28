# syntax=docker/dockerfile:1

# doit's page: Caddy serving the built page, and passing /api to the service
# under the compose stack. The build context is the repository root, because
# the page's field help is read from schemas/ at build. Dockerfile.dockerignore
# admits only web/ and schemas/.

# The Node major .nvmrc names, because npm's lockfile format changes between majors.
FROM node:24-alpine AS builder

WORKDIR /build/web

# Dependencies first, in a layer of their own, so a source change reuses it.
COPY web/package.json web/package-lock.json web/.npmrc ./
RUN npm ci --no-audit --no-fund

COPY schemas/ /build/schemas/
COPY web/ ./
RUN npm run build


# Caddy compiled from its release's source. A released Caddy binary keeps the
# Go and the modules it was built with until upstream's next release, so an
# advisory against either stays in the image for as long as upstream waits.
# This stage builds that release with a current Go, and raises the modules
# named in go get to their patched versions.
FROM golang:1.26.12-alpine AS caddy-builder

WORKDIR /caddy

RUN printf '%s\n' \
      'package main' \
      'import (' \
      '    caddycmd "github.com/caddyserver/caddy/v2/cmd"' \
      '    _ "github.com/caddyserver/caddy/v2/modules/standard"' \
      ')' \
      'func main() { caddycmd.Main() }' > main.go \
 && go mod init caddy \
 && go get github.com/caddyserver/caddy/v2@v2.11.9 \
      golang.org/x/net@v0.64.0 \
      github.com/klauspost/compress@v1.20.2 \
 && go mod tidy \
 && CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /caddy/caddy .


# The base names the Caddy minor the binary above is built from.
FROM caddy:2.11-alpine

LABEL org.opencontainers.image.source="https://github.com/datapointchris/doit" \
      org.opencontainers.image.description="doit's page: the documents a person edits, served by Caddy" \
      org.opencontainers.image.licenses="MIT"

# The copied binary carries no file capability, and needs none to bind 8080.
COPY --from=caddy-builder /caddy/caddy /usr/bin/caddy
COPY --from=builder /build/web/dist /srv
COPY web/Caddyfile.docker /etc/caddy/Caddyfile

# The base tag's own packages trail the fixes its Alpine branch has published
# since, so the image upgrades them at build.
#
# Caddy writes its instance id under /data and reads /config. A cluster mounts
# both writable over a read-only root, and anywhere else the image's own copies
# have to be writable by the process.
RUN apk upgrade --no-cache \
 && chown 10050:10050 /data /config

# A numeric uid, so a cluster's runAsNonRoot can check it. deploy/app/web.yaml names it too.
USER 10050:10050
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD ["wget", "-qO-", "http://localhost:8080/health"]

CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
