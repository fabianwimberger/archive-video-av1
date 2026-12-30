---
icon: lucide/settings
---

# Configuration

Change settings on the Settings page; they are stored in the SQLite database. An environment variable of the same name wins and locks the field. Without either, the default applies.

## Settings page

| Variable | Default | Setting | Takes effect |
|---|---|---|---|
| `AUDIO_TRACK_MODE` | `preferred` | `preferred` or `all` audio tracks | Next job |
| `SUBTITLE_TRACK_MODE` | `preferred` | `preferred`, `all` or `none` | Next job |
| `PREFERRED_AUDIO_LANGUAGES` | `ger,deu,de,eng,en` | German, then English, else the first track | Next job |
| `PREFERRED_SUBTITLE_LANGUAGES` | `ger,deu,de,eng,en` | German, then English, else the first track | Next job |
| `OUTPUT_FILE_MODE` | `0644` | Used if the source file's mode cannot be copied | Next job |
| `PUID`, `PGID` | empty | Used if the source file's owner cannot be copied | Next job |
| `LOG_LEVEL` | `INFO` | Log level | Immediately |
| `JOB_HISTORY_RETENTION_DAYS` | `0` | History retention in days | Next cleanup pass |
| `JOB_HISTORY_MAX_ROWS` | `0` | History retention in rows | Next cleanup pass |

The cluster fields apply after a restart and are listed under [Distributed processing](distributed.md#environment-variables).

The node ID is taken from the hostname on first start, stored in the database and shown read-only, so a recreated container keeps it.

## Environment-only variables

| Variable | Default | Description |
|---|---|---|
| `SOURCE_MOUNT` | `/videos` | Mount point for source video files |
| `TEMP_DIR` | `/app/temp` | Temporary directory for running conversions |
| `DATABASE_PATH` | `/app/data/app.db` | SQLite database path (persistent) |
| `TZ` | `UTC` | Container timezone |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Allowed browser origins |
