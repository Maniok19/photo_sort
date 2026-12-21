"""Tests for catalog.py."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

import catalog
import core
import sidecar


def make_jpeg(path: Path, date: str | None = None, size=(64, 64), color="red") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", size, color)
    if date:
        exif = img.getexif()
        exif.get_ifd(0x8769)[36867] = date
        img.save(path, exif=exif)
    else:
        img.save(path)
    return path


@pytest.fixture
def cat(tmp_path):
    c = catalog.Catalog(
        db_path=tmp_path / "catalog.sqlite3",
        thumbs_dir=tmp_path / "thumbs",
        trash_dir=tmp_path / "trash",
    )
    yield c
    c.close()


def test_scan_adds_and_is_incremental(cat, tmp_path):
    root = tmp_path / "photos"
    make_jpeg(root / "a.jpg", "2023:10:25 10:00:00", size=(80, 60))
    make_jpeg(root / "sub" / "b.jpg", "2022:01:02 03:04:05")
    make_jpeg(root / ".hidden.jpg")
    make_jpeg(root / "._apple.jpg")
    make_jpeg(root / core.TRASH_DIR / "c.jpg")

    stats = cat.scan(root)
    assert stats.added == 2 and stats.total == 2
    rows = cat.query()
    assert [r.name for r in rows] == ["a.jpg", "b.jpg"]  # taken_at desc
    a = next(r for r in rows if r.name == "a.jpg")
    assert a.width == 80 and a.height == 60
    assert a.taken_at == "2023-10-25 10:00:00"
    assert a.date_source == "exif"

    again = cat.scan(root)
    assert again.added == 0 and again.updated == 0 and again.missing == 0

    # Modify one file -> updated.
    make_jpeg(root / "a.jpg", "2023:10:25 10:00:00", size=(90, 60))
    mod = cat.scan(root)
    assert mod.updated == 1

    # Remove one -> missing, never deleted.
    (root / "sub" / "b.jpg").unlink()
    miss = cat.scan(root)
    assert miss.missing == 1
    assert cat.count(catalog.Filters(include_missing=True)) == 2
    assert cat.count() == 1


def test_scan_detects_move_and_keeps_id(cat, tmp_path):
    root = tmp_path / "photos"
    p = make_jpeg(root / "a.jpg")
    cat.scan(root)
    photo = cat.query()[0]
    old_id = photo.id
    moved = root / "renamed.jpg"
    p.rename(moved)
    stats = cat.scan(root)
    assert stats.moved == 1
    photo2 = cat.query()[0]
    assert photo2.id == old_id and photo2.name == "renamed.jpg"


def test_scan_reads_sidecar(cat, tmp_path):
    root = tmp_path / "photos"
    p = make_jpeg(root / "a.jpg")
    sidecar.write_sidecar(p, sidecar.Sidecar(rating=4, color="green", tags=["x"]))
    cat.scan(root)
    row = cat.query()[0]
    assert row.rating == 4 and row.color == "green" and row.tags == ["x"]
    assert row.sidecar_status == "ok"


def test_query_filters_and_sort(cat, tmp_path):
    root = tmp_path / "photos"
    make_jpeg(root / "b.jpg", "2023:01:01 00:00:00", size=(100, 100))
    make_jpeg(root / "a.jpg", "2024:01:01 00:00:00", size=(50, 50))
    cat.scan(root)
    rows = cat.query(sort="name")
    assert [r.name for r in rows] == ["a.jpg", "b.jpg"]
    cat.set_rating(rows[0].id, 5)
    cat.set_color(rows[0].id, "red")
    cat.set_favorite(rows[0].id, True)
    cat.set_tags(rows[0].id, ["t1", "t2"])
    assert [r.name for r in cat.query(catalog.Filters(rating_min=4))] == ["a.jpg"]
    assert [r.name for r in cat.query(catalog.Filters(color="red"))] == ["a.jpg"]
    assert [r.name for r in cat.query(catalog.Filters(favorite=True))] == ["a.jpg"]
    assert [r.name for r in cat.query(catalog.Filters(tags=["t2"]))] == ["a.jpg"]
    assert [r.name for r in cat.query(catalog.Filters(unrated=True))] == ["b.jpg"]
    assert [r.name for r in cat.query(catalog.Filters(search="b."))] == ["b.jpg"]
    assert cat.count(catalog.Filters(rating_min=4)) == 1
    assert ("t1", 1) in cat.list_tags()


def test_rating_writes_sidecar_and_undo(cat, tmp_path):
    root = tmp_path / "photos"
    p = make_jpeg(root / "a.jpg")
    cat.scan(root)
    row = cat.query()[0]
    session = cat.begin_session("rank")
    assert cat.set_rating(row.id, 3, session_id=session)
    sc, _ = sidecar.read_sidecar(p)
    assert sc.rating == 3
    assert cat.query()[0].rating == 3
    cat.end_session(session)

    result = cat.undo_last()
    assert result.undone == 1 and result.errors == 0
    sc, _ = sidecar.read_sidecar(p)
    assert sc.rating == 0
    assert cat.query()[0].rating == 0


def test_color_favorite_tags_date_undo(cat, tmp_path):
    root = tmp_path / "photos"
    p = make_jpeg(root / "a.jpg")
    cat.scan(root)
    row = cat.query()[0]
    session = cat.begin_session("edit")
    cat.set_color(row.id, "blue", session_id=session)
    cat.set_favorite(row.id, True, session_id=session)
    cat.set_tags(row.id, ["x", "y"], session_id=session)
    cat.set_date(row.id, "2020-05-06T07:08:09", session_id=session)
    cat.end_session(session)
    sc, _ = sidecar.read_sidecar(p)
    assert sc.color == "blue" and sc.favorite and sc.tags == ["x", "y"]
    assert sc.date == "2020-05-06T07:08:09" and sc.date_source == "manual"
    assert cat.query()[0].taken_at == "2020-05-06 07:08:09"

    result = cat.undo_last()
    assert result.errors == 0
    sc, _ = sidecar.read_sidecar(p)
    assert sc.color == "none" and not sc.favorite and sc.tags == []
    assert sc.date is None


def test_trash_restore_purge(cat, tmp_path):
    root = tmp_path / "photos"
    p = make_jpeg(root / "a.jpg")
    cat.scan(root)
    row = cat.query()[0]
    session = cat.begin_session("trash")
    trash_id = cat.trash_photo(row.id, session_id=session)
    assert trash_id is not None and not p.exists()
    assert cat.count() == 0
    assert len(cat.list_trash()) == 1
    assert cat.stats()["trashed"] == 1

    restored = cat.restore_trash(trash_id)
    assert restored == p and p.exists()
    assert cat.count() == 1 and cat.list_trash() == []

    cat.trash_photo(row.id)
    assert cat.purge_trash() == 1
    assert cat.list_trash() == []


def test_thumbnails_generate_register_evict(cat, tmp_path):
    root = tmp_path / "photos"
    p = make_jpeg(root / "a.jpg", size=(400, 300))
    cat.scan(root)
    row = cat.query()[0]
    path, exists = cat.thumb_path(row.id, 256)
    assert not exists
    w, h, nbytes = catalog.generate_thumbnail(p, path, 256)
    assert (w, h) == (256, 192) and nbytes > 0 and path.exists()
    key = cat.thumb_key(row.id, 256)
    cat.register_thumb(row.id, 256, f"{key[:2]}/{key}.webp", key, w, h, nbytes)
    assert cat.thumb_path(row.id, 256)[1]
    cat.touch_thumbs([row.id])
    assert cat.evict_thumbs(budget_bytes=0) == 1
    assert not path.exists()
    assert cat.sweep_orphan_thumbs() == 0


def test_stats(cat, tmp_path):
    root = tmp_path / "photos"
    make_jpeg(root / "a.jpg")
    make_jpeg(root / "b.jpg")
    cat.scan(root)
    rows = cat.query()
    cat.set_rating(rows[0].id, 2)
    stats = cat.stats()
    assert stats["active"] == 2 and stats["rated"] == 1
    assert stats["total_bytes"] > 0
