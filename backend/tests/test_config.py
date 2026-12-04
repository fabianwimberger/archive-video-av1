"""Tests for temp-directory cleanup."""

import pytest

from app.config import Settings, settings


@pytest.fixture
def mounts(tmp_path, monkeypatch):
    temp = tmp_path / "temp"
    source = tmp_path / "videos"
    for directory in (temp, source):
        directory.mkdir()
    monkeypatch.setattr(settings, "TEMP_DIR", str(temp))
    monkeypatch.setattr(settings, "SOURCE_MOUNT", str(source))
    return temp, source


def test_clean_temp_dir_removes_only_conversion_work_directories(mounts):
    temp, _source = mounts
    work = temp / "conversion.AbCd1234"
    work.mkdir()
    (work / "video.tmp").write_bytes(b"partial")
    (temp / "notes.txt").write_text("keep me")
    (temp / "uploads").mkdir()
    link = temp / "conversion.link"
    link.symlink_to(temp / "uploads")

    settings.clean_temp_dir()

    assert not work.exists()
    assert (temp / "notes.txt").read_text() == "keep me"
    assert (temp / "uploads").is_dir()
    assert link.is_symlink()


@pytest.mark.parametrize("inside", [False, True])
def test_clean_temp_dir_refuses_a_path_that_overlaps_the_source_mount(
    mounts, monkeypatch, inside
):
    _temp, source = mounts
    nested = source / "nested"
    nested.mkdir()
    target = nested if inside else source
    monkeypatch.setattr(settings, "TEMP_DIR", str(target))
    work = target / "conversion.leftover"
    work.mkdir()

    settings.clean_temp_dir()

    assert work.is_dir()


def test_clean_temp_dir_refuses_a_temp_dir_that_contains_the_source_mount(
    mounts, monkeypatch
):
    temp, _source = mounts
    # A parent of the source mount is as dangerous as the mount itself.
    monkeypatch.setattr(settings, "TEMP_DIR", str(temp.parent))
    work = temp.parent / "conversion.leftover"
    work.mkdir()

    settings.clean_temp_dir()

    assert work.is_dir()


def test_startup_cleanup_keeps_unrelated_files(mounts, monkeypatch):
    temp, _source = mounts
    (temp / "user-data.bin").write_bytes(b"keep")
    monkeypatch.setattr(settings, "DATABASE_PATH", str(temp / "db" / "app.db"))

    # The fixture patches the module singleton, not the class defaults.
    Settings.ensure_directories(settings)

    assert (temp / "user-data.bin").exists()
    assert (temp / "db").is_dir()
