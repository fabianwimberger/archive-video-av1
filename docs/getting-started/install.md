---
icon: lucide/download
---

# Installation

## Docker Compose

```bash
git clone https://github.com/fabianwimberger/archive-video-av1.git
cd archive-video-av1
# set your library in docker-compose.yml: /path/to/your/videos:/videos
docker compose up -d
```

Open `http://localhost:8000`.

The pre-built image runs on AMD64 and ARM64 and ships a generic FFmpeg build.
Tags: `latest`, `main`, `vX.Y.Z`, `vX.Y`, `vX`, and the short commit SHA.

## Docker run

```bash
docker run -d \
  --name convert-service \
  --restart unless-stopped \
  -p 8000:8000 \
  -v /path/to/your/videos:/videos \
  -v archive-video-av1-data:/app/data \
  ghcr.io/fabianwimberger/archive-video-av1:latest
```

The library is mounted at `/videos` and persistent data at `/app/data` by
default. Settings and environment overrides are described in
[Configuration](../guide/configuration.md).

## Build from source

`make build` compiles FFmpeg with PGO, LTO and `-march=native` for the host it
runs on:

```bash
cp docker-compose.override.yml.example docker-compose.override.yml   # set your video path here
make build
make up
```

The PGO training videos in `sample/` reach the build as the named build context
`samples`, and `make` supplies it. A plain `docker build` or
`docker compose build` runs without them: with `ENABLE_PGO` off it builds a
standard image, and with PGO on it stops with a message asking for
`--build-context samples=./sample`. See
[Build from source](build.md) for build options and details.

## Security

The service has no built-in authentication. Bind it to the local network or put
it behind an authenticating reverse proxy. See [Security](../project/security.md).
