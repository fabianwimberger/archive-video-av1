# archive-video-av1

[![CI](https://github.com/fabianwimberger/archive-video-av1/actions/workflows/ci.yml/badge.svg)](https://github.com/fabianwimberger/archive-video-av1/actions)
[![codecov](https://codecov.io/gh/fabianwimberger/archive-video-av1/branch/main/graph/badge.svg)](https://codecov.io/gh/fabianwimberger/archive-video-av1)
[![Docker](https://github.com/fabianwimberger/archive-video-av1/actions/workflows/docker-publish.yml/badge.svg)](https://github.com/fabianwimberger/archive-video-av1/pkgs/container/archive-video-av1)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Self-hosted web app that converts your video files to AV1 with SVT-AV1, running in Docker.

**[Documentation](https://fabianwimberger.github.io/archive-video-av1/)** · [Releases](https://github.com/fabianwimberger/archive-video-av1/releases)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/demo-dark.gif">
  <img alt="docker compose up in a terminal, then two videos are converted in the browser, appear in the history and ls lists the new _conv.mkv files" src="assets/demo-light.gif" width="960">
</picture>

*Real run on generated test videos, waiting time cut.*

> [!WARNING]
> There is no login. Keep the app on a trusted network or behind a reverse proxy with authentication.

## Quick Start

```bash
git clone https://github.com/fabianwimberger/archive-video-av1.git
cd archive-video-av1
# in docker-compose.yml, set your library: /path/to/your/videos:/videos
docker compose up -d
```

Open `http://localhost:8000`. The image runs on AMD64 and ARM64. To compile FFmpeg for your own CPU, see [Build from source](https://fabianwimberger.github.io/archive-video-av1/getting-started/build/).

## How It Works

```mermaid
flowchart LR
    A([video files<br/>.mkv, .mp4]):::ext --> B[queue<br/>one job at a time]
    B --> C[encode<br/>SVT-AV1 and Opus]
    C --> D[check<br/>duration]
    D --> E([new file<br/>name_conv.mkv]):::out
    classDef default fill:#868d8614,stroke:#868d86
    classDef ext stroke:#868d86,stroke-dasharray:4 3
    classDef out fill:#2f9d9566,stroke:#2f9d95
```

The result is written next to the source, and an existing file is never overwritten. Originals stay until you delete them. Several machines can [share one queue](https://fabianwimberger.github.io/archive-video-av1/guide/distributed/).

## License

MIT, see [LICENSE](LICENSE). The Docker image contains third-party software under other licenses, listed in [DOCKER_LICENSES.md](DOCKER_LICENSES.md).
