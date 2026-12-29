---
icon: lucide/git-pull-request
---

# Contributing

The repository files are authoritative:
[CONTRIBUTING.md](https://github.com/fabianwimberger/archive-video-av1/blob/main/CONTRIBUTING.md)
covers issues, branches, commit conventions and licensing.

## Local checks

Install the project with its development tools (needs
[uv](https://docs.astral.sh/uv/)):

```bash
uv sync --extra dev
make lint
make test
.venv/bin/python -m mypy backend/
```

Run `make format` to format Python files. For UI changes, check both a desktop
viewport and a phone-sized viewport before opening the PR.

## Documentation site

The site is built with Zensical from `docs/` and configured in `zensical.toml`.
For documentation changes, build it with strict warnings as errors:

```bash
uvx --from zensical==0.1.8 zensical build --clean --strict
```

The [Documentation workflow](https://github.com/fabianwimberger/archive-video-av1/blob/main/.github/workflows/docs.yml)
builds the site and deploys it to GitHub Pages from `main`.
