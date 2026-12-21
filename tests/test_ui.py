"""UI tests for photo_sort v2 (offscreen)."""
from __future__ import annotations

import time
from pathlib import Path

import pytest
from PIL import Image
from PyQt6.QtCore import QSettings
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QApplication

import catalog
import core
import i18n
import photo_sort as ps
import sidecar
import theme
import ui_common
import ui_culling
import ui_grid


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


@pytest.fixture
def cat(tmp_path):
    c = catalog.Catalog(
        db_path=tmp_path / "catalog.sqlite3",
        thumbs_dir=tmp_path / "thumbs",
        trash_dir=tmp_path / "trash",
    )
    yield c
    c.close()


@pytest.fixture
def loader(qapp):
    ld = ui_common.ImageLoader()
    ld.start()
    yield ld
    ld.stop()
    ld.wait()


@pytest.fixture
def thumb_loader(qapp):
    tl = ui_common.ThumbnailLoader()
    tl.start()
    yield tl
    tl.stop()
    tl.wait()


class FakeMW:
    def __init__(self, folder, loader, cat):
        self.current_folder = str(folder)
        self.loader = loader
        self.catalog = cat
        self.toasts = []

    def trash_paths(self, paths):
        session = self.catalog.begin_session("trash")
        count = 0
        for p in paths:
            pid = self.catalog.id_for_path(p)
            if pid is not None and self.catalog.trash_photo(pid, session_id=session):
                count += 1
        self.catalog.end_session(session)
        return count, session

    def undo_session(self, session_id):
        self.catalog.undo_last(session_id)

    def show_toast(self, *args, **kwargs):
        self.toasts.append(args)

    def on_data_changed(self):
        pass


# ── Grid ────────────────────────────────────────────────────────────────────
def test_grid_loads_filters_and_sorts(qapp, cat, thumb_loader, tmp_path):
    root = tmp_path / "photos"
    make_jpeg(root / "b.jpg", "2023:01:01 00:00:00")
    make_jpeg(root / "a.jpg", "2024:01:01 00:00:00")
    cat.scan(root)
    page = ui_grid.GridPage(cat, thumb_loader)
    page.resize(900, 600)
    page.refresh()
    assert page.model.rowCount() == 2
    assert [r.name for r in page.model.rows] == ["a.jpg", "b.jpg"]
    page.sort_combo.setCurrentIndex(page.sort_combo.findData("name"))
    assert [r.name for r in page.model.rows] == ["a.jpg", "b.jpg"]
    page.search.setText("b.")
    assert page.model.rowCount() == 1
    page.search.setText("")
    page.rating_filter.setCurrentIndex(page.rating_filter.findData(5))
    assert page.model.rowCount() == 0
    if hasattr(page, 'shutdown'):
        page.shutdown()
    page.close()


def test_grid_rating_favorite_and_sidecar(qapp, cat, thumb_loader, tmp_path):
    root = tmp_path / "photos"
    p = make_jpeg(root / "a.jpg")
    cat.scan(root)
    page = ui_grid.GridPage(cat, thumb_loader)
    page.refresh()
    page.view.selectAll()
    page.apply_rating(4)
    sc, _ = sidecar.read_sidecar(p)
    assert sc.rating == 4
    assert page.model.rows[0].rating == 4
    page.toggle_favorite()
    sc, _ = sidecar.read_sidecar(p)
    assert sc.favorite is True
    assert page.model.rows[0].favorite is True
    if hasattr(page, 'shutdown'):
        page.shutdown()
    page.close()


def test_grid_trash_and_undo(qapp, cat, thumb_loader, tmp_path):
    root = tmp_path / "photos"
    p = make_jpeg(root / "a.jpg")
    cat.scan(root)
    page = ui_grid.GridPage(cat, thumb_loader)
    page.refresh()
    page.view.selectAll()
    page.trash_selected()
    assert not p.exists()
    assert cat.count() == 0
    assert len(cat.list_trash()) == 1
    result = cat.undo_last()
    assert result.undone >= 1
    assert p.exists()
    if hasattr(page, 'shutdown'):
        page.shutdown()
    page.close()


