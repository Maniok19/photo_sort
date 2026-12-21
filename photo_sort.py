#!/usr/bin/env python3
"""photo_sort v2 — tri de photos personnel, non destructif et local."""
from __future__ import annotations

import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path

from PyQt6.QtCore import QDateTime, QSettings, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QImage, QKeySequence, QPixmap, QShortcut
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

import catalog
import core as pc
import i18n
import sidecar
import theme
import ui_common
import ui_culling
import ui_grid

log = logging.getLogger(__name__)


def setup_logging() -> None:
    log_dir = Path.home() / ".cache" / "photo_sort"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        handlers: list[logging.Handler] = [
            logging.FileHandler(log_dir / "photo_sort.log", encoding="utf-8"),
            logging.StreamHandler(),
        ]
    except OSError:
        handlers = [logging.StreamHandler()]
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )


# ═══════════════════════════════════════════════════════════════
#  WORKERS
# ═══════════════════════════════════════════════════════════════
class DupWorker(QThread):
    progress = pyqtSignal(int, int)
    done = pyqtSignal(list, int, int)
    error = pyqtSignal(str)

    def __init__(self, folder, threshold: int = pc.DUP_THRESHOLD):
        super().__init__()
        self.folder = folder
        self.threshold = threshold

    def run(self) -> None:
        cache = None
        try:
            photos = pc.find_photos(self.folder)
            total = len(photos)
            try:
                cache = pc.HashCache()
            except Exception:
                cache = None
            entries, errors = pc.collect_hashes(
                photos,
                cache=cache,
                progress=lambda c, t: self.progress.emit(c, t),
                should_cancel=self.isInterruptionRequested,
            )
            if self.isInterruptionRequested():
                self.done.emit([], errors, total)
                return
            groups_idx = pc.find_duplicate_groups(
                [e.hash for e in entries], self.threshold
            )
            groups = [
                [entries[i].path for i in group]
                for group in groups_idx if len(group) > 1
            ]
            self.done.emit(groups, errors, total)
        except Exception as exc:
            log.exception("Duplicate analysis failed")
            self.error.emit(str(exc))
        finally:
            if cache is not None:
                cache.close()


class NormWorker(QThread):
    progress = pyqtSignal(int, int)
    planned = pyqtSignal(object)
    done = pyqtSignal(int, int)
    error = pyqtSignal(str)

    def __init__(self, folder, plan=None):
        super().__init__()
        self.folder = Path(folder)
        self.plan = plan

    def run(self) -> None:
        try:
            if self.plan is None:
                plan = pc.plan_normalization(
                    self.folder,
                    progress=lambda c, t: self.progress.emit(c, t),
                    should_cancel=self.isInterruptionRequested,
                )
                if self.isInterruptionRequested():
                    return
                self.planned.emit(plan)
            else:
                moved, errors, _ = pc.apply_normalization(
                    self.plan,
                    self.folder,
                    progress=lambda c, t: self.progress.emit(c, t),
                    should_cancel=self.isInterruptionRequested,
                )
                self.done.emit(moved, errors)
        except Exception as exc:
            log.exception("Normalisation failed")
            self.error.emit(str(exc))


class UndoWorker(QThread):
    done = pyqtSignal(int, int)
    error = pyqtSignal(str)

    def __init__(self, folder):
        super().__init__()
        self.folder = Path(folder)

    def run(self) -> None:
        try:
            done, errors = pc.undo_last_normalization(self.folder)
            self.done.emit(done, errors)
        except Exception as exc:
            log.exception("Undo failed")
            self.error.emit(str(exc))


