---
icon: lucide/download
---

# Installation

You need Docker. The image runs on AMD64 and ARM64 and ships a generic FFmpeg build.

## 1. Start the app

=== "Docker Compose"

    ```bash
    git clone https://github.com/fabianwimberger/archive-video-av1.git
    cd archive-video-av1
    # in docker-compose.yml, set your library: /path/to/your/videos:/videos
    docker compose up -d
    ```

=== "Docker run"

    ```bash
    docker run -d \
      --name convert-service \
      --restart unless-stopped \
      -p 8000:8000 \
      -v /path/to/your/videos:/videos \ # (1)!
      -v archive-video-av1-data:/app/data \ # (2)!
      ghcr.io/fabianwimberger/archive-video-av1:latest
    ```

    1.  Your video library. Converted files are written next to the sources.
    2.  Database with history, presets and settings. Back up this volume.

=== "From source"

    Follow [Build from source](build.md).

## 2. Convert a file

Open `http://localhost:8000`, pick files on the **Convert** page, choose a preset and start the conversion.

<figure markdown="span">
  ![Convert page with the file browser and preset settings](../assets/dashboard-light.webp#only-light)
  ![Convert page with the file browser and preset settings](../assets/dashboard-dark.webp#only-dark)
  <figcaption>The Convert page with generated test videos</figcaption>
</figure>

!!! warning "No login"
    Bind the port to your local network or put the app behind an authenticating reverse proxy. See [Security](../project/security.md).

??? info "Image tags"

    | Tag | Points to |
    |---|---|
    | `latest` | Newest release |
    | `X.Y.Z`, `X.Y`, `X` | A release, without the `v` prefix |
    | `main` | Latest build of the `main` branch |
    | short commit SHA | One specific commit |
