---
icon: lucide/hammer
---

# Build from source

`make build` compiles FFmpeg with PGO, LTO and `-march=native` for the host it
runs on:

```bash
cp docker-compose.override.yml.example docker-compose.override.yml   # set your video path here
make build
make up
```

The pre-built Docker image is a generic, portable build. Building from source
enables PGO, LTO and native CPU tuning for the machine that runs the service.

## Build context and PGO samples

The PGO training videos in `sample/` reach the build as the named build context
`samples`, and `make` supplies it. A plain `docker build` or
`docker compose build` runs without them:

- with `ENABLE_PGO=false` it builds a standard image
- with `ENABLE_PGO=true` it stops with a message asking for
  `--build-context samples=./sample`

The Makefile sets `ENABLE_PGO ?= true`, `ENABLE_LTO ?= true` and
`ARCH_FLAGS ?= -march=native`; pass them as `make` arguments or environment
variables to override the defaults, for example `make build ENABLE_PGO=false`.

## Cluster builds

For a cluster node, put node-specific ports or networking in
`docker-compose.cluster.yml` and use `make node-build`, `make node-up`,
`make node-recreate` and `make node-down`. See
[Distributed processing](../guide/distributed.md).