# ═══════════════════════════════════════════════════════════════
#  DIALOGS
# ═══════════════════════════════════════════════════════════════
class NormPreviewDialog(QDialog):
    def __init__(self, plan, parent=None):
        super().__init__(parent)
        self.setWindowTitle(i18n.t("norm.preview_title"))
        self.resize(980, 640)
        self._plan = list(plan)
        lay = QVBoxLayout(self)
        changes = [e for e in plan if not e.already_named]
        skipped = len(plan) - len(changes)
        dates = [e.date for e in plan]
        conflicts = sum(
            1 for e in changes
            if e.dest.exists() or Path(str(e.dest) + ".photo_sort.json").exists()
        )
        emptied = 0
        folders = {e.src.parent for e in changes if e.src.parent != e.src.parents[0]}
        for folder in folders:
            if folder.exists() and all(
                p in {e.src for e in changes} for p in folder.iterdir()
            ):
                emptied += 1
        lay.addWidget(QLabel(i18n.t("norm.preview_summary", changes=len(changes), skipped=skipped)))
        if dates:
            lay.addWidget(QLabel(i18n.t(
                "norm.preview_dates",
                min=min(dates).strftime("%Y-%m-%d"),
                max=max(dates).strftime("%Y-%m-%d"),
            )))
        info = []
        if conflicts:
            info.append(i18n.t("norm.preview_conflicts", count=conflicts))
        if emptied:
            info.append(i18n.t("norm.preview_emptied", count=emptied))
        if info:
            lbl = QLabel(" · ".join(info))
            lbl.setObjectName("muted")
            lay.addWidget(lbl)
        self.table = QTableWidget(len(changes), 3)
        self.table.setHorizontalHeaderLabels([
            i18n.t("norm.preview_exclude"),
            i18n.t("norm.preview_old"),
            i18n.t("norm.preview_new"),
        ])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for row, entry in enumerate(changes):
            check = QTableWidgetItem("")
            check.setFlags(check.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            check.setCheckState(Qt.CheckState.Checked)
            self.table.setItem(row, 0, check)
            self.table.setItem(row, 1, QTableWidgetItem(str(entry.src)))
            self.table.setItem(row, 2, QTableWidgetItem(str(entry.dest)))
        lay.addWidget(self.table, 1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setText(i18n.t("common.apply"))
        ok.setEnabled(bool(changes))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def selected_plan(self):
        changes = [e for e in self._plan if not e.already_named]
        selected = []
        for row, entry in enumerate(changes):
            item = self.table.item(row, 0)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                selected.append(entry)
        return selected


class DateDialog(QDialog):
    def __init__(self, photo_ids, cat: catalog.Catalog, parent=None):
        super().__init__(parent)
        self.photo_ids = list(photo_ids)
        self.cat = cat
        self.setWindowTitle(i18n.t("dates.title"))
        lay = QVBoxLayout(self)
        form = QFormLayout()
        first = cat.get_photo(self.photo_ids[0]) if self.photo_ids else None
        base = datetime.now()
        if first and first.taken_at:
            try:
                base = datetime.strptime(first.taken_at, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                pass
        self.dt = QDateTimeEdit(QDateTime(base))
        self.dt.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.dt.setCalendarPopup(True)
        form.addRow(i18n.t("dates.photo"), self.dt)
        self.offset = QSpinBox()
        self.offset.setRange(-72, 72)
        self.offset.setSuffix(" h")
        form.addRow(i18n.t("dates.offset"), self.offset)
        lay.addLayout(form)
        hint = QLabel(i18n.t("dates.hint"))
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(i18n.t("dates.apply"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def apply_dates(self) -> int:
        base = self.dt.dateTime().toPyDateTime()
        base = base + timedelta(hours=self.offset.value())
        date_str = base.strftime("%Y-%m-%dT%H:%M:%S")
        session = self.cat.begin_session("dates")
        count = 0
        for pid in self.photo_ids:
            if self.cat.set_date(pid, date_str, "manual", session_id=session):
                count += 1
        self.cat.end_session(session)
        return count


class TagDialog(QDialog):
    def __init__(self, photo_ids, cat: catalog.Catalog, parent=None):
        super().__init__(parent)
        self.photo_ids = list(photo_ids)
        self.cat = cat
        self.setWindowTitle(i18n.t("grid.tag"))
        lay = QVBoxLayout(self)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("tag1, tag2, tag3")
        lay.addWidget(QLabel(i18n.t("common.tags")))
        lay.addWidget(self.edit)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def apply_tags(self) -> int:
        tags = [t.strip() for t in self.edit.text().split(",") if t.strip()]
        session = self.cat.begin_session("tags")
        count = 0
        for pid in self.photo_ids:
            if self.cat.set_tags(pid, tags, session_id=session):
                count += 1
        self.cat.end_session(session)
        return count


class ExportDialog(QDialog):
    def __init__(self, rows, parent=None):
        super().__init__(parent)
        self.rows = list(rows)
        self.setWindowTitle(i18n.t("export.title"))
        self.resize(560, 460)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(i18n.t("grid.count", count=len(self.rows))))
        self.csv_radio = QRadioButton(i18n.t("export.csv"))
        self.folders_radio = QRadioButton(i18n.t("export.folders"))
        self.csv_radio.setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self.csv_radio)
        group.addButton(self.folders_radio)
        self.csv_radio.toggled.connect(self._update_preview)
        lay.addWidget(self.csv_radio)
        lay.addWidget(self.folders_radio)
        form = QFormLayout()
        self.by_combo = QComboBox()
        self.by_combo.addItem(i18n.t("export.by_rating"), "rating")
        self.by_combo.addItem(i18n.t("export.by_date"), "date")
        self.by_combo.currentIndexChanged.connect(self._update_preview)
        form.addRow(i18n.t("common.sort"), self.by_combo)
        self.prefix_cb = QCheckBox(i18n.t("export.prefix"))
        self.prefix_cb.toggled.connect(self._update_preview)
        form.addRow("", self.prefix_cb)
        self.move_cb = QCheckBox(i18n.t("export.move"))
        form.addRow("", self.move_cb)
        dest_row = QHBoxLayout()
        self.dest_edit = QLineEdit()
        browse = QPushButton(i18n.t("export.choose_dest"))
        browse.clicked.connect(self._browse)
        dest_row.addWidget(self.dest_edit, 1)
        dest_row.addWidget(browse)
        form.addRow(i18n.t("export.dest"), dest_row)
        lay.addLayout(form)
        self.preview_lbl = QLabel(i18n.t("export.preview"))
        self.preview_lbl.setObjectName("muted")
        lay.addWidget(self.preview_lbl)
        self.preview_list = QListWidget()
        self.preview_list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.preview_list.setMaximumHeight(140)
        lay.addWidget(self.preview_list, 1)
        self._update_preview()
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(i18n.t("export.run"))
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _update_preview(self, *_):
        self.preview_list.clear()
        if self.csv_radio.isChecked():
            self.preview_list.addItem("photo_sort_export.csv")
            return
        by = self.by_combo.currentData() or "rating"
        prefix = self.prefix_cb.isChecked()
        names = []
        for row in self.rows:
            names.append(f"{ui_common.export_subfolder(row, by)}/{ui_common.export_name(row, prefix)}")
        shown = names[:8]
        self.preview_list.addItems(shown)
        if len(names) > len(shown):
            self.preview_list.addItem(i18n.t("export.preview_more", count=len(names) - len(shown)))

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, i18n.t("export.dest"))
        if d:
            self.dest_edit.setText(d)

    def _accept(self):
        if not self.dest_edit.text().strip():
            QMessageBox.warning(self, i18n.t("common.error"), i18n.t("export.need_dest"))
            return
        self.accept()

    def options(self) -> dict:
        return {
            "mode": "csv" if self.csv_radio.isChecked() else "folders",
            "by": self.by_combo.currentData(),
            "prefix": self.prefix_cb.isChecked(),
            "move": self.move_cb.isChecked(),
            "dest": Path(self.dest_edit.text().strip()),
        }


# ═══════════════════════════════════════════════════════════════
#  PAGES
# ═══════════════════════════════════════════════════════════════
class HomePage(QWidget):
    step_requested = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 28, 32, 28)
        lay.setSpacing(14)
        title = QLabel(i18n.t("home.title"))
        title.setObjectName("title")
        lay.addWidget(title)
        sub = QLabel(i18n.t("home.subtitle"))
        sub.setObjectName("subtitle")
        lay.addWidget(sub)
        self.stats_lbl = QLabel("")
        self.stats_lbl.setObjectName("badge")
        lay.addWidget(self.stats_lbl, alignment=Qt.AlignmentFlag.AlignLeft)

        steps = [
            ("import", "folder", i18n.t("home.step_import"), i18n.t("home.step_import_desc")),
            ("duplicates", "copy", i18n.t("home.step_duplicates"), i18n.t("home.step_duplicates_desc")),
            ("dates", "calendar", i18n.t("home.step_dates"), i18n.t("home.step_dates_desc")),
            ("normalise", "wand", i18n.t("home.step_normalise"), i18n.t("home.step_normalise_desc")),
            ("rank", "grid", i18n.t("home.step_rank"), i18n.t("home.step_rank_desc")),
            ("export", "export", i18n.t("home.step_export"), i18n.t("home.step_export_desc")),
        ]
        grid = QHBoxLayout()
        grid.setSpacing(12)
        for key, icon_name, title_text, desc in steps:
            card = QFrame()
            card.setStyleSheet(
                "QFrame { background-color: #1A1A2E; border: 1px solid #2A2A40;"
                " border-radius: 14px; }"
                " QLabel { color: #E8E8F0; }"
                " QLabel#muted { color: #A0A0B8; }"
                " QPushButton#ghost { color: #E8E8F0; }"
            )
            cl = QVBoxLayout(card)
            cl.setContentsMargins(14, 14, 14, 14)
            cl.setSpacing(6)
            ic = QLabel()
            ic.setPixmap(theme.icon(icon_name, "#9D7FFF", 26).pixmap(26, 26))
            cl.addWidget(ic)
            t = QLabel(title_text)
            t.setStyleSheet("font-weight: 700; font-size: 12pt;")
            cl.addWidget(t)
            d = QLabel(desc)
            d.setObjectName("muted")
            d.setWordWrap(True)
            cl.addWidget(d)
            cl.addStretch()
            btn = QPushButton(i18n.t("home.open"))
            btn.setObjectName("ghost")
            btn.clicked.connect(lambda _, k=key: self.step_requested.emit(k))
            cl.addWidget(btn)
            grid.addWidget(card, 1)
        lay.addLayout(grid, 1)
        hint = QLabel(i18n.t("home.drop_hint"))
        hint.setObjectName("muted")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(hint)

    def update_stats(self, stats: dict) -> None:
        self.stats_lbl.setText(i18n.t(
            "home.stats",
            photos=stats.get("active", 0),
            rated=stats.get("rated", 0),
            trash=stats.get("trashed", 0),
        ))


class DupPage(QWidget):
    def __init__(self, mw: "MainWindow"):
        super().__init__()
        self.mw = mw
        self.groups: list[list[Path]] = []
        self.gidx = 0
        self.midx = 0
        self.w: DupWorker | None = None
        self._gen = 0
        self._current: tuple[Path, Path] | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._reload_current)
        self._build()
        self._shortcuts()
        if getattr(self.mw, "loader", None) is not None:
            self.mw.loader.loaded.connect(ui_common.weak_slot(self, "_on_loaded"))

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.setSpacing(12)
        h = QHBoxLayout()
        title = QLabel(i18n.t("dup.title"))
        title.setObjectName("title")
        h.addWidget(title)
        self.sub = QLabel(i18n.t("dup.subtitle"))
        self.sub.setObjectName("subtitle")
        h.addWidget(self.sub)
        h.addStretch()
        h.addWidget(QLabel(i18n.t("dup.threshold")))
        self.thresh = QSpinBox()
        self.thresh.setRange(0, pc.MAX_THRESHOLD)
        self.thresh.setValue(int(QSettings("photo_sort", "photo_sort").value("duplicates/threshold", pc.DUP_THRESHOLD)))
        self.thresh.valueChanged.connect(lambda v: QSettings("photo_sort", "photo_sort").setValue("duplicates/threshold", int(v)))
        h.addWidget(self.thresh)
        self.cnt = QLabel("")
        self.cnt.setObjectName("badge")
        h.addWidget(self.cnt)
        lay.addLayout(h)
        self.prog = QProgressBar()
        self.prog.setVisible(False)
        lay.addWidget(self.prog)
        self.cmp = QWidget()
        cl = QHBoxLayout(self.cmp)
        cl.setSpacing(12)
        self.left = ui_common.ImageCard("★ " + i18n.t("dup.best"))
        self.right = ui_common.ImageCard(i18n.t("dup.duplicate"))
        cl.addWidget(self.left, 1)
        cl.addWidget(self.right, 1)
        lay.addWidget(self.cmp, 1)
        bl = QHBoxLayout()
        bl.setSpacing(8)
        self.b_prev = QPushButton("↑ " + i18n.t("dup.previous"))
        self.b_prev.setObjectName("ghost")
        self.b_kb = QPushButton("✓ " + i18n.t("dup.keep_best") + "\n[K]")
        self.b_kb.setObjectName("primary")
        self.b_ka = QPushButton(i18n.t("dup.keep_all") + "\n[B]")
        self.b_dr = QPushButton(i18n.t("dup.delete_this") + "\n[→]")
        self.b_dr.setObjectName("danger")
        self.b_dg = QPushButton(i18n.t("dup.delete_group") + "\n[D]")
        self.b_dg.setObjectName("danger")
        for b in (self.b_prev, self.b_kb, self.b_ka, self.b_dr, self.b_dg):
            b.setFixedHeight(50)
            b.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            bl.addWidget(b, 1)
        lay.addLayout(bl)
        self.b_prev.clicked.connect(self.prev)
        self.b_kb.clicked.connect(self.keep_best)
        self.b_ka.clicked.connect(self.keep_all)
        self.b_dr.clicked.connect(self.delete_right)
        self.b_dg.clicked.connect(self.delete_group)
        self.empty = QLabel("")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setObjectName("subtitle")
        self.empty.setVisible(False)
        lay.addWidget(self.empty)

    def _shortcuts(self):
        QShortcut(QKeySequence(Qt.Key.Key_Up), self, activated=self.prev)
        QShortcut(QKeySequence(Qt.Key.Key_Left), self, activated=self.prev)
        QShortcut(QKeySequence(Qt.Key.Key_K), self, activated=self.keep_best)
        QShortcut(QKeySequence(Qt.Key.Key_B), self, activated=self.keep_all)
        QShortcut(QKeySequence(Qt.Key.Key_Right), self, activated=self.delete_right)
        QShortcut(QKeySequence(Qt.Key.Key_D), self, activated=self.delete_group)

    def is_busy(self) -> bool:
        return self.w is not None and self.w.isRunning()

    def start(self):
        folder = self.mw.current_folder
        if not folder or self.is_busy():
            return
        self.groups = []
        self.gidx = 0
        self.midx = 0
        self._current = None
        self._gen += 1
        self.prog.setVisible(True)
        self.prog.setValue(0)
        self.cmp.setVisible(False)
        self.empty.setVisible(False)
        self.cnt.setText("")
        self.sub.setText(i18n.t("dup.analyzing"))
        self.w = DupWorker(folder, threshold=self.thresh.value())
        self.w.progress.connect(lambda c, t: self.prog.setValue(int(c / max(t, 1) * 100)))
        self.w.done.connect(self._done)
        self.w.error.connect(self._error)
        self.w.start()

    def _error(self, msg: str):
        self.prog.setVisible(False)
        self.sub.setText(f"{i18n.t('common.error')} : {msg}")
        self.empty.setText(msg)
        self.empty.setVisible(True)

    def _done(self, groups, errors: int, total: int):
        self.prog.setVisible(False)
        folder = self.mw.current_folder
        kept = pc.load_kept(folder) if folder else set()
        groups = [g for g in groups if pc.group_signature(g) not in kept]
        self.groups = groups
        self.gidx = 0
        self.midx = 0
        if total == 0:
            self.cmp.setVisible(False)
            self.empty.setText(i18n.t("dup.no_photos"))
            self.empty.setVisible(True)
            return
        if not groups:
            self.cmp.setVisible(False)
            self.empty.setText("✓ " + i18n.t("dup.none"))
            self.empty.setVisible(True)
            suffix = i18n.t("dup.unreadable", count=errors) if errors else ""
            self.sub.setText(i18n.t("dup.none") + suffix)
            return
        self.cmp.setVisible(True)
        self.empty.setVisible(False)
        suffix = i18n.t("dup.unreadable", count=errors) if errors else ""
        self.sub.setText(i18n.t("dup.found", count=len(groups)) + suffix)
        self._show()

    def _existing_group(self) -> list[Path]:
        if self.gidx >= len(self.groups):
            return []
        return [p for p in self.groups[self.gidx] if p.exists()]

    def _show(self):
        while self.gidx < len(self.groups):
            group = self._existing_group()
            if len(group) < 2:
                self.gidx += 1
                self.midx = 0
                continue
            guardian = pc.choose_guardian(group)
            others = [p for p in group if p != guardian]
            if not others:
                self.gidx += 1
                self.midx = 0
                continue
            if self.midx >= len(others):
                self.midx = 0
            self._current = (guardian, others[self.midx])
            self.cnt.setText(i18n.t(
                "dup.group_counter", group=self.gidx + 1, groups=len(self.groups),
                member=self.midx + 1, members=len(others),
            ))
            self._request_images(guardian, others[self.midx])
            return
        self.cmp.setVisible(False)
        self.empty.setText("✓ " + i18n.t("dup.all_done"))
        self.empty.setVisible(True)
        self.cnt.setText("")
        self._current = None

    def _request_images(self, left: Path, right: Path):
        self._gen += 1
        gen = self._gen
        size = self.left.img.size()
        bw, bh = max(1, size.width()), max(1, size.height())
        self.left.show_loading(left)
        self.right.show_loading(right)
        self.mw.loader.request(left, bw, bh, gen)
        self.mw.loader.request(right, bw, bh, gen)

    def _on_loaded(self, gen: int, path: str, pm, dims, err: str):
        if gen != self._gen or self._current is None:
            return
        if isinstance(pm, QImage):
            pm = QPixmap.fromImage(pm)
        left, right = self._current
        if path == str(left):
            self.left.set_result(pm, dims, err, left)
        elif path == str(right):
            self.right.set_result(pm, dims, err, right)

    def _reload_current(self):
        if self._current is not None:
            self._request_images(*self._current)

    def _trash(self, paths):
        if not paths:
            return
        count, session = self.mw.trash_paths(paths)
        if count:
            self.mw.show_toast(
                i18n.t("toast.trashed", count=count),
                i18n.t("toast.undo"),
                lambda s=session: self.mw.undo_session(s),
            )

    def _advance_group(self):
        self.gidx += 1
        self.midx = 0
        self._show()

    def keep_best(self):
        group = self._existing_group()
        if len(group) < 2:
            return
        guardian = pc.choose_guardian(group)
        self._trash([p for p in group if p != guardian])
        self._advance_group()

    def keep_all(self):
        group = self._existing_group()
        if len(group) < 2:
            return
        folder = self.mw.current_folder
        kept = pc.load_kept(folder)
        kept.add(pc.group_signature(group))
        pc.save_kept(folder, kept)
        self._advance_group()

    def delete_right(self):
        if self._current is None:
            return
        _, right = self._current
        self._trash([right])
        if self.gidx < len(self.groups):
            self.groups[self.gidx] = [p for p in self.groups[self.gidx] if p != right]
        self._show()

    def delete_group(self):
        group = self._existing_group()
        if not group:
            return
        self._trash(group)
        self._advance_group()

    def prev(self):
        if self.gidx == 0:
            if self.midx > 0:
                self.midx -= 1
                self._show()
            return
        self.gidx -= 1
        self.midx = 0
        self._show()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._current is not None:
            self._timer.start(150)

    def shutdown(self) -> None:
        self._timer.stop()

    def reset(self):
        self._timer.stop()
        if self.w is not None and self.w.isRunning():
            self.w.requestInterruption()
            self.w.wait()
        self.groups = []
        self.gidx = 0
        self.midx = 0
        self._current = None
        self._gen += 1
        self.prog.setVisible(False)
        self.cmp.setVisible(False)
        self.empty.setVisible(False)
        self.cnt.setText("")
        self.sub.setText(i18n.t("dup.subtitle"))
        self.left.clear()
        self.right.clear()


