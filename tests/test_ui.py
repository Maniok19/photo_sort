"""UI and worker tests (run offscreen)."""
from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image
from PyQt6.QtWidgets import QApplication

import core
import photo_sort as ps


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def wait_until(predicate, timeout=8.0):
    app = QApplication.instance()
    deadline = time.time() + timeout
    while time.time() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.02)
    app.processEvents()
    return predicate()


def make_jpeg(path: Path, date: str | None = None, size=(64, 64), color="red"):
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", size, color)
    if date:
        exif = img.getexif()
        exif.get_ifd(0x8769)[36867] = date
        img.save(path, exif=exif)
    else:
        img.save(path)
    return path


class FakeMW:
    def __init__(self, folder, loader):
        self.current_folder = str(folder)
        self.loader = loader


@pytest.fixture
def loader(qapp):
    ld = ps.ImageLoader()
    ld.start()
    yield ld
    ld.stop()
    ld.wait(5000)


# ── C4: Previous after the end shows the image again ────────────────────────
def test_rank_prev_after_end_restores_image(qapp, loader, tmp_path):
    make_jpeg(tmp_path / "p1.jpg")
    page = ps.RankPage(FakeMW(tmp_path, loader))
    page.resize(600, 400)
    page.show()
    page.start()
    assert wait_until(lambda: page.img.pixmap() is not None and not page.img.pixmap().isNull())

    page.next()  # past the end
    assert page.img.isHidden()
    assert not page.empty.isHidden()

    page.prev()
    assert not page.img.isHidden()
    assert page.empty.isHidden()
    assert wait_until(
        lambda: page.img.pixmap() is not None and not page.img.pixmap().isNull()
    )
    page.close()


# ── M5: rating preserves non-dated names and 0 clears ───────────────────────
def test_rank_rate_preserves_name_and_clear(qapp, loader, tmp_path):
    make_jpeg(tmp_path / "vacation.jpg")
    page = ps.RankPage(FakeMW(tmp_path, loader))
    page.resize(600, 400)
    page.show()
    page.start()
    assert wait_until(lambda: page._current is not None)

    page.rate(2)
    assert (tmp_path / "$$_vacation.jpg").exists()
    assert not (tmp_path / "vacation.jpg").exists()

    # Go back to the rated photo and clear the rating.
    page.idx = 0
    page._show()
    page.rate(0)
    assert (tmp_path / "vacation.jpg").exists()
    assert not (tmp_path / "$$_vacation.jpg").exists()
    page.close()


# ── C5: duplicate groups are transitive and group actions work ──────────────
def test_dup_worker_groups_and_keep_best(qapp, loader, tmp_path):
    # Three identical images -> one group of 3.
    for name in ("a.jpg", "b.jpg", "c.jpg"):
        make_jpeg(tmp_path / name, size=(80, 80))
    page = ps.DupPage(FakeMW(tmp_path, loader))
    page.resize(900, 600)
    page.show()
    page.start()
    assert wait_until(lambda: not page.is_busy())
    qapp.processEvents()
    assert len(page.groups) == 1
    assert len(page.groups[0]) == 3

    page.keep_best()
    qapp.processEvents()
    remaining = sorted(p.name for p in tmp_path.iterdir() if p.is_file())
    assert len(remaining) == 1
    trash = tmp_path / core.TRASH_DIR
    assert len(list(trash.iterdir())) == 2
    page.close()


def test_dup_worker_keep_all_persists(qapp, loader, tmp_path):
    for name in ("a.jpg", "b.jpg"):
        make_jpeg(tmp_path / name, size=(80, 80))
    page = ps.DupPage(FakeMW(tmp_path, loader))
    page.resize(900, 600)
    page.show()
    page.start()
    assert wait_until(lambda: not page.is_busy())
    qapp.processEvents()
    assert len(page.groups) == 1
    page.keep_all()
    qapp.processEvents()
    sig = core.group_signature([tmp_path / "a.jpg", tmp_path / "b.jpg"])
    assert sig in core.load_kept(tmp_path)

    # Re-analysis skips the kept group.
    page.start()
    assert wait_until(lambda: not page.is_busy())
    qapp.processEvents()
    assert page.groups == []
    page.close()


# ── C1: NormWorker plan/apply is idempotent ─────────────────────────────────
def test_norm_worker_plan_apply_idempotent(qapp, tmp_path):
    make_jpeg(tmp_path / "sub" / "a.jpg", "2023:10:25 10:00:00")
    make_jpeg(tmp_path / "sub" / "b.jpg", "2023:10:25 10:00:00")

    planned = []
    w = ps.NormWorker(tmp_path)
    w.planned.connect(lambda p: planned.append(p))
    w.start()
    assert wait_until(lambda: not w.isRunning())
    qapp.processEvents()
    assert planned and len(planned[0]) == 2
    plan = planned[0]

    done = []
    w2 = ps.NormWorker(tmp_path, plan=plan)
    w2.done.connect(lambda m, e: done.append((m, e)))
    w2.start()
    assert wait_until(lambda: not w2.isRunning())
    qapp.processEvents()
    assert done == [(2, 0)]
    names = sorted(p.name for p in tmp_path.rglob("*.jpg"))
    assert names == ["2023_10_25_1.jpg", "2023_10_25_2.jpg"]

    # Second plan is fully already-named.
    planned2 = []
    w3 = ps.NormWorker(tmp_path)
    w3.planned.connect(lambda p: planned2.append(p))
    w3.start()
    assert wait_until(lambda: not w3.isRunning())
    qapp.processEvents()
    assert all(e.already_named for e in planned2[0])


