"""Regression tests for core.py (no Qt)."""
from __future__ import annotations

import os
import random
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

import core


def make_jpeg(path: Path, date: str | None = None, size=(64, 64), color="red") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", size, color)
    if date:
        exif = img.getexif()
        exif.get_ifd(0x8769)[36867] = date  # DateTimeOriginal in Exif IFD
        img.save(path, exif=exif)
    else:
        img.save(path)
    return path


def set_mtime(path: Path, dt: datetime) -> None:
    ts = dt.timestamp()
    os.utime(path, (ts, ts))


# ── Dates ───────────────────────────────────────────────────────────────────
def test_get_photo_date_reads_exif_subifd(tmp_path):
    p = make_jpeg(tmp_path / "a.jpg", "2018:03:02 10:00:00")
    set_mtime(p, datetime(2024, 1, 1))
    assert core.get_photo_date(p) == datetime(2018, 3, 2, 10, 0, 0)


def test_get_photo_date_falls_back_to_mtime(tmp_path):
    p = make_jpeg(tmp_path / "a.jpg")
    set_mtime(p, datetime(2020, 5, 6, 7, 8, 9))
    assert core.get_photo_date(p) == datetime(2020, 5, 6, 7, 8, 9)


# ── Traversal ───────────────────────────────────────────────────────────────
def test_find_photos_sorted_and_excludes_hidden_and_trash(tmp_path):
    make_jpeg(tmp_path / "b.jpg")
    make_jpeg(tmp_path / "a.jpg")
    make_jpeg(tmp_path / "sub" / "c.jpg")
    make_jpeg(tmp_path / ".hidden.jpg")
    make_jpeg(tmp_path / "._apple.jpg")
    make_jpeg(tmp_path / ".hiddendir" / "d.jpg")
    make_jpeg(tmp_path / core.TRASH_DIR / "e.jpg")
    found = core.find_photos(tmp_path)
    assert [p.relative_to(tmp_path).as_posix() for p in found] == [
        "a.jpg",
        "b.jpg",
        "sub/c.jpg",
    ]


def test_move_to_trash_handles_collisions(tmp_path):
    trash = core.ensure_trash(tmp_path)
    (trash / "a.jpg").write_bytes(b"x")
    src = make_jpeg(tmp_path / "a.jpg")
    dest = core.move_to_trash(src, trash)
    assert dest is not None and dest.name == "a_1.jpg"
    assert not src.exists()


# ── Normalisation (C1) ──────────────────────────────────────────────────────
def test_normalization_is_idempotent(tmp_path):
    make_jpeg(tmp_path / "sub" / "a.jpg", "2023:10:25 10:00:00")
    make_jpeg(tmp_path / "sub" / "b.jpg", "2023:10:25 10:00:00")

    plan1 = core.plan_normalization(tmp_path)
    moved, errors, manifest = core.apply_normalization(plan1, tmp_path)
    assert (moved, errors) == (2, 0)
    assert manifest is not None
    names1 = sorted(p.name for p in tmp_path.rglob("*.jpg"))
    assert names1 == ["2023_10_25_1.jpg", "2023_10_25_2.jpg"]

    plan2 = core.plan_normalization(tmp_path)
    assert all(e.already_named for e in plan2)
    moved2, errors2, manifest2 = core.apply_normalization(plan2, tmp_path)
    assert (moved2, errors2, manifest2) == (0, 0, None)
    names2 = sorted(p.name for p in tmp_path.rglob("*.jpg"))
    assert names2 == names1


def test_normalization_manifest_and_undo(tmp_path):
    make_jpeg(tmp_path / "sub" / "a.jpg", "2023:10:25 10:00:00")
    plan = core.plan_normalization(tmp_path)
    moved, errors, manifest = core.apply_normalization(plan, tmp_path)
    assert moved == 1 and errors == 0 and manifest.exists()
    assert (tmp_path / "2023_10_25_1.jpg").exists()

    undone, undo_errors = core.undo_last_normalization(tmp_path)
    assert (undone, undo_errors) == (1, 0)
    assert (tmp_path / "sub" / "a.jpg").exists()
    assert not (tmp_path / "2023_10_25_1.jpg").exists()
    assert not manifest.exists()