class NormPage(QWidget):
    def __init__(self, mw: "MainWindow"):
        super().__init__()
        self.mw = mw
        self.w: NormWorker | None = None
        self.undo_w: UndoWorker | None = None
        self.plan = None
        self._build()

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 28, 32, 28)
        lay.setSpacing(16)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title = QLabel(i18n.t("norm.title"))
        title.setObjectName("title")
        lay.addWidget(title)
        desc = QLabel(i18n.t("norm.desc"))
        desc.setObjectName("subtitle")
        lay.addWidget(desc)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.btn = QPushButton(i18n.t("norm.preview"))
        self.btn.setObjectName("primary")
        self.btn.setFixedSize(260, 50)
        self.btn.clicked.connect(self.start)
        row.addWidget(self.btn)
        self.undo_btn = QPushButton(i18n.t("norm.undo_last"))
        self.undo_btn.setObjectName("ghost")
        self.undo_btn.setFixedSize(180, 50)
        self.undo_btn.clicked.connect(self.undo)
        row.addWidget(self.undo_btn)
        row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addLayout(row)
        self.prog = QProgressBar()
        self.prog.setVisible(False)
        self.prog.setFixedWidth(420)
        lay.addWidget(self.prog, alignment=Qt.AlignmentFlag.AlignCenter)
        self.st = QLabel("")
        self.st.setObjectName("muted")
        lay.addWidget(self.st)
        self.res = QLabel("")
        self.res.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.res.setWordWrap(True)
        lay.addWidget(self.res)

    def is_busy(self) -> bool:
        return (self.w is not None and self.w.isRunning()) or (
            self.undo_w is not None and self.undo_w.isRunning()
        )

    def start(self):
        folder = self.mw.current_folder
        if not folder or self.is_busy():
            return
        self.btn.setVisible(False)
        self.undo_btn.setEnabled(False)
        self.prog.setVisible(True)
        self.prog.setValue(0)
        self.st.setText(i18n.t("norm.reading"))
        self.res.setText("")
        self.plan = None
        self.w = NormWorker(folder)
        self.w.progress.connect(self._prog)
        self.w.planned.connect(self._planned)
        self.w.error.connect(self._error)
        self.w.start()

    def _prog(self, c: int, t: int):
        self.prog.setValue(int(c / max(t, 1) * 100))

    def _planned(self, plan):
        self.prog.setVisible(False)
        self.st.setText("")
        if not plan:
            self.res.setText(i18n.t("norm.no_photos"))
            self.btn.setVisible(True)
            self.undo_btn.setEnabled(True)
            return
        if all(e.already_named for e in plan):
            self.res.setText(i18n.t("norm.nothing"))
            self.btn.setVisible(True)
            self.undo_btn.setEnabled(True)
            return
        dialog = NormPreviewDialog(plan, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            self.st.setText(i18n.t("norm.cancelled"))
            self.btn.setVisible(True)
            self.undo_btn.setEnabled(True)
            return
        selected = dialog.selected_plan()
        if not selected:
            self.st.setText(i18n.t("norm.cancelled"))
            self.btn.setVisible(True)
            self.undo_btn.setEnabled(True)
            return
        self.plan = selected
        self.btn.setVisible(False)
        self.prog.setVisible(True)
        self.prog.setValue(0)
        self.st.setText(i18n.t("norm.applying"))
        old = self.w
        if old is not None and old.isRunning():
            old.wait()
        self.w = NormWorker(self.mw.current_folder, plan=selected)
        self.w.progress.connect(self._prog)
        self.w.done.connect(self._done)
        self.w.error.connect(self._error)
        self.w.start()

    def _done(self, moved: int, errors: int):
        self.prog.setVisible(False)
        self.st.setText("")
        self.btn.setVisible(True)
        self.undo_btn.setEnabled(True)
        if errors:
            self.res.setText(i18n.t("norm.done_errors", moved=moved, errors=errors))
        elif moved == 0:
            self.res.setText(i18n.t("norm.nothing"))
        else:
            self.res.setText(i18n.t("norm.done", moved=moved))
            self.mw.show_toast(
                i18n.t("norm.done", moved=moved),
                i18n.t("toast.undo"),
                self.undo,
            )
        self.mw.on_data_changed()

    def _error(self, msg: str):
        self.prog.setVisible(False)
        self.st.setText("")
        self.btn.setVisible(True)
        self.undo_btn.setEnabled(True)
        self.res.setText(f"{i18n.t('common.error')} : {msg}")

    def undo(self):
        folder = self.mw.current_folder
        if not folder or self.is_busy():
            return
        self.undo_btn.setEnabled(False)
        self.st.setText(i18n.t("norm.applying"))
        self.undo_w = UndoWorker(folder)
        self.undo_w.done.connect(self._undo_done)
        self.undo_w.error.connect(self._error)
        self.undo_w.start()

    def _undo_done(self, done: int, errors: int):
        self.undo_btn.setEnabled(True)
        self.st.setText("")
        if errors:
            self.res.setText(i18n.t("norm.undo_errors", count=done, errors=errors))
        else:
            self.res.setText(i18n.t("norm.undo_done", count=done))
        self.mw.on_data_changed()

    def reset(self):
        if self.w is not None and self.w.isRunning():
            self.w.requestInterruption()
            self.w.wait()
        if self.undo_w is not None and self.undo_w.isRunning():
            self.undo_w.wait()
        self.plan = None
        self.prog.setVisible(False)
        self.st.setText("")
        self.res.setText("")
        self.btn.setVisible(True)
        self.undo_btn.setEnabled(True)


class TrashPage(QWidget):
    def __init__(self, mw: "MainWindow"):
        super().__init__()
        self.mw = mw
        self._build()

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.setSpacing(12)
        header = QHBoxLayout()
        title = QLabel(i18n.t("trash.title"))
        title.setObjectName("title")
        header.addWidget(title)
        header.addStretch()
        self.size_lbl = QLabel("")
        self.size_lbl.setObjectName("badge")
        header.addWidget(self.size_lbl)
        lay.addLayout(header)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([
            i18n.t("common.name"), i18n.t("trash.original"),
            i18n.t("common.size"), i18n.t("trash.deleted_at"),
        ])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.restore_btn = QPushButton(i18n.t("trash.restore"))
        self.restore_btn.setObjectName("primary")
        self.restore_btn.clicked.connect(self.restore_selected)
        row.addWidget(self.restore_btn)
        self.purge_btn = QPushButton(i18n.t("trash.purge"))
        self.purge_btn.setObjectName("danger")
        self.purge_btn.clicked.connect(self.purge)
        row.addWidget(self.purge_btn)
        refresh = QPushButton(i18n.t("grid.rescan"))
        refresh.clicked.connect(self.refresh)
        row.addWidget(refresh)
        row.addStretch()
        lay.addLayout(row)

    def refresh(self):
        rows = self.mw.catalog.list_trash()
        self.table.setRowCount(len(rows))
        total = 0
        for i, row in enumerate(rows):
            item = QTableWidgetItem(Path(row["original_path"]).name)
            item.setData(Qt.ItemDataRole.UserRole, row["id"])
            self.table.setItem(i, 0, item)
            self.table.setItem(i, 1, QTableWidgetItem(row["original_path"]))
            self.table.setItem(i, 2, QTableWidgetItem(f"{row['size_bytes'] / (1024*1024):.1f} Mo"))
            self.table.setItem(i, 3, QTableWidgetItem(row["deleted_at"]))
            total += row["size_bytes"]
        self.size_lbl.setText(i18n.t("trash.size", size=f"{total / (1024*1024):.1f} Mo"))
        self.restore_btn.setEnabled(bool(rows))
        self.purge_btn.setEnabled(bool(rows))

    def restore_selected(self):
        row = self.table.currentRow()
        if row < 0:
            return
        item = self.table.item(row, 0)
        trash_id = item.data(Qt.ItemDataRole.UserRole)
        if self.mw.catalog.restore_trash(int(trash_id)) is not None:
            self.mw.show_toast(i18n.t("trash.restored"))
        self.refresh()
        self.mw.on_data_changed()

    def purge(self):
        reply = QMessageBox.question(
            self, i18n.t("trash.purge"), i18n.t("trash.purge_confirm"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        count = self.mw.catalog.purge_trash()
        self.mw.show_toast(i18n.t("toast.trashed", count=count))
        self.refresh()
        self.mw.on_data_changed()


class SettingsPage(QWidget):
    theme_changed = pyqtSignal(str)
    font_size_changed = pyqtSignal(int)
    threshold_changed = pyqtSignal(int)
    migrate_requested = pyqtSignal()
    export_requested = pyqtSignal()
    xmp_export_requested = pyqtSignal()
    xmp_import_requested = pyqtSignal()

    def __init__(self, mw: "MainWindow"):
        super().__init__()
        self.mw = mw
        self._build()

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 28, 32, 28)
        lay.setSpacing(16)
        title = QLabel(i18n.t("settings.title"))
        title.setObjectName("title")
        lay.addWidget(title)
        form = QFormLayout()
        form.setSpacing(12)
        self.theme_combo = QComboBox()
        self.theme_combo.addItem(i18n.t("nav.theme_dark"), "dark")
        self.theme_combo.addItem(i18n.t("nav.theme_light"), "light")
        self.theme_combo.currentIndexChanged.connect(
            lambda: self.theme_changed.emit(self.theme_combo.currentData())
        )
        form.addRow(i18n.t("settings.theme"), self.theme_combo)
        self.font_spin = QSpinBox()
        self.font_spin.setRange(8, 18)
        self.font_spin.valueChanged.connect(self.font_size_changed.emit)
        form.addRow(i18n.t("settings.font_size"), self.font_spin)
        self.thresh_spin = QSpinBox()
        self.thresh_spin.setRange(0, pc.MAX_THRESHOLD)
        self.thresh_spin.valueChanged.connect(self.threshold_changed.emit)
        form.addRow(i18n.t("settings.threshold"), self.thresh_spin)
        form.addRow(i18n.t("settings.cache_dir"), QLabel(str(self.mw.catalog.db_path.parent)))
        lay.addLayout(form)
        row = QHBoxLayout()
        self.migrate_btn = QPushButton(i18n.t("settings.migrate"))
        self.migrate_btn.clicked.connect(self.migrate_requested.emit)
        row.addWidget(self.migrate_btn)
        self.export_btn = QPushButton(i18n.t("settings.export"))
        self.export_btn.clicked.connect(self.export_requested.emit)
        row.addWidget(self.export_btn)
        row.addStretch()
        lay.addLayout(row)
        xmp_row = QHBoxLayout()
        self.xmp_export_btn = QPushButton(i18n.t("settings.xmp_export"))
        self.xmp_export_btn.clicked.connect(self.xmp_export_requested.emit)
        xmp_row.addWidget(self.xmp_export_btn)
        self.xmp_import_btn = QPushButton(i18n.t("settings.xmp_import"))
        self.xmp_import_btn.clicked.connect(self.xmp_import_requested.emit)
        xmp_row.addWidget(self.xmp_import_btn)
        xmp_row.addStretch()
        lay.addLayout(xmp_row)
        about = QLabel(i18n.t("settings.version"))
        about.setObjectName("muted")
        lay.addWidget(about)
        lay.addStretch()

    def load_settings(self, theme_name: str, font_size: int, threshold: int):
        self.theme_combo.blockSignals(True)
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(theme_name)))
        self.theme_combo.blockSignals(False)
        self.font_spin.blockSignals(True)
        self.font_spin.setValue(int(font_size))
        self.font_spin.blockSignals(False)
        self.thresh_spin.blockSignals(True)
        self.thresh_spin.setValue(int(threshold))
        self.thresh_spin.blockSignals(False)