# ── C7: orientation and HEIC display ────────────────────────────────────────
def test_load_pixmap_applies_exif_orientation(qapp, tmp_path):
    img = Image.new("RGB", (100, 50), "red")
    exif = img.getexif()
    exif[274] = 6  # rotate 90 CW
    p = tmp_path / "o.jpg"
    img.save(p, exif=exif)
    pm, dims, err = ps.load_pixmap_sync(p, 400, 400)
    assert err == ""
    assert pm is not None and not pm.isNull()
    assert dims == (50, 100)


def test_load_pixmap_heic(qapp, tmp_path):
    if not core.HEIC_SUPPORTED:
        pytest.skip("pillow-heif not installed")
    p = tmp_path / "h.heic"
    Image.new("RGB", (120, 80), "blue").save(p)
    pm, dims, err = ps.load_pixmap_sync(p, 400, 400)
    assert err == ""
    assert pm is not None and not pm.isNull()
    assert dims == (120, 80)


# ── NormPage preview → apply → undo flow ────────────────────────────────────
def test_norm_page_preview_apply_undo(qapp, monkeypatch, tmp_path):
    make_jpeg(tmp_path / "sub" / "a.jpg", "2023:10:25 10:00:00")
    make_jpeg(tmp_path / "sub" / "b.jpg", "2023:10:25 10:00:00")
    monkeypatch.setattr(
        ps.NormPreviewDialog, "exec", lambda self: ps.QDialog.DialogCode.Accepted
    )
    page = ps.NormPage(FakeMW(tmp_path, None))
    page.start()
    assert wait_until(
        lambda: not page.is_busy() and (tmp_path / "2023_10_25_1.jpg").exists()
    )
    qapp.processEvents()
    assert (tmp_path / "2023_10_25_2.jpg").exists()
    assert (tmp_path / core.MANIFEST_NAME).exists()
    assert "Successfully normalised 2" in page.res.text()

    page.undo()
    assert wait_until(
        lambda: not page.is_busy() and (tmp_path / "sub" / "a.jpg").exists()
    )
    qapp.processEvents()
    assert (tmp_path / "sub" / "b.jpg").exists()
    assert not (tmp_path / "2023_10_25_1.jpg").exists()


def test_norm_page_all_already_named_skips_dialog(qapp, monkeypatch, tmp_path):
    make_jpeg(tmp_path / "2023_10_25_1.jpg", "2023:10:25 10:00:00")
    called = {"dialog": False}

    def fail_exec(self):
        called["dialog"] = True
        raise AssertionError("preview dialog should not open")

    monkeypatch.setattr(ps.NormPreviewDialog, "exec", fail_exec)
    page = ps.NormPage(FakeMW(tmp_path, None))
    page.start()
    assert wait_until(lambda: not page.is_busy() and page.res.text())
    qapp.processEvents()
    assert called["dialog"] is False
    assert "Nothing to change" in page.res.text()


# ── Busy guard and clean close ──────────────────────────────────────────────
def test_switch_blocked_while_busy(qapp, monkeypatch, tmp_path):
    from PyQt6.QtCore import QSettings

    QSettings("photo_sort", "photo_sort").setValue("last_folder", "")
    win = ps.MainWindow()
    win._set_folder(str(tmp_path))
    warnings = []
    monkeypatch.setattr(
        ps.QMessageBox, "warning",
        lambda *a, **k: warnings.append(a[2] if len(a) > 2 else ""),
    )
    win._is_busy = lambda: True
    win._switch(1)
    assert warnings and "processing" in warnings[0].lower()
    assert win.stack.currentIndex() == 0
    win.close()
    win.loader.wait()


def test_close_waits_for_running_worker(qapp, tmp_path):
    from PyQt6.QtCore import QSettings

    QSettings("photo_sort", "photo_sort").setValue("last_folder", "")
    for i in range(12):
        make_jpeg(tmp_path / f"p{i}.jpg", size=(200, 200), color=(i * 20, 0, 0))
    win = ps.MainWindow()
    win._set_folder(str(tmp_path))
    win._switch(1)
    win.close()
    assert win.dup.w is None or not win.dup.w.isRunning()
    win.loader.wait()


# ── C8: changing folder resets pages ────────────────────────────────────────
def test_set_folder_resets_pages(qapp, tmp_path, monkeypatch):
    from PyQt6.QtCore import QSettings

    QSettings("photo_sort", "photo_sort").setValue("last_folder", "")
    a = tmp_path / "a"
    b = tmp_path / "b"
    make_jpeg(a / "1.jpg")
    make_jpeg(b / "2.jpg")
    win = ps.MainWindow()
    win._set_folder(str(a))
    win._switch(3)
    assert wait_until(lambda: win.rank.photos)
    assert [p.name for p in win.rank.photos] == ["1.jpg"]

    win._set_folder(str(b))
    assert win.dup.groups == []
    assert [p.name for p in win.rank.photos] == ["2.jpg"]
    win.close()
    win.loader.wait(5000)
