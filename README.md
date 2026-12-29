# Video Conversion Service

[![CI](https://github.com/fabianwimberger/archive-video-av1/actions/workflows/ci.yml/badge.svg)](https://github.com/fabianwimberger/archive-video-av1/actions)
[![codecov](https://codecov.io/gh/fabianwimberger/archive-video-av1/branch/main/graph/badge.svg)](https://codecov.io/gh/fabianwimberger/archive-video-av1)
[![Docker](https://github.com/fabianwimberger/archive-video-av1/actions/workflows/docker-publish.yml/badge.svg)](https://github.com/fabianwimberger/archive-video-av1/pkgs/container/archive-video-av1)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

Self-hosted, web-based video conversion service running in Docker. It converts
video files to AV1 via SVT-AV1 with real-time progress tracking, batch
processing and a browser UI. See the
[documentation](https://fabianwimberger.github.io/archive-video-av1/) for
installation, presets, configuration, distributed processing and licenses.

| Desktop | Mobile |
|---------|--------|
| <img src="assets/screenshot-desktop.png" alt="Desktop web UI" width="720"> | <img src="assets/screenshot-mobile.png" alt="Mobile web UI" width="260"> |

## Quick Start

```bash
git clone https://github.com/fabianwimberger/archive-video-av1.git
cd archive-video-av1
# set your library in docker-compose.yml: /path/to/your/videos:/videos
docker compose up -d
```

Open `http://localhost:8000`. The pre-built image runs on AMD64 and ARM64 and
ships a generic FFmpeg build. See
[Installation](https://fabianwimberger.github.io/archive-video-av1/getting-started/install/)
for the standalone `docker run` command and image tags.

### Build from source

`make build` compiles FFmpeg with PGO, LTO and `-march=native` for the host it
runs on:

```bash
cp docker-compose.override.yml.example docker-compose.override.yml   # set your video path here
make build
make up
```

See [Build from source](https://fabianwimberger.github.io/archive-video-av1/getting-started/build/)
for the PGO samples context and build options.

## How It Works

```text
.mkv/.mp4 -> job queue -> crop + stream selection -> SVT-AV1 || loudnorm Opus -> mkvmerge -> <name>_conv.mkv
                                                    \-> AV1 sources are skipped
```

Outputs are published only after successful finalization and a duration check;
existing outputs are never overwritten. Settings live on the Settings page, with
environment overrides described in
[Configuration](https://fabianwimberger.github.io/archive-video-av1/guide/configuration/).
Several LAN nodes can share one queue through
[Distributed processing](https://fabianwimberger.github.io/archive-video-av1/guide/distributed/).

> **Security**: No built-in authentication — keep it on a trusted network or
> behind a reverse proxy with auth. See
> [Security](https://fabianwimberger.github.io/archive-video-av1/project/security/).

## License

MIT License — see [LICENSE](LICENSE),
[Licenses](https://fabianwimberger.github.io/archive-video-av1/project/licenses/)
and [DOCKER_LICENSES.md](DOCKER_LICENSES.md).
