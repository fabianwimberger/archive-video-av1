---
icon: lucide/house
hide:
  - navigation
  - toc
  - path
---

<div class="hero" markdown>
<div class="hero__text" markdown>

# Shrink your video library to AV1

A web app for your own server. Pick files in the browser, queue them and watch SVT-AV1 work through them.

[Get started](getting-started/install.md){ .md-button .md-button--primary }
[How it works](guide/how-it-works.md){ .md-button }

</div>
<div class="hero__media">
<video class="only-light" src="assets/demo-light.mp4" poster="assets/poster-light.webp" autoplay muted loop playsinline controls aria-label="docker compose up in a terminal, then two videos are converted in the browser, appear in the history and ls lists the new _conv.mkv files"></video>
<video class="only-dark" src="assets/demo-dark.mp4" poster="assets/poster-dark.webp" autoplay muted loop playsinline controls aria-label="docker compose up in a terminal, then two videos are converted in the browser, appear in the history and ls lists the new _conv.mkv files"></video>
</div>
</div>

<div class="grid cards" markdown>

-   :lucide-monitor-smartphone: **Web UI**

    ---

    Browse files, manage the queue, search the history, retry jobs and follow progress live, on desktop or phone.

-   :lucide-film: **AV1 encoding**

    ---

    SVT-AV1 through FFmpeg with 8-point crop detection. Video that is already AV1 is copied, not re-encoded.

-   :lucide-audio-lines: **Audio**

    ---

    Two-pass loudness normalization to Opus stereo, with configurable audio and subtitle track selection.

-   :lucide-sliders-horizontal: **Presets**

    ---

    Default, Animated, Grainy, Very Grainy and your own. Auto speed and Auto grain suggest settings for a file.

-   :lucide-network: **Several machines**

    ---

    Nodes on your LAN can share one queue.

-   :lucide-shield-check: **Originals stay**

    ---

    Results are checked before they appear and never overwrite a file. Originals are deleted only when you say so.

</div>

## Quick start

```bash
git clone https://github.com/fabianwimberger/archive-video-av1.git
cd archive-video-av1
# in docker-compose.yml, set your library: /path/to/your/videos:/videos
docker compose up -d
```

Open `http://localhost:8000`. Details are under [Installation](getting-started/install.md).

!!! warning "No login"
    Anyone who reaches the port can queue jobs and delete files. Keep it on a trusted network or behind a reverse proxy with authentication.

## A closer look

=== "Queue"

    ![Queue with one job encoding and more waiting](assets/queue-light.webp#only-light)
    ![Queue with one job encoding and more waiting](assets/queue-dark.webp#only-dark)

=== "History"

    ![History of finished jobs with sizes](assets/history-light.webp#only-light)
    ![History of finished jobs with sizes](assets/history-dark.webp#only-dark)

=== "Phone"

    ![Queue on a phone](assets/phone-light.webp#only-light){ .phone }
    ![Queue on a phone](assets/phone-dark.webp#only-dark){ .phone }

<p class="fine">Screenshots and video show a real run on generated test videos, with waiting time cut.</p>
