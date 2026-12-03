#!/usr/bin/env python3
"""
Script to detect and fix metadata inconsistencies in video files.
Remuxes files with incorrect metadata using ffmpeg -c copy (no re-encoding).
"""

import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional, Dict, Any


def get_file_info(file_path: Path) -> Optional[Dict[str, Any]]:
    """Get video file information using ffprobe and verify metadata consistency."""
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "quiet",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                str(file_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )

        data = json.loads(result.stdout)
        format_info = data.get("format", {})
        streams = data.get("streams", [])

        duration = float(format_info.get("duration", 0))
        if not math.isfinite(duration) or duration <= 0:
            return None

        actual_file_size = file_path.stat().st_size

        total_stream_bitrate = 0
        stream_details = []

        for stream in streams:
            codec_type = stream.get("codec_type", "unknown")
            codec_name = stream.get("codec_name", "unknown")
            tags = stream.get("tags", {})
            bps_tag = int(tags.get("BPS", 0))

            stream_details.append(
                {"type": codec_type, "codec": codec_name, "bps": bps_tag}
            )

            total_stream_bitrate += bps_tag

        if total_stream_bitrate > 0:
            expected_file_size = int((total_stream_bitrate * duration) / 8)
        else:
            expected_file_size = 0

        has_issue = False
        issues = []

        if expected_file_size == 0:
            has_issue = True
            issues.append("Missing BPS tags in stream metadata")
        else:
            diff_percent = (
                abs(expected_file_size - actual_file_size) / actual_file_size * 100
            )

            # The 5% tolerance covers container overhead.
            if diff_percent > 5.0:
                has_issue = True
                issues.append(
                    f"Metadata size mismatch: {diff_percent:.1f}% difference\n"
                    f"      Expected from metadata: {format_size(expected_file_size)}\n"
                    f"      Actual file size:       {format_size(actual_file_size)}"
                )

        return {
            "has_issue": has_issue,
            "issues": issues,
            "duration": duration,
            "actual_size": actual_file_size,
            "expected_size": expected_file_size,
            "stream_details": stream_details,
        }

    except (
        subprocess.CalledProcessError,
        json.JSONDecodeError,
        KeyError,
        OSError,
        TypeError,
        ValueError,
    ):
        # Malformed duration/BPS metadata must not stop the scan.
        return None


def format_size(size: int) -> str:
    if size >= 1_073_741_824:  # 1 GiB
        return f"{size / 1_073_741_824:.2f} GiB"
    elif size >= 1_048_576:  # 1 MiB
        return f"{size / 1_048_576:.2f} MiB"
    elif size >= 1024:  # 1 KiB
        return f"{size / 1024:.2f} KiB"
    else:
        return f"{size} bytes"