def test_grid_multi_select_batch(qapp, cat, thumb_loader, tmp_path):
    root = tmp_path / "photos"
    make_jpeg(root / "a.jpg")
    make_jpeg(root / "b.jpg")
    cat.scan(root)
    page = ui_grid.GridPage(cat, thumb_loader)
    page.refresh()
    page.view.selectAll()
    assert len(page.selected_photo_ids()) == 2
    page.apply_rating(5)
    assert all(r.rating == 5 for r in cat.query())
    page.shutdown()
    if hasattr(page, 'shutdown'):
        page.shutdown()
    page.close()


# ── Culling ─────────────────────────────────────────────────────────────────
def test_culling_navigation_rating_and_exif(qapp, cat, loader, thumb_loader, tmp_path):
    root = tmp_path / "photos"
    make_jpeg(root / "a.jpg", "2023:05:06 07:08:09", size=(80, 60))
    make_jpeg(root / "b.jpg")
    cat.scan(root)
    ids = [r.id for r in cat.query(sort="name")]
    page = ui_culling.CullingPage(cat, loader, thumb_loader)
    page.resize(900, 600)
    page.open_photos(ids, ids[0])
    assert page.title_lbl.text() == "a.jpg"
    assert page.counter_lbl.text() == "1 / 2"
    assert page.exif_labels["date"].text() == "2023-05-06 07:08:09"
    page.set_rating(3)
    assert cat.get_photo(ids[0]).rating == 3
    page.next()
    assert page.title_lbl.text() == "b.jpg"
    page.prev()
    assert page.title_lbl.text() == "a.jpg"
    page.toggle_favorite()
    assert cat.get_photo(ids[0]).favorite is True
    page.reject()
    assert cat.get_photo(ids[0]).rating == 0
    assert cat.get_photo(ids[0]).color == "red"
    if hasattr(page, 'shutdown'):
        page.shutdown()
    page.close()


def test_culling_compare_mode(qapp, cat, loader, thumb_loader, tmp_path):
    root = tmp_path / "photos"
    for name in ("a.jpg", "b.jpg", "c.jpg"):
        make_jpeg(root / name)
    cat.scan(root)
    ids = [r.id for r in cat.query(sort="name")]
    page = ui_culling.CullingPage(cat, loader, thumb_loader)
    page.resize(900, 600)
    page.open_photos(ids, ids[0])
    page.compare_btn.setChecked(True)
    assert page.compare_widget is not None
    assert len(page.compare_widget.panels) == 3
    page.compare_btn.setChecked(False)
    assert page.compare_widget is None
    if hasattr(page, 'shutdown'):
        page.shutdown()
    page.close()


# ── Duplicates ──────────────────────────────────────────────────────────────
def test_dup_page_groups_and_keep_best(qapp, cat, loader, tmp_path):
    root = tmp_path / "photos"
    for name in ("a.jpg", "b.jpg", "c.jpg"):
        make_jpeg(root / name, size=(80, 80))
    cat.scan(root)
    mw = FakeMW(root, loader, cat)
    page = ps.DupPage(mw)
    page.resize(900, 600)
    page.start()
    assert wait_until(lambda: not page.is_busy())
    qapp.processEvents()
    assert len(page.groups) == 1 and len(page.groups[0]) == 3
    page.keep_best()
    qapp.processEvents()
    assert cat.count() == 1
    assert len(cat.list_trash()) == 2
    if hasattr(page, 'shutdown'):
        page.shutdown()
    page.close()


def test_dup_page_keep_all_persists(qapp, cat, loader, tmp_path):
    root = tmp_path / "photos"
    for name in ("a.jpg", "b.jpg"):
        make_jpeg(root / name, size=(80, 80))
    cat.scan(root)
    mw = FakeMW(root, loader, cat)
    page = ps.DupPage(mw)
    page.resize(900, 600)
    page.start()
    assert wait_until(lambda: not page.is_busy())
    qapp.processEvents()
    page.keep_all()
    qapp.processEvents()
    sig = core.group_signature([root / "a.jpg", root / "b.jpg"])
    assert sig in core.load_kept(root)
    page.start()
    assert wait_until(lambda: not page.is_busy())
    qapp.processEvents()
    assert page.groups == []
    page.shutdown()
    if hasattr(page, 'shutdown'):
        page.shutdown()
    page.close()