# ═══════════════════════════════════════════════════════════════
#  MAIN WINDOW
# ═══════════════════════════════════════════════════════════════
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(i18n.t("app.title"))
        self.setMinimumSize(1180, 760)
        self.resize(1440, 920)
        self.setAcceptDrops(True)
        self.settings = QSettings("photo_sort", "photo_sort")
        self.theme_name = str(self.settings.value("theme", "dark"))
        self.font_size = int(self.settings.value("font_size", 10))
        self.current_folder: str | None = None
        self.catalog = catalog.Catalog()
        self.loader = ui_common.ImageLoader()
        self.loader.start()
        self.thumb_loader = ui_common.ThumbnailLoader()
        self.thumb_loader.start()
        self.scan_w: ui_common.ScanWorker | None = None
        self.mig_w: ui_common.MigrationWorker | None = None
        self.exp_w: ui_common.ExportWorker | None = None
        self._build()
        self._shortcuts()
        self.toast = ui_common.Toast(self)
        self.apply_theme(self.theme_name, save=False)
        self.settings_page.load_settings(
            self.theme_name, self.font_size,
            int(self.settings.value("duplicates/threshold", pc.DUP_THRESHOLD)),
        )
        last = self.settings.value("last_folder", "")
        if last and Path(str(last)).is_dir():
            self._set_folder(str(last))

    def _build(self):
        central = QWidget()
        self.setCentralWidget(central)
        ml = QHBoxLayout(central)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(0)

        sidebar = QFrame()
        sidebar.setFixedWidth(240)
        sidebar.setStyleSheet(
            "QFrame { background-color: #14141F; border-right: 1px solid #2A2A40; }"
            " QPushButton#nav, QPushButton#ghost { color: #E8E8F0; }"
            " QPushButton#nav:hover, QPushButton#ghost:hover { background-color: #2A2A40; }"
            " QLabel#muted { color: #A0A0B8; }"
            " QLabel#badge { color: #E8E8F0; background-color: #1A1A2E; }"
        )
        sl = QVBoxLayout(sidebar)
        sl.setContentsMargins(14, 18, 14, 14)
        sl.setSpacing(10)
        logo = QLabel("photo_sort")
        logo.setStyleSheet("font-size: 20px; font-weight: 800; color: #9D7FFF;")
        sl.addWidget(logo)
        tag = QLabel(i18n.t("app.tagline"))
        tag.setObjectName("muted")
        sl.addWidget(tag)
        sl.addSpacing(6)
        self.folder_lbl = QLabel(i18n.t("nav.no_folder"))
        self.folder_lbl.setWordWrap(True)
        self.folder_lbl.setObjectName("badge")
        sl.addWidget(self.folder_lbl)
        self.folder_btn = QPushButton(i18n.t("nav.select_folder"))
        self.folder_btn.setObjectName("primary")
        self.folder_btn.clicked.connect(self._select_folder)
        sl.addWidget(self.folder_btn)
        sl.addSpacing(8)
        self.nav_buttons: list[ui_common.ModeButton] = []
        nav = [
            ("home", "nav.home", 0),
            ("grid", "nav.grid", 1),
            ("copy", "nav.duplicates", 2),
            ("wand", "nav.normalise", 3),
            ("trash", "nav.trash", 4),
            ("settings", "nav.settings", 5),
        ]
        for icon_name, key, idx in nav:
            btn = ui_common.ModeButton(icon_name, i18n.t(key))
            btn.clicked.connect(lambda _, i=idx: self._switch(i))
            sl.addWidget(btn)
            self.nav_buttons.append(btn)
        sl.addStretch()
        self.theme_btn = QPushButton("")
        self.theme_btn.setObjectName("ghost")
        self.theme_btn.clicked.connect(self.toggle_theme)
        sl.addWidget(self.theme_btn)
        self.help_btn = QPushButton("? " + i18n.t("nav.help"))
        self.help_btn.setObjectName("ghost")
        self.help_btn.clicked.connect(self.show_help)
        sl.addWidget(self.help_btn)
        version = QLabel("v2.0")
        version.setObjectName("muted")
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sl.addWidget(version)
        ml.addWidget(sidebar)

        self.stack = QStackedWidget()
        self.home = HomePage()
        self.grid = ui_grid.GridPage(self.catalog, self.thumb_loader)
        self.dup = DupPage(self)
        self.norm = NormPage(self)
        self.trash = TrashPage(self)
        self.settings_page = SettingsPage(self)
        self.culling = ui_culling.CullingPage(self.catalog, self.loader, self.thumb_loader)
        for page in (self.home, self.grid, self.dup, self.norm, self.trash,
                     self.settings_page, self.culling):
            self.stack.addWidget(page)
        ml.addWidget(self.stack, 1)

        self.status = self.statusBar()
        self.status_lbl = QLabel("")
        self.status.addWidget(self.status_lbl)

        self.home.step_requested.connect(self._on_step)
        self.grid.photo_activated.connect(self.open_culling)
        self.grid.rating_changed.connect(self._on_rating_changed)
        self.grid.trashed.connect(self._on_grid_trashed)
        self.grid.export_requested.connect(self.open_export)
        self.grid.dates_requested.connect(self.open_dates)
        self.grid.tags_requested.connect(self.open_tags)
        self.grid.rescan_requested.connect(self._start_scan)
        self.grid.migrate_requested.connect(self._migrate_legacy)
        self.culling.back_requested.connect(self._back_from_culling)
        self.culling.rating_changed.connect(self._on_rating_changed)
        self.culling.date_requested.connect(lambda pid: self.open_dates([pid]))
        self.settings_page.theme_changed.connect(self.apply_theme)
        self.settings_page.font_size_changed.connect(self.apply_font_size)
        self.settings_page.threshold_changed.connect(
            lambda v: self.settings.setValue("duplicates/threshold", int(v))
        )
        self.settings_page.migrate_requested.connect(self._migrate_legacy)
        self.settings_page.export_requested.connect(lambda: self.open_export([]))
        self.settings_page.xmp_export_requested.connect(self.export_xmp_ui)
        self.settings_page.xmp_import_requested.connect(self.import_xmp_ui)

    def _shortcuts(self):
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self._select_folder)
        for i in range(1, 6):
            QShortcut(QKeySequence(f"Ctrl+{i}"), self, activated=lambda n=i: self._switch(n))
        QShortcut(QKeySequence("?"), self, activated=self.show_help)
        QShortcut(QKeySequence("F5"), self, activated=self._start_scan)
        QShortcut(QKeySequence("Ctrl+Z"), self, activated=self._undo_last)

    # ── theme / settings ─────────────────────────────────────────────────
    def apply_theme(self, name: str, save: bool = True) -> None:
        self.theme_name = "light" if name == "light" else "dark"
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(theme.stylesheet(self.theme_name, self.font_size))
        self.grid.set_theme(self.theme_name)
        self.culling.set_theme(self.theme_name)
        self.theme_btn.setText(
            ("☀ " + i18n.t("nav.theme_light"))
            if self.theme_name == "dark"
            else ("☾ " + i18n.t("nav.theme_dark"))
        )
        if save:
            self.settings.setValue("theme", self.theme_name)

    def apply_font_size(self, size: int) -> None:
        self.font_size = int(size)
        self.settings.setValue("font_size", self.font_size)
        self.apply_theme(self.theme_name, save=False)

    def toggle_theme(self) -> None:
        self.apply_theme("light" if self.theme_name == "dark" else "dark")
        self.settings_page.load_settings(
            self.theme_name, self.font_size,
            int(self.settings.value("duplicates/threshold", pc.DUP_THRESHOLD)),
        )

    def show_help(self) -> None:
        ui_common.HelpDialog(self).exec()

    # ── folder / scan ────────────────────────────────────────────────────
    def _is_busy(self) -> bool:
        workers = (self.scan_w, self.mig_w, self.exp_w)
        return any(w is not None and w.isRunning() for w in workers) or (
            self.dup.is_busy() or self.norm.is_busy()
        )

    def _select_folder(self):
        if self._is_busy():
            QMessageBox.warning(self, i18n.t("common.busy"), i18n.t("common.busy"))
            return
        d = QFileDialog.getExistingDirectory(self, i18n.t("nav.select_folder"))
        if d:
            self._set_folder(d)

    def _set_folder(self, d: str):
        self.current_folder = d
        self.folder_lbl.setText(Path(d).name)
        self.folder_lbl.setToolTip(d)
        self.settings.setValue("last_folder", d)
        self.grid.reset()
        self.dup.reset()
        self.norm.reset()
        self.culling.reset()
        self._start_scan()

    def _start_scan(self):
        if not self.current_folder:
            return
        if self.scan_w is not None and self.scan_w.isRunning():
            return
        self.status_lbl.setText(i18n.t("nav.busy"))
        self.scan_w = ui_common.ScanWorker(
            self.current_folder, self.catalog.db_path,
            self.catalog.thumbs_dir, self.catalog.trash_dir,
        )
        self.scan_w.progress.connect(self._on_scan_progress)
        self.scan_w.done.connect(self._on_scan_done)
        self.scan_w.error.connect(self._on_scan_error)
        self.scan_w.start()

    def _on_scan_progress(self, c: int, t: int):
        self.status_lbl.setText(f"{i18n.t('nav.busy')} {c}/{t}")

    def _on_scan_done(self, stats):
        self.status_lbl.setText(i18n.t("toast.scanned", count=stats.total))
        self.show_toast(i18n.t("toast.scanned", count=stats.total))
        self.on_data_changed()
        self._check_migration()

    def _on_scan_error(self, msg: str):
        self.status_lbl.setText("")
        self.show_toast(i18n.t("error.scan", message=msg))

    def _check_migration(self):
        paths = self.catalog.legacy_rating_paths()
        if not paths:
            return
        reply = QMessageBox.question(
            self, i18n.t("grid.migrate"),
            i18n.t("grid.migrate_prompt", count=len(paths)),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._run_migration(paths)

    def _migrate_legacy(self):
        paths = self.catalog.legacy_rating_paths()
        if not paths:
            self.show_toast(i18n.t("norm.nothing"))
            return
        self._run_migration(paths)

    def _run_migration(self, paths):
        if self.mig_w is not None and self.mig_w.isRunning():
            return
        self.mig_w = ui_common.MigrationWorker(paths)
        self.mig_w.done.connect(self._on_migration_done)
        self.mig_w.error.connect(lambda m: self.show_toast(i18n.t("error.migrate", message=m)))
        self.mig_w.start()

    def _on_migration_done(self, result):
        self.show_toast(i18n.t("toast.migrated"))
        self.status_lbl.setText(i18n.t(
            "settings.migrate_done", migrated=result.migrated,
            renamed=result.renamed, conflicts=len(result.conflicts),
        ))
        self._start_scan()

    def on_data_changed(self):
        self.grid.refresh()
        self.home.update_stats(self.catalog.stats())
        self.trash.refresh()

    def _on_rating_changed(self, *args):
        self.home.update_stats(self.catalog.stats())
        if self.stack.currentWidget() is self.culling:
            self.grid.refresh()

    def _on_grid_trashed(self, count: int):
        self.show_toast(
            i18n.t("toast.trashed", count=count),
            i18n.t("toast.undo"),
            self._undo_last,
        )
        self.on_data_changed()

    def _undo_last(self):
        result = self.catalog.undo_last()
        if result.undone:
            self.show_toast(i18n.t("toast.undo"))
        self.on_data_changed()

    def undo_session(self, session_id: int):
        self.catalog.undo_last(session_id)
        self.on_data_changed()

    def trash_paths(self, paths) -> tuple[int, int | None]:
        session = self.catalog.begin_session("trash")
        count = 0
        for path in paths:
            pid = self.catalog.id_for_path(path)
            if pid is not None:
                if self.catalog.trash_photo(pid, session_id=session) is not None:
                    count += 1
            else:
                src = Path(path)
                if src.exists():
                    dest = self.catalog.trash_dir / src.name
                    n = 1
                    while dest.exists():
                        dest = self.catalog.trash_dir / f"{src.stem}_{n}{src.suffix}"
                        n += 1
                    src.rename(dest)
                    count += 1
        self.catalog.end_session(session)
        return count, session

    # ── navigation ───────────────────────────────────────────────────────
    def _switch(self, idx: int):
        if self._is_busy():
            QMessageBox.warning(self, i18n.t("common.busy"), i18n.t("common.busy"))
            return
        self.stack.setCurrentIndex(idx)
        for i, btn in enumerate(self.nav_buttons):
            btn.setChecked(i == idx)
        if idx == 1:
            self.grid.refresh()
        elif idx == 2:
            self.dup.start()
        elif idx == 4:
            self.trash.refresh()
        elif idx == 0:
            self.home.update_stats(self.catalog.stats())

    def _on_step(self, key: str):
        if key == "import":
            self._select_folder()
        elif key == "duplicates":
            self._switch(2)
        elif key == "dates":
            self._switch(1)
            self.open_dates(self.grid.selected_photo_ids() or [r.id for r in self.grid.model.rows[:1]])
        elif key == "normalise":
            self._switch(3)
        elif key == "rank":
            self._switch(1)
        elif key == "export":
            self.open_export([])

    def export_xmp_ui(self):
        rows = self.grid.model.rows or self.catalog.query()
        if not rows:
            self.show_toast(i18n.t("norm.nothing"))
            return
        count = 0
        skipped = 0
        for row in rows:
            photo = Path(row.path)
            dest = Path(str(photo) + ".xmp")
            if dest.exists():
                skipped += 1
                continue
            sc, _ = sidecar.read_sidecar(photo)
            sc = sc or sidecar.Sidecar()
            try:
                sidecar.export_xmp(photo, sc, dest)
                count += 1
            except OSError:
                skipped += 1
        self.show_toast(i18n.t("settings.xmp_export_done", count=count, skipped=skipped))

    def import_xmp_ui(self):
        rows = self.grid.model.rows or self.catalog.query()
        if not rows:
            self.show_toast(i18n.t("norm.nothing"))
            return
        session = self.catalog.begin_session("xmp")
        count = 0
        for row in rows:
            xmp = Path(str(row.path) + ".xmp")
            if not xmp.exists():
                continue
            sc = sidecar.import_xmp(xmp)
            if sc is None:
                continue
            self.catalog.set_rating(row.id, sc.rating, session_id=session)
            self.catalog.set_color(row.id, sc.color, session_id=session)
            self.catalog.set_favorite(row.id, sc.favorite, session_id=session)
            if sc.tags:
                self.catalog.set_tags(row.id, sc.tags, session_id=session)
            if sc.date:
                self.catalog.set_date(
                    row.id, sc.date, sc.date_source or "manual", session_id=session
                )
            count += 1
        self.catalog.end_session(session)
        self.show_toast(i18n.t("settings.xmp_import_done", count=count))
        self.on_data_changed()

    def open_culling(self, photo_id: int):
        ids = [r.id for r in self.grid.model.rows]
        if not ids:
            return
        self.culling.open_photos(ids, photo_id)
        self.stack.setCurrentWidget(self.culling)
        for btn in self.nav_buttons:
            btn.setChecked(False)

    def _back_from_culling(self):
        self.stack.setCurrentIndex(1)
        for i, btn in enumerate(self.nav_buttons):
            btn.setChecked(i == 1)
        self.grid.refresh()

    # ── dialogs / actions ────────────────────────────────────────────────
    def open_dates(self, ids):
        if not ids:
            return
        dialog = DateDialog(ids, self.catalog, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            count = dialog.apply_dates()
            self.show_toast(i18n.t("dates.apply") + f" ({count})")
            self.on_data_changed()
            if self.stack.currentWidget() is self.culling:
                self.culling._show_index(self.culling.idx)

    def open_tags(self, ids):
        if not ids:
            return
        dialog = TagDialog(ids, self.catalog, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            dialog.apply_tags()
            self.on_data_changed()

    def open_export(self, ids):
        rows = [self.catalog.get_photo(i) for i in ids] if ids else self.grid.model.rows
        rows = [r for r in rows if r is not None]
        if not rows:
            return
        dialog = ExportDialog(rows, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        opts = dialog.options()
        self.exp_w = ui_common.ExportWorker(
            rows, opts["dest"], opts["mode"], opts["by"],
            opts["prefix"], opts["move"],
        )
        self.exp_w.progress.connect(self._on_scan_progress)
        self.exp_w.done.connect(lambda n: self._on_export_done(n))
        self.exp_w.error.connect(lambda m: self.show_toast(i18n.t("error.export", message=m)))
        self.exp_w.start()

    def _on_export_done(self, count: int):
        self.status_lbl.setText(i18n.t("export.done", count=count))
        self.show_toast(i18n.t("export.done", count=count))
        self.on_data_changed()

    # ── toast / drag & drop / close ──────────────────────────────────────
    def show_toast(self, text: str, action_text: str = "", callback=None):
        self.toast.show_message(text, action_text, callback)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "toast"):
            self.toast.reposition()

    def dragEnterEvent(self, event):
        mime = event.mimeData()
        if mime.hasUrls() and any(u.isLocalFile() for u in mime.urls()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            if url.isLocalFile():
                path = Path(url.toLocalFile())
                if path.is_dir():
                    if self._is_busy():
                        QMessageBox.warning(self, i18n.t("common.busy"), i18n.t("common.busy"))
                    else:
                        self._set_folder(str(path))
                    break
        event.acceptProposedAction()

    def closeEvent(self, event):
        self.grid.shutdown()
        self.dup.shutdown()
        self.toast.stop()
        for worker in (self.scan_w, self.mig_w, self.exp_w, self.dup.w,
                       self.norm.w, self.norm.undo_w):
            if worker is not None and worker.isRunning():
                worker.requestInterruption()
                worker.wait()
        self.loader.stop()
        self.loader.wait()
        self.thumb_loader.stop()
        self.thumb_loader.wait()
        try:
            self.catalog.close()
        except Exception:
            pass
        super().closeEvent(event)


def main():
    setup_logging()
    app = QApplication(sys.argv)
    app.setOrganizationName("photo_sort")
    app.setApplicationName("photo_sort")
    app.setFont(QFont("Inter", 10))
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
