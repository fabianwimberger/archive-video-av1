---
icon: lucide/settings
---

# Configuration

Settings are managed on the Settings page and stored in the SQLite database. An
environment variable of the same name wins and locks the field read-only;
otherwise the stored value is used, then the built-in default.

## Settings page

| Section | Settings | Takes effect |
|---------|----------|--------------|
| Tracks and languages | Audio and subtitle track mode, preferred language lists | Next job |
| Output files | Fallback file mode, file owner UID and GID | Next job |
| Cluster | Distributed mode, node name, public URL, leader URL, peers, node ID | After a restart |
| Maintenance | History retention in days and rows, log level | Log level immediately, retention on the next cleanup pass |

The node ID is taken from the hostname on first start, stored in the database
and shown read-only, so a recreated container keeps it.

Track selection defaults to German > English > first available.

## Environment-only variables

| Variable | Default | Description |
|----------|---------|-------------|
| `SOURCE_MOUNT` | `/videos` | Mount point for source video files |
| `TEMP_DIR` | `/app/temp` | Temporary directory for in-progress conversions |
| `DATABASE_PATH` | `/app/data/app.db` | SQLite database path (persistent) |
| `TZ` | `UTC` | Container timezone |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Allowed browser origins |

Cluster tuning variables are described in
[Distributed processing](distributed.md#environment-variables).