# ── Normaliser ──────────────────────────────────────────────────────────────
def test_norm_page_preview_apply_undo(qapp, monkeypatch, tmp_path):
    root = tmp_path / "photos"
    make_jpeg(root / "sub" / "a.jpg", "2023:10:25 10:00:00")
    make_jpeg(root / "sub" / "b.jpg", "2023:10:25 10:00:00")
    monkeypatch.setattr(
        ps.NormPreviewDialog, "exec", lambda self: ps.QDialog.DialogCode.Accepted
    )
    mw = FakeMW(root, None, None)
    page = ps.NormPage(mw)
    page.start()
    assert wait_until(lambda: not page.is_busy() and (root / "2023_10_25_1.jpg").exists())
    qapp.processEvents()
    assert (root / "2023_10_25_2.jpg").exists()
    assert (root / core.MANIFEST_NAME).exists()
    page.undo()
    assert wait_until(lambda: not page.is_busy() and (root / "sub" / "a.jpg").exists())
    qapp.processEvents()
    assert (root / "sub" / "b.jpg").exists()
    if hasattr(page, 'shutdown'):
        page.shutdown()
    page.close()


def test_norm_page_all_already_named_skips_dialog(qapp, monkeypatch, tmp_path):
    root = tmp_path / "photos"
    make_jpeg(root / "2023_10_25_1.jpg", "2023:10:25 10:00:00")
    called = {"dialog": False}

    def fail_exec(self):
        called["dialog"] = True
        raise AssertionError("dialog should not open")

    monkeypatch.setattr(ps.NormPreviewDialog, "exec", fail_exec)
    page = ps.NormPage(FakeMW(root, None, None))
    page.start()
    assert wait_until(lambda: not page.is_busy() and page.res.text())
    qapp.processEvents()
    assert called["dialog"] is False
    assert "déjà normalisé" in page.res.text() or "Rien à modifier" in page.res.text()
    if hasattr(page, 'shutdown'):
        page.shutdown()
    page.close()


def test_norm_preview_dialog_exclusion(qapp, tmp_path):
    root = tmp_path / "photos"
    make_jpeg(root / "sub" / "a.jpg", "2023:10:25 10:00:00")
    make_jpeg(root / "sub" / "b.jpg", "2023:10:25 10:00:00")
    plan = core.plan_normalization(root)
    dialog = ps.NormPreviewDialog(plan)
    assert dialog.table.rowCount() == 2
    dialog.table.item(0, 0).setCheckState(ps.Qt.CheckState.Unchecked)
    selected = dialog.selected_plan()
    assert len(selected) == 1
    dialog.close()


# ── Dialogs ─────────────────────────────────────────────────────────────────
def test_date_dialog_applies_offset(qapp, cat, tmp_path):
    root = tmp_path / "photos"
    p = make_jpeg(root / "a.jpg", "2023:05:06 07:08:09")
    cat.scan(root)
    row = cat.query()[0]
    dialog = ps.DateDialog([row.id], cat)
    dialog.offset.setValue(2)
    assert dialog.apply_dates() == 1
    updated = cat.get_photo(row.id)
    assert updated.taken_at == "2023-05-06 09:08:09"
    sc, _ = sidecar.read_sidecar(p)
    assert sc.date == "2023-05-06T09:08:09" and sc.date_source == "manual"
    dialog.close()


def test_tag_dialog_applies_tags(qapp, cat, tmp_path):
    root = tmp_path / "photos"
    make_jpeg(root / "a.jpg")
    cat.scan(root)
    row = cat.query()[0]
    dialog = ps.TagDialog([row.id], cat)
    dialog.edit.setText("famille, vacances")
    assert dialog.apply_tags() == 1
    assert cat.get_photo(row.id).tags == ["famille", "vacances"]
    dialog.close()


