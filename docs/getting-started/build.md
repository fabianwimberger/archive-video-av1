---
icon: lucide/hammer
---

# Build from source

`make build` compiles FFmpeg with PGO, LTO and `-march=native` for the host it runs on.

PGO trains on your own `.mkv` files in `sample/`, which starts empty. The [sample guide](https://github.com/fabianwimberger/archive-video-av1/blob/main/sample/README.md) says what to put there.

## 1. Get the code and set your library

```bash
git clone https://github.com/fabianwimberger/archive-video-av1.git
cd archive-video-av1
cp docker-compose.override.yml.example docker-compose.override.yml # (1)!
```

1.  Set your video path in the copy.

## 2. Build and start

=== "With PGO"

    Add samples to `sample/` first. Without them the build stops.

    ```bash
    make build
    make up
    ```

=== "Without PGO"

    ```bash
    make build ENABLE_PGO=false
    make up
    ```

## Build options

The Makefile defaults are below. Override them as `make` arguments or environment variables.

| Variable | Default |
|---|---|
| `ENABLE_PGO` | `true` |
| `ENABLE_LTO` | `true` |
| `ARCH_FLAGS` | `-march=native` |

??? info "Building without make"

    The samples reach the build as the named build context `samples`, which `make` supplies. A plain `docker build` or `docker compose build` runs without them:

    - with `ENABLE_PGO=false` it builds a standard image
    - with `ENABLE_PGO=true` it stops and asks for `--build-context samples=./sample`

## Cluster builds

For a cluster node, put node-specific ports or networking in `docker-compose.cluster.yml` and use `make node-build`, `make node-up`, `make node-recreate` and `make node-down`. See [Distributed processing](../guide/distributed.md).