# ── Rating (M5) ─────────────────────────────────────────────────────────────
def test_rate_photo_preserves_non_dated_name_and_clears(tmp_path):
    p = make_jpeg(tmp_path / "vacation.jpg")
    rated = core.rate_photo(p, 2)
    assert rated.name == "$$_vacation.jpg"
    assert core.get_rating(rated) == 2
    cleared = core.rate_photo(rated, 0)
    assert cleared.name == "vacation.jpg"


def test_rate_photo_dated_and_collision(tmp_path):
    p = make_jpeg(tmp_path / "2023_10_25_1.jpg")
    rated = core.rate_photo(p, 3)
    assert rated.name == "$$$_2023_10_25_1.jpg"

    # A second file targeting the same rated name gets a _2 suffix.
    q = make_jpeg(tmp_path / "2023_10_25_2.jpg")
    (tmp_path / "$$$_2023_10_25_1.jpg").rename(tmp_path / "keep.jpg")
    # Recreate the collision target and rate q to the same stem.
    make_jpeg(tmp_path / "$$$_2023_10_25_1.jpg")
    rated_q = core.rate_photo(q, 3)
    assert rated_q.name == "$$$_2023_10_25_2.jpg"


# ── Duplicates (C5) ─────────────────────────────────────────────────────────
def test_duplicate_groups_are_transitive():
    a = 0
    b = 0b111  # distance 3 from a
    c = 0b111111  # distance 3 from b, 6 from a
    groups = core.find_duplicate_groups([a, b, c], threshold=5)
    assert groups == [[0, 1, 2]]


def test_duplicate_groups_match_bruteforce():
    rng = random.Random(42)
    hashes = [rng.getrandbits(64) for _ in range(80)]
    # Inject a few near-duplicates.
    hashes[10] = hashes[0] ^ 0b11
    hashes[11] = hashes[10] ^ 0b1100
    threshold = 5
    expected = core.DSU(len(hashes))
    for i in range(len(hashes)):
        for j in range(i + 1, len(hashes)):
            if (hashes[i] ^ hashes[j]).bit_count() <= threshold:
                expected.union(i, j)
    assert core.find_duplicate_groups(hashes, threshold) == expected.groups()


# ── Hash cache ──────────────────────────────────────────────────────────────
def test_hash_cache_roundtrip_and_invalidation(tmp_path, monkeypatch):
    p1 = make_jpeg(tmp_path / "a.jpg")
    p2 = make_jpeg(tmp_path / "b.jpg", size=(80, 80))
    db = tmp_path / "cache.sqlite3"
    cache = core.HashCache(db)

    calls = {"n": 0}
    real_hash = core.photo_hash

    def counting_hash(path):
        calls["n"] += 1
        return real_hash(path)

    monkeypatch.setattr(core, "photo_hash", counting_hash)
    entries1, errors1 = core.collect_hashes([p1, p2], cache=cache)
    assert errors1 == 0 and len(entries1) == 2 and calls["n"] == 2

    entries2, errors2 = core.collect_hashes([p1, p2], cache=cache)
    assert errors2 == 0 and len(entries2) == 2 and calls["n"] == 2

    set_mtime(p1, datetime(2030, 1, 1))
    entries3, _ = core.collect_hashes([p1, p2], cache=cache)
    assert len(entries3) == 2 and calls["n"] == 3
    cache.close()


# ── Guardian / kept ─────────────────────────────────────────────────────────
def test_choose_guardian_prefers_resolution_then_size(tmp_path):
    small = make_jpeg(tmp_path / "small.jpg", size=(40, 40))
    large = make_jpeg(tmp_path / "large.jpg", size=(80, 80))
    assert core.choose_guardian([small, large]) == large


def test_kept_roundtrip(tmp_path):
    sig = core.group_signature([tmp_path / "a.jpg", tmp_path / "b.jpg"])
    assert core.load_kept(tmp_path) == set()
    core.save_kept(tmp_path, {sig})
    assert core.load_kept(tmp_path) == {sig}