# ── Export ──────────────────────────────────────────────────────────────────
def test_export_worker_csv_and_folders(qapp, cat, tmp_path):
    root = tmp_path / "photos"
    make_jpeg(root / "a.jpg")
    make_jpeg(root / "b.jpg")
    cat.scan(root)
    rows = cat.query()
    rated = rows[0]
    cat.set_rating(rated.id, 4)
    rows = cat.query()
    unrated = [r for r in rows if r.id != rated.id][0]
    out_csv = tmp_path / "csv"
    worker = ui_common.ExportWorker(rows, out_csv, "csv", "rating", False, False)
    done = []
    worker.done.connect(lambda n: done.append(n))
    worker.start()
    assert wait_until(lambda: not worker.isRunning())
    qapp.processEvents()
    assert done == [2]
    assert (out_csv / "photo_sort_export.csv").exists()

    out_folders = tmp_path / "folders"
    worker2 = ui_common.ExportWorker(rows, out_folders, "folders", "rating", True, False)
    done2 = []
    worker2.done.connect(lambda n: done2.append(n))
    worker2.start()
    assert wait_until(lambda: not worker2.isRunning())
    qapp.processEvents()
    assert done2 == [2]
    assert (out_folders / "4 etoiles" / f"$$$$_{rated.name}").exists()
    assert (out_folders / "non notees" / unrated.name).exists()


# ── Trash / settings / theme ────────────────────────────────────────────────
def test_trash_page_restore(qapp, cat, tmp_path):
    root = tmp_path / "photos"
    p = make_jpeg(root / "a.jpg")
    cat.scan(root)
    row = cat.query()[0]
    cat.trash_photo(row.id)
    mw = FakeMW(root, None, cat)
    page = ps.TrashPage(mw)
    page.refresh()
    assert page.table.rowCount() == 1
    page.table.selectRow(0)
    page.restore_selected()
    assert p.exists()
    assert page.table.rowCount() == 0
    if hasattr(page, 'shutdown'):
        page.shutdown()
    page.close()


