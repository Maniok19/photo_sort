"""Tests for sidecar.py."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image

import core
import sidecar


def make_jpeg(path: Path, color="red") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 32), color).save(path)
    return path


def test_sidecar_path_naming(tmp_path):
    p = tmp_path / "IMG_1.jpg"
    assert sidecar.sidecar_path(p) == tmp_path / "IMG_1.jpg.photo_sort.json"


def test_sidecar_roundtrip_and_unknown_keys(tmp_path):
    p = make_jpeg(tmp_path / "a.jpg")
    sc = sidecar.Sidecar(
        rating=4, color="green", tags=["famille", "été", "famille"],
        favorite=True, date="2023-07-14T18:05:00", date_source="manual",
        extra={"custom": 42},
    )
    path = sidecar.write_sidecar(p, sc)
    assert path.exists()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == 1
    assert data["tags"] == ["famille", "été"]
    assert data["custom"] == 42

    loaded, status = sidecar.read_sidecar(p)
    assert status == sidecar.SidecarStatus.OK
    assert loaded.rating == 4 and loaded.color == "green"
    assert loaded.favorite is True and loaded.tags == ["famille", "été"]
    assert loaded.extra == {"custom": 42}


def test_sidecar_absent_and_corrupt(tmp_path):
    p = make_jpeg(tmp_path / "a.jpg")
    assert sidecar.read_sidecar(p) == (None, sidecar.SidecarStatus.ABSENT)
    sp = sidecar.sidecar_path(p)
    sp.write_text("{not json", encoding="utf-8")
    assert sidecar.read_sidecar(p) == (None, sidecar.SidecarStatus.CORRUPT)
    sp.write_text(json.dumps({"version": 2, "rating": 3}), encoding="utf-8")
    assert sidecar.read_sidecar(p) == (None, sidecar.SidecarStatus.UNSUPPORTED)


def test_sidecar_validation_rejects_bad_values(tmp_path):
    p = make_jpeg(tmp_path / "a.jpg")
    with pytest.raises(ValueError):
        sidecar.write_sidecar(p, sidecar.Sidecar(rating=99))
    with pytest.raises(ValueError):
        sidecar.write_sidecar(p, sidecar.Sidecar(color="pink"))
    with pytest.raises(ValueError):
        sidecar.write_sidecar(p, sidecar.Sidecar(date="2023-07-14"))
    assert not sidecar.sidecar_path(p).exists()


def test_migrate_legacy_ratings(tmp_path):
    p1 = make_jpeg(tmp_path / "$_one.jpg")
    p2 = make_jpeg(tmp_path / "$$$_2023_10_25_1.jpg")
    result = sidecar.migrate_legacy_ratings([p1, p2])
    assert result.migrated == 2 and result.renamed == 2
    assert (tmp_path / "one.jpg").exists()
    assert (tmp_path / "2023_10_25_1.jpg").exists()
    sc1, _ = sidecar.read_sidecar(tmp_path / "one.jpg")
    sc2, _ = sidecar.read_sidecar(tmp_path / "2023_10_25_1.jpg")
    assert sc1.rating == 1 and sc2.rating == 3

    # Idempotent second pass.
    again = sidecar.migrate_legacy_ratings([tmp_path / "one.jpg", tmp_path / "2023_10_25_1.jpg"])
    assert again.migrated == 0 and again.renamed == 0


def test_migrate_legacy_conflict_and_collision(tmp_path):
    # Sidecar wins on rating conflict.
    p = make_jpeg(tmp_path / "$$_conflict.jpg")
    sidecar.write_sidecar(p, sidecar.Sidecar(rating=5))
    result = sidecar.migrate_legacy_ratings([p])
    assert str(p) in result.conflicts
    assert p.exists()

    # Collision after stripping keeps the prefix.
    make_jpeg(tmp_path / "lock.jpg")
    q = make_jpeg(tmp_path / "$_lock.jpg")
    result2 = sidecar.migrate_legacy_ratings([q])
    assert q.exists() and (tmp_path / "lock.jpg").exists()
    sc, _ = sidecar.read_sidecar(q)
    assert sc.rating == 1


def test_xmp_export_and_import(tmp_path):
    p = make_jpeg(tmp_path / "a.jpg")
    sc = sidecar.Sidecar(rating=3, color="blue", tags=["t1", "t2"], favorite=True)
    xmp = sidecar.export_xmp(p, sc)
    assert xmp.exists()
    imported = sidecar.import_xmp(xmp)
    assert imported is not None
    assert imported.rating == 3 and imported.color == "blue"
    assert imported.tags == ["t1", "t2"] and imported.favorite is True
