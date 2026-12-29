---
icon: lucide/house
---

# Video Conversion Service

A self-hosted, web-based video conversion service running in Docker. It converts
video files to AV1 via SVT-AV1 with real-time progress tracking, batch
processing, and a browser UI.

## Background

AV1 saves 30-50% on file size versus H.264, but encoding is slow and most tools
are CLI-only. This runs SVT-AV1 behind a browser UI so batch jobs can be queued,
watched, and retried without shell access. Presets cover live-action, animated,
and grainy sources.

| Desktop | Mobile |
|---------|--------|
| <img src="assets/screenshot-desktop.png" alt="Desktop web UI" width="720"> | <img src="assets/screenshot-mobile.png" alt="Mobile web UI" width="260"> |

## Features

- **Responsive web UI** with file browsing, queue controls, history filters, and real-time progress via WebSocket
- **AV1 encoding** using SVT-AV1 with FFmpeg (the pre-built image is a generic, portable build; source builds can enable PGO and `-march=native`)
- **Batch processing** with sequential job queue
- **Distributed processing** with opt-in LAN peer discovery and remote job delegation
- **Persistent** — conversion history, custom presets, and queue state survive restarts
- **Conversion presets** — Default, Animated, Grainy, Very Grainy, and custom presets
- **Automatic crop detection** (consensus-based, 8-point sampling)
- **Two-pass audio normalization** (loudnorm, Opus stereo output)
- **Settings page** for track and language selection, output file owner, cluster mode and history retention
- **Skips re-encoding** if source is already AV1
- **History view** with filtering, search, retry, and per-job settings inspection
- **Auto Speed / Auto Grain** — analyzes the selected file and suggests a preset or grain settings
- **Cleanup of originals** — delete a source once its conversion is recorded and the sizes still match

## Quick start

```bash
git clone https://github.com/fabianwimberger/archive-video-av1.git
cd archive-video-av1
# set your library in docker-compose.yml: /path/to/your/videos:/videos
docker compose up -d
```

Open `http://localhost:8000`. The pre-built image runs on AMD64 and ARM64 and
ships a generic FFmpeg build. See [Installation](getting-started/install.md) for
the standalone `docker run` command and image tags, and
[Build from source](getting-started/build.md) for PGO and native builds.

## How it works

```mermaid
flowchart LR
    F[Files<br/>.mkv/.mp4] --> Q[Sequential<br/>job queue]
    Q --> C[Crop + stream<br/>selection]
    C --> V[SVT-AV1 video<br/>parallel with loudnorm Opus]
    V --> M[mkvmerge]
    M --> O[&lt;name&gt;_conv.mkv]
```

Outputs are published only after successful finalization and a duration check,
and existing outputs are never overwritten. See
[How it works](guide/how-it-works.md) for the full pipeline and cleanup rules.

## Documentation

- [Installation](getting-started/install.md)
- [Build from source](getting-started/build.md)
- [How it works](guide/how-it-works.md)
- [Presets](guide/presets.md)
- [Configuration](guide/configuration.md)
- [Distributed processing](guide/distributed.md)
- [Contributing](project/contributing.md)
- [Security](project/security.md)
- [Licenses](project/licenses.md)
