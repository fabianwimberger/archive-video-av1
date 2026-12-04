"""Tests for the metadata repair script."""

import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import fix_metadata  # noqa: E402


class _Result:
    def __init__(self, stdout: str = "", stderr: str = "", returncode: int = 0):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


@pytest.mark.parametrize(
    "probe_output",
    [
        '{"format": {"duration": "N/A"}, "streams": []}',
        '{"format": {"duration": null}, "streams": []}',
        '{"format": {"duration": "inf"}, "streams": []}',
        '{"format": {"duration": "nan"}, "streams": []}',
        '{"format": {"duration": "-3"}, "streams": []}',
        (
            '{"format": {"duration": "12.5"}, "streams": ['
            '{"codec_type": "video", "codec_name": "h264", "tags": {"BPS": "unknown"}}]}'
        ),
    ],
)
def test_unusable_metadata_skips_the_file(monkeypatch, tmp_path, probe_output):
    video = tmp_path / "video.mkv"
    video.write_bytes(b"x")
    monkeypatch.setattr(
        fix_metadata.subprocess,
        "run",
        lambda *args, **kwargs: _Result(stdout=probe_output),
    )

    assert fix_metadata.get_file_info(video) is None


def _source(tmp_path):
    source = tmp_path / "movie.mkv"
    source.write_bytes(b"original")
    return source


def _temp_files(tmp_path):
    return list(tmp_path.glob(".*_remux.*"))


@pytest.mark.parametrize("probe_output", ["nan", "inf", "-inf", "0", "-5"])
def test_unusable_durations_are_rejected(monkeypatch, tmp_path, probe_output):
    video = tmp_path / "video.mkv"
    video.write_bytes(b"x")
    monkeypatch.setattr(
        fix_metadata.subprocess,
        "run",
        lambda *args, **kwargs: _Result(stdout=probe_output),
    )

    assert fix_metadata.read_duration(video) is None


def test_unknown_source_duration_keeps_the_original(monkeypatch, tmp_path):
    source = _source(tmp_path)
    monkeypatch.setattr(fix_metadata, "read_duration", lambda path: None)

    assert fix_metadata.remux_file(source) is False
    assert source.read_bytes() == b"original"
    assert _temp_files(tmp_path) == []


def test_remux_without_output_keeps_the_original(monkeypatch, tmp_path):
    source = _source(tmp_path)
    monkeypatch.setattr(
        fix_metadata.subprocess, "run", lambda *args, **kwargs: _Result()
    )
    monkeypatch.setattr(fix_metadata, "read_duration", lambda path: 10.0)

    assert fix_metadata.remux_file(source) is False
    assert source.read_bytes() == b"original"
    assert _temp_files(tmp_path) == []


def test_unreadable_remux_keeps_the_original(monkeypatch, tmp_path):
    source = _source(tmp_path)

    def fake_run(args, **kwargs):
        Path(args[2]).write_bytes(b"remuxed")
        return _Result()

    monkeypatch.setattr(fix_metadata.subprocess, "run", fake_run)
    monkeypatch.setattr(
        fix_metadata, "read_duration", lambda path: 10.0 if path == source else None
    )

    assert fix_metadata.remux_file(source) is False
    assert source.read_bytes() == b"original"
    assert _temp_files(tmp_path) == []


def test_duration_mismatch_keeps_the_original(monkeypatch, tmp_path):
    source = _source(tmp_path)

    def fake_run(args, **kwargs):
        Path(args[2]).write_bytes(b"remuxed")
        return _Result()

    monkeypatch.setattr(fix_metadata.subprocess, "run", fake_run)
    monkeypatch.setattr(
        fix_metadata,
        "read_duration",
        lambda path: 10.0 if path == source else 40.0,
    )

    assert fix_metadata.remux_file(source) is False
    assert source.read_bytes() == b"original"
    assert _temp_files(tmp_path) == []


def test_verified_remux_replaces_the_file_and_keeps_its_mode(monkeypatch, tmp_path):
    source = _source(tmp_path)
    source.chmod(0o640)

    def fake_run(args, **kwargs):
        Path(args[2]).write_bytes(b"remuxed")
        return _Result()

    monkeypatch.setattr(fix_metadata.subprocess, "run", fake_run)
    monkeypatch.setattr(fix_metadata, "read_duration", lambda path: 10.0)

    assert fix_metadata.remux_file(source) is True
    assert source.read_bytes() == b"remuxed"
    assert source.stat().st_mode & 0o777 == 0o640
    assert _temp_files(tmp_path) == []