def read_duration(file_path: Path) -> Optional[float]:
    """Container duration in seconds, or None when it cannot be read."""
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(file_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
    except (subprocess.CalledProcessError, OSError):
        return None
    try:
        duration = float(result.stdout.strip())
    except ValueError:
        return None
    if not math.isfinite(duration) or duration <= 0:
        return None
    return duration


def _remove_temp(path: Path) -> None:
    """Cleanup must never mask the error that caused it."""
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        print(f"    Could not remove temporary file {path.name}: {exc}")


def _preserve_file_metadata(source: Path, target: Path) -> None:
    stat = source.stat()
    try:
        os.chmod(target, stat.st_mode & 0o7777)
    except OSError as exc:
        print(f"    Could not set file mode: {exc}")
    try:
        os.chown(target, stat.st_uid, stat.st_gid)
    except OSError as exc:
        print(f"    Could not set file owner: {exc}")


# A stream copy keeps timestamps; only container rounding may differ.
DURATION_TOLERANCE_SECONDS = 0.5


def remux_file(file_path: Path, dry_run: bool = False) -> bool:
    """Remux file to fix metadata."""
    if dry_run:
        print("    [DRY RUN] Would remux to fix metadata")
        return True

    # Fail closed: without both durations the copy cannot be verified.
    source_duration = read_duration(file_path)
    if source_duration is None:
        print("    Could not read the source duration; keeping the original")
        return False

    try:
        descriptor, temp_name = tempfile.mkstemp(
            dir=file_path.parent,
            prefix=f".{file_path.stem}_remux.",
            suffix=file_path.suffix,
        )
    except OSError as exc:
        print(f"    Could not create a temporary file: {exc}")
        return False
    os.close(descriptor)
    temp_file = Path(temp_name)

    try:
        print("    Remuxing to fix metadata...")

        # mkvmerge recomputes the BPS statistics tags; other containers go through ffmpeg.
        if file_path.suffix.lower() == ".mkv":
            result = subprocess.run(
                ["mkvmerge", "-o", str(temp_file), str(file_path)],
                capture_output=True,
                text=True,
            )
        else:
            result = subprocess.run(
                [
                    "ffmpeg",
                    "-i",
                    str(file_path),
                    "-c",
                    "copy",
                    "-map",
                    "0",
                    "-y",
                    str(temp_file),
                ],
                capture_output=True,
                text=True,
            )

        if result.returncode != 0:
            error_msg = result.stderr if result.stderr else result.stdout
            print(f"    Remux failed: {error_msg[:200]}")
            return False

        # The exit code alone is not proof: verify the copy before replacing.
        if not temp_file.exists() or temp_file.stat().st_size == 0:
            print("    Remux produced no output; keeping the original")
            return False
        remuxed_duration = read_duration(temp_file)
        if remuxed_duration is None:
            print("    Remux output is not readable; keeping the original")
            return False
        if abs(source_duration - remuxed_duration) > DURATION_TOLERANCE_SECONDS:
            print(
                f"    Remux duration mismatch: {source_duration:.3f}s -> "
                f"{remuxed_duration:.3f}s; keeping the original"
            )
            return False

        _preserve_file_metadata(file_path, temp_file)
        temp_file.replace(file_path)
        print("    Fixed")
        return True

    except Exception as e:
        print(f"    Error: {e}")
        return False

    finally:
        # Only the file this invocation created is removed.
        _remove_temp(temp_file)


def scan_and_fix(
    root_dir: Path,
    extensions: tuple = (".mkv", ".mp4", ".avi", ".mov", ".webm"),
    dry_run: bool = False,
):
    """Scan directory recursively and fix files with metadata issues."""

    print(f"Scanning: {root_dir}")
    print(f"Mode: {'DRY RUN' if dry_run else 'LIVE - will modify files'}")
    print("=" * 80)

    video_files = []
    for ext in extensions:
        video_files.extend(root_dir.rglob(f"*{ext}"))

    if not video_files:
        print("No video files found.")
        return

    print(f"Found {len(video_files)} video files.\n")

    files_checked = 0
    files_with_issues = 0
    files_fixed = 0
    files_failed = 0

    for file_path in sorted(video_files):
        files_checked += 1

        try:
            display_path = file_path.relative_to(root_dir)
        except ValueError:
            display_path = file_path

        info = get_file_info(file_path)
        if info is None:
            print(f"[{files_checked}/{len(video_files)}] {display_path}")
            print("  Could not read file info")
            continue

        if info["has_issue"]:
            files_with_issues += 1
            print(f"\n[{files_checked}/{len(video_files)}] {display_path}")
            print("  Metadata issues detected:")
            for issue in info["issues"]:
                print(f"    - {issue}")

            if remux_file(file_path, dry_run):
                files_fixed += 1
            else:
                files_failed += 1

    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)
    print(f"Files checked:       {files_checked}")
    print(f"Issues found:        {files_with_issues}")
    if not dry_run:
        print(f"Successfully fixed:  {files_fixed}")
        print(f"Failed to fix:       {files_failed}")
    else:
        print(f"Would fix:           {files_with_issues}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Detect and fix metadata inconsistencies in video files"
    )
    parser.add_argument(
        "directory", type=Path, help="Root directory to scan (scans all subdirectories)"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Only detect issues without fixing them"
    )
    parser.add_argument(
        "--extensions",
        nargs="+",
        default=[".mkv", ".mp4", ".avi", ".mov", ".webm"],
        help="Video file extensions to check (default: .mkv .mp4 .avi .mov .webm)",
    )

    args = parser.parse_args()

    if not args.directory.exists():
        print(f"Error: Directory does not exist: {args.directory}")
        sys.exit(1)

    if not args.directory.is_dir():
        print(f"Error: Not a directory: {args.directory}")
        sys.exit(1)

    try:
        scan_and_fix(args.directory, tuple(args.extensions), args.dry_run)
    except KeyboardInterrupt:
        print("\n\nInterrupted by user.")
        sys.exit(1)
