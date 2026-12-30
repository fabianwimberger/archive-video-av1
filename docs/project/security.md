---
icon: lucide/shield
---

# Security

The repository's [SECURITY.md](https://github.com/fabianwimberger/archive-video-av1/blob/main/SECURITY.md)
is the authoritative policy. Only the latest release on `main` is actively
supported with security updates. Report vulnerabilities privately as described
there, not in a public issue.

## Network exposure

The service has no built-in authentication. Run it on a trusted network or
behind a reverse proxy with authentication. Bind to `127.0.0.1:8000:8000` to
restrict access to localhost.

Distributed processing extends the queue across LAN peers; only enable it on a
trusted network. See [Distributed processing](../guide/distributed.md).

## Originals cleanup

Originals are deleted only when you choose to, and only with a matching conversion record. See [Output safety](../guide/how-it-works.md#output-safety).