def test_theme_toggle_and_settings(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("PHOTO_SORT_CACHE_DIR", str(tmp_path / "cache"))
    QSettings("photo_sort", "photo_sort").setValue("last_folder", "")
    win = ps.MainWindow()
    assert win.theme_name in ("dark", "light")
    before = win.theme_name
    win.toggle_theme()
    assert win.theme_name != before
    assert win.settings.value("theme") == win.theme_name
    win.close()
    win.loader.wait()
    win.thumb_loader.wait()


def test_help_dialog_has_shortcuts(qapp):
    dialog = ui_common.HelpDialog()
    assert dialog.findChild(ps.QTableWidget) is not None
    dialog.close()


def test_theme_tokens_and_icons(qapp):
    assert theme.tokens("dark")["bg"] != theme.tokens("light")["bg"]
    assert "QPushButton" in theme.stylesheet("dark")
    assert not theme.icon("grid").isNull()


def test_i18n_french_strings():
    assert i18n.t("nav.grid") == "Grille"
    assert i18n.t("dup.found", count=3) == "3 groupe(s) de doublons"
    assert i18n.t("missing.key") == "missing.key"


def test_grid_color_filter_and_empty_state(qapp, cat, thumb_loader, tmp_path):
    root = tmp_path / "photos"
    make_jpeg(root / "a.jpg")
    make_jpeg(root / "b.jpg")
    cat.scan(root)
    rows = cat.query(sort="name")
    cat.set_color(rows[0].id, "red")
    page = ui_grid.GridPage(cat, thumb_loader)
    page.refresh()
    page.color_filter.setCurrentIndex(page.color_filter.findData("red"))
    assert page.model.rowCount() == 1
    assert page.model.rows[0].name == "a.jpg"
    page.color_filter.setCurrentIndex(page.color_filter.findData("blue"))
    assert page.model.rowCount() == 0
    assert not page.empty.isHidden()
    if hasattr(page, 'shutdown'):
        page.shutdown()
    page.close()


def test_culling_zoom_and_filmstrip(qapp, cat, loader, thumb_loader, tmp_path):
    root = tmp_path / "photos"
    for name in ("a.jpg", "b.jpg", "c.jpg"):
        make_jpeg(root / name, size=(120, 80))
    cat.scan(root)
    ids = [r.id for r in cat.query(sort="name")]
    page = ui_culling.CullingPage(cat, loader, thumb_loader)
    page.resize(900, 600)
    page.open_photos(ids, ids[1])
    assert page.film.count() == 3
    assert page.film.currentRow() == 1
    page.zoom.resize(600, 400)
    page.zoom.set_image(QPixmap(120, 80))
    page.zoom.fit()
    assert page.zoom._scale > 0
    page.zoom.actual_size()
    assert page.zoom._scale == 1.0
    page.film.setCurrentRow(2)
    assert page.title_lbl.text() == "c.jpg"
    if hasattr(page, 'shutdown'):
        page.shutdown()
    page.close()


def test_export_move_mode(qapp, cat, tmp_path):
    root = tmp_path / "photos"
    p = make_jpeg(root / "a.jpg")
    cat.scan(root)
    rows = cat.query()
    out = tmp_path / "moved"
    worker = ui_common.ExportWorker(rows, out, "folders", "rating", False, True)
    done = []
    worker.done.connect(lambda n: done.append(n))
    worker.start()
    assert wait_until(lambda: not worker.isRunning())
    qapp.processEvents()
    assert done == [1]
    assert not p.exists()
    assert (out / "non notees" / "a.jpg").exists()


def test_mainwindow_scan_and_folder_change(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("PHOTO_SORT_CACHE_DIR", str(tmp_path / "cache"))
    QSettings("photo_sort", "photo_sort").setValue("last_folder", "")
    root1 = tmp_path / "one"
    root2 = tmp_path / "two"
    make_jpeg(root1 / "a.jpg")
    make_jpeg(root2 / "b.jpg")
    make_jpeg(root2 / "c.jpg")
    win = ps.MainWindow()
    win._set_folder(str(root1))
    assert wait_until(lambda: win.scan_w is not None and not win.scan_w.isRunning())
    qapp.processEvents()
    assert win.grid.model.rowCount() == 1
    win._set_folder(str(root2))
    assert wait_until(lambda: win.scan_w is not None and not win.scan_w.isRunning())
    qapp.processEvents()
    assert win.grid.model.rowCount() == 2
    assert win.home.stats_lbl.text().startswith("2 photo")
    win.close()
    win.loader.wait()
    win.thumb_loader.wait()


def test_mainwindow_xmp_export_and_import(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("PHOTO_SORT_CACHE_DIR", str(tmp_path / "cache"))
    QSettings("photo_sort", "photo_sort").setValue("last_folder", "")
    root = tmp_path / "photos"
    p = make_jpeg(root / "a.jpg")
    win = ps.MainWindow()
    win._set_folder(str(root))
    assert wait_until(lambda: win.scan_w is not None and not win.scan_w.isRunning())
    qapp.processEvents()
    row = win.grid.model.rows[0]
    win.catalog.set_rating(row.id, 4)
    win.catalog.set_tags(row.id, ["famille", "ete"])
    win.grid.refresh()
    win.export_xmp_ui()
    xmp = Path(str(p) + ".xmp")
    assert xmp.exists()
    # wipe the sidecar and import the XMP metadata back
    sidecar.delete_sidecar(p)
    win.catalog.set_rating(row.id, 0)
    win.catalog.set_tags(row.id, [])
    win.grid.refresh()
    win.import_xmp_ui()
    sc, _ = sidecar.read_sidecar(p)
    assert sc.rating == 4
    assert "famille" in sc.tags
    win.close()
    win.loader.wait()
    win.thumb_loader.wait()


def test_export_dialog_preview(qapp, cat, tmp_path):
    root = tmp_path / "photos"
    make_jpeg(root / "a.jpg")
    make_jpeg(root / "b.jpg")
    cat.scan(root)
    rows = cat.query(sort="name")
    cat.set_rating(rows[0].id, 4)
    rows = cat.query(sort="name")
    dialog = ps.ExportDialog(rows)
    assert dialog.preview_list.count() == 1
    assert dialog.preview_list.item(0).text() == "photo_sort_export.csv"
    dialog.folders_radio.setChecked(True)
    assert dialog.preview_list.count() == 2
    texts = [dialog.preview_list.item(i).text() for i in range(2)]
    assert any(t.startswith("4 etoiles/") for t in texts)
    assert any(t.startswith("non notees/") for t in texts)
    dialog.prefix_cb.setChecked(True)
    texts = [dialog.preview_list.item(i).text() for i in range(2)]
    assert any(t.startswith("4 etoiles/$$$$_") for t in texts)
    dialog.by_combo.setCurrentIndex(dialog.by_combo.findData("date"))
    dialog.close()
