#!/usr/bin/env python3
"""
photo_sort — A modern photo sorting application.

Modes:
  1. Duplicate Deleter — Find and remove duplicate/similar photos
  2. Name Normaliser   — Flatten & rename photos to YYYY_MM_DD_ID
  3. Photo Ranker      — Rate photos 1-5 ($) with keyboard shortcuts
"""
from __future__ import annotations

import logging
import os
import queue
import sys
from collections import OrderedDict
from pathlib import Path

from PIL import Image, ImageOps
from PyQt6.QtCore import QSettings, QSize, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QImage,
    QImageIOHandler,
    QImageReader,
    QKeySequence,
    QPixmap,
    QShortcut,
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

import core as pc

log = logging.getLogger(__name__)

# ═══════════════════════════════════════════════════════════════
#  CONFIGURATION
# ═══════════════════════════════════════════════════════════════
TRASH_DIR = pc.TRASH_DIR
DUP_THRESHOLD = pc.DUP_THRESHOLD

# ═══════════════════════════════════════════════════════════════
#  THEME
# ═══════════════════════════════════════════════════════════════
C_BG = "#0B0B14"
C_BG2 = "#14141F"
C_CARD = "#1A1A2E"
C_CARD_HOV = "#22223A"
C_ACCENT = "#7C5CFF"
C_ACCENT_L = "#9D7FFF"
C_ACCENT_D = "#5A3FD6"
C_TEXT = "#E8E8F0"
C_MUTED = "#8A8AA0"
C_DANGER = "#FF4D6D"
C_DANGER_D = "#C73650"
C_SUCCESS = "#4ADE80"
C_WARNING = "#FBBF24"
C_BORDER = "#2A2A40"

# ═══════════════════════════════════════════════════════════════
#  LOGGING
# ═══════════════════════════════════════════════════════════════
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
#  GLOBAL STYLESHEET
# ═══════════════════════════════════════════════════════════════
STYLE = f"""
* {{
    font-family: 'Segoe UI', 'SF Pro Display', 'Helvetica Neue', Arial;
}}
QMainWindow, QWidget {{
    background-color: {C_BG};
    color: {C_TEXT};
}}
QLabel {{ background: transparent; }}

QPushButton {{
    background-color: {C_CARD};
    color: {C_TEXT};
    border: 1px solid {C_BORDER};
    border-radius: 10px;
    padding: 10px 20px;
    font-size: 14px;
    font-weight: 500;
}}
QPushButton:hover {{
    background-color: {C_CARD_HOV};
    border-color: {C_ACCENT};
}}
QPushButton:pressed {{
    background-color: {C_ACCENT_D};
}}
QPushButton:focus {{
    border: 2px solid {C_ACCENT_L};
}}
QPushButton#primary {{
    background-color: {C_ACCENT};
    color: #FFFFFF;
    border: none;
    font-weight: 600;
}}
QPushButton#primary:hover  {{ background-color: {C_ACCENT_L}; }}
QPushButton#primary:pressed {{ background-color: {C_ACCENT_D}; }}

QPushButton#danger {{
    background-color: {C_DANGER};
    color: #FFFFFF;
    border: none;
    font-weight: 600;
}}
QPushButton#danger:hover  {{ background-color: {C_DANGER_D}; }}

QPushButton#ghost {{
    background-color: transparent;
    border: 1px solid {C_BORDER};
}}
QPushButton#ghost:hover {{
    background-color: {C_CARD};
    border-color: {C_ACCENT};
}}

QProgressBar {{
    background-color: {C_CARD};
    border: none;
    border-radius: 4px;
    max-height: 8px;
}}
QProgressBar::chunk {{
    background-color: {C_ACCENT};
    border-radius: 4px;
}}

QTableWidget {{
    background-color: {C_CARD};
    color: {C_TEXT};
    gridline-color: {C_BORDER};
    border: 1px solid {C_BORDER};
    border-radius: 8px;
}}
QHeaderView::section {{
    background-color: {C_BG2};
    color: {C_MUTED};
    border: none;
    padding: 6px;
}}
QSpinBox {{
    background-color: {C_CARD};
    color: {C_TEXT};
    border: 1px solid {C_BORDER};
    border-radius: 6px;
    padding: 4px 8px;
}}
"""


# ═══════════════════════════════════════════════════════════════
#  IMAGE LOADING (QImageReader + Pillow fallback)
# ═══════════════════════════════════════════════════════════════
_SWAP_AXES = {
    QImageIOHandler.Transformation.TransformationRotate90,
    QImageIOHandler.Transformation.TransformationRotate270,
    QImageIOHandler.Transformation.TransformationFlipAndRotate90,
    QImageIOHandler.Transformation.TransformationMirrorAndRotate90,
}


def _pil_to_pixmap(im: Image.Image, box_w: int, box_h: int):
    try:
        im = ImageOps.exif_transpose(im)
        im.thumbnail((box_w, box_h), Image.Resampling.LANCZOS)
        has_alpha = im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info
        im = im.convert("RGBA" if has_alpha else "RGB")
        w, h = im.size
        raw = im.tobytes("raw", "RGBA" if has_alpha else "RGB")
        fmt = (
            QImage.Format.Format_RGBA8888
            if has_alpha
            else QImage.Format.Format_RGB888
        )
        bpl = w * (4 if has_alpha else 3)
        q = QImage(raw, w, h, bpl, fmt).copy()
        if q.isNull():
            return None, None, "decode failed"
        return QPixmap.fromImage(q), (w, h), ""
    except Exception as exc:  # pragma: no cover - corrupt files
        return None, None, str(exc)


def load_pixmap_sync(path, box_w: int, box_h: int):
    """Load a scaled, EXIF-oriented pixmap. Returns (pixmap, dims, error)."""
    path = Path(path)
    if not path.exists():
        return None, None, "File not found"
    box_w = max(1, int(box_w))
    box_h = max(1, int(box_h))
    ext = path.suffix.lower()
    if ext in (".heic", ".heif"):
        if not pc.HEIC_SUPPORTED:
            return None, None, "HEIC unsupported (pillow-heif missing)"
        try:
            with Image.open(path) as im:
                return _pil_to_pixmap(im, box_w, box_h)
        except Exception as exc:
            return None, None, str(exc)
    if ext in (".png", ".webp"):
        try:
            with Image.open(path) as im:
                orient = im.getexif().get(274, 1)
                if orient not in (None, 1):
                    return _pil_to_pixmap(im, box_w, box_h)
        except Exception:
            pass
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    if not reader.canRead():
        return None, None, reader.errorString() or "Unsupported image format"
    w, h = reader.size().width(), reader.size().height()
    if w > 0 and h > 0:
        swap = reader.transformation() in _SWAP_AXES
        bw, bh = (box_h, box_w) if swap else (box_w, box_h)
        scale = min(bw / w, bh / h)
        if scale < 1.0:
            reader.setScaledSize(
                QSize(max(1, round(w * scale)), max(1, round(h * scale)))
            )
    img = reader.read()
    if img.isNull():
        return None, None, reader.errorString() or "Failed to load"
    return QPixmap.fromImage(img), (img.width(), img.height()), ""


class ImageLoader(QThread):
    """Background image loader with a small LRU cache and generation tokens."""

    loaded = pyqtSignal(int, str, object, object, str)

    def __init__(self, max_cache: int = 8):
        super().__init__()
        self._queue: queue.Queue = queue.Queue()
        self._cache: OrderedDict = OrderedDict()
        self._max_cache = max_cache
        self._stop = False

    def request(self, path, box_w: int, box_h: int, generation: int) -> None:
        self._queue.put((str(path), int(box_w), int(box_h), int(generation)))

    def stop(self) -> None:
        self._stop = True
        self._queue.put(None)

    def run(self) -> None:  # pragma: no cover - exercised via UI smoke tests
        while not self._stop:
            item = self._queue.get()
            if item is None:
                break
            path, bw, bh, gen = item
            if self._stop:
                break
            try:
                mtime = os.stat(path).st_mtime_ns
            except OSError:
                mtime = 0
            key = (path, mtime, bw, bh)
            cached = self._cache.get(key)
            if cached is not None:
                self._cache.move_to_end(key)
                pm, dims, err = cached
                self.loaded.emit(gen, path, pm, dims, err)
                continue
            pm, dims, err = load_pixmap_sync(path, bw, bh)
            if pm is not None:
                self._cache[key] = (pm, dims, err)
                if len(self._cache) > self._max_cache:
                    self._cache.popitem(last=False)
            self.loaded.emit(gen, path, pm, dims, err)


# ═══════════════════════════════════════════════════════════════
#  WORKER THREADS
# ═══════════════════════════════════════════════════════════════
class DupWorker(QThread):
    """Detect duplicate / similar photos via perceptual hashing."""

    progress = pyqtSignal(int, int)
    done = pyqtSignal(list, int, int)  # groups, errors, total photos
    error = pyqtSignal(str)

    def __init__(self, folder, threshold: int = DUP_THRESHOLD):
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
            except Exception as exc:  # cache is optional
                log.warning("Hash cache unavailable: %s", exc)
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
                for group in groups_idx
                if len(group) > 1
            ]
            self.done.emit(groups, errors, total)
        except Exception as exc:
            log.exception("Duplicate analysis failed")
            self.error.emit(str(exc))
        finally:
            if cache is not None:
                cache.close()


class NormWorker(QThread):
    """Plan or apply the flatten/rename normalisation."""

    progress = pyqtSignal(int, int)
    planned = pyqtSignal(object)
    done = pyqtSignal(int, int)  # moved, errors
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
#  CUSTOM WIDGETS
# ═══════════════════════════════════════════════════════════════
class ModeButton(QPushButton):
    """Sidebar mode-selection button with icon, title and subtitle."""

    def __init__(self, icon: str, title: str, subtitle: str):
        super().__init__()
        self.setFixedHeight(72)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._active = False

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(14)

        self.ic = QLabel(icon)
        self.ic.setFixedSize(44, 44)
        self.ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.ic)

        tw = QWidget()
        tl = QVBoxLayout(tw)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(2)
        self.t1 = QLabel(title)
        self.t1.setStyleSheet("font-size: 15px; font-weight: 700;")
        self.t2 = QLabel(subtitle)
        self.t2.setStyleSheet("font-size: 12px;")
        tl.addWidget(self.t1)
        tl.addWidget(self.t2)
        lay.addWidget(tw)
        lay.addStretch()

        self._refresh_style()

    def set_active(self, active: bool):
        self._active = active
        self._refresh_style()

    def _refresh_style(self):
        if self._active:
            self.setStyleSheet(
                f"QPushButton {{ background-color: {C_ACCENT};"
                f"  border: none; border-radius: 12px; }}"
            )
            self.ic.setStyleSheet(
                "background: rgba(255,255,255,0.2);"
                "border-radius: 10px; font-size: 22px;"
            )
            self.t1.setStyleSheet(
                "font-size: 15px; font-weight: 700; color: #FFFFFF;"
            )
            self.t2.setStyleSheet(
                "font-size: 12px; color: rgba(255,255,255,0.85);"
            )
        else:
            self.setStyleSheet(
                f"QPushButton {{ background-color: {C_CARD};"
                f"  border: 1px solid {C_BORDER}; border-radius: 12px; }}"
                f"QPushButton:hover {{ background-color: {C_CARD_HOV};"
                f"  border-color: {C_ACCENT}; }}"
            )
            self.ic.setStyleSheet(
                f"background-color: {C_ACCENT_D};"
                f"border-radius: 10px; font-size: 22px;"
            )
            self.t1.setStyleSheet(
                f"font-size: 15px; font-weight: 700; color: {C_TEXT};"
            )
            self.t2.setStyleSheet(
                f"font-size: 12px; color: {C_MUTED};"
            )


class ImageCard(QFrame):
    """A framed card that displays a single image with metadata."""

    def __init__(self, title: str = ""):
        super().__init__()
        self.setStyleSheet(
            f"QFrame {{ background-color: {C_CARD};"
            f"  border-radius: 16px; border: 1px solid {C_BORDER}; }}"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        self.lbl = QLabel(title)
        self.lbl.setStyleSheet(
            f"font-size: 14px; font-weight: 700; color: {C_ACCENT_L};"
        )
        lay.addWidget(self.lbl)

        self.img = QLabel()
        self.img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.img.setMinimumSize(300, 300)
        self.img.setStyleSheet(
            f"background-color: {C_BG}; border-radius: 12px;"
        )
        lay.addWidget(self.img, 1)

        self.info = QLabel("")
        self.info.setStyleSheet(f"font-size: 12px; color: {C_MUTED};")
        self.info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.info.setWordWrap(True)
        lay.addWidget(self.info)

        shadow = QGraphicsDropShadowEffect()
        shadow.setBlurRadius(25)
        shadow.setColor(QColor(0, 0, 0, 80))
        shadow.setOffset(0, 3)
        self.setGraphicsEffect(shadow)

    def show_loading(self, path: Path) -> None:
        self.img.setPixmap(QPixmap())
        self.img.setText("Loading…")
        self.info.setText(path.name)

    def set_result(self, pm, dims, err: str, path: Path) -> None:
        if pm is None:
            self.img.setPixmap(QPixmap())
            self.img.setText("Failed to load")
            self.info.setText(f"{path.name}  |  {err}" if err else path.name)
            return
        self.img.setText("")
        self.img.setPixmap(pm)
        w, h = dims or (0, 0)
        try:
            mb = path.stat().st_size / (1024 * 1024)
        except OSError:
            mb = 0.0
        self.info.setText(f"{w}\u00d7{h}  |  {mb:.1f} MB  |  {path.name}")

    def clear(self):
        self.img.clear()
        self.img.setText("")
        self.info.setText("")


# ═══════════════════════════════════════════════════════════════
#  PAGES
# ═══════════════════════════════════════════════════════════════
class WelcomePage(QWidget):
    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setSpacing(24)

        ic = QLabel("\U0001F5C2\uFE0F")
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ic.setStyleSheet("font-size: 72px;")
        lay.addWidget(ic)

        t = QLabel("photo_sort")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t.setStyleSheet(
            f"font-size: 36px; font-weight: 800; color: {C_ACCENT_L};"
        )
        lay.addWidget(t)

        s = QLabel("Select a folder and choose a mode to begin")
        s.setAlignment(Qt.AlignmentFlag.AlignCenter)
        s.setStyleSheet(f"font-size: 16px; color: {C_MUTED};")
        lay.addWidget(s)


class NormPreviewDialog(QDialog):
    """Mandatory dry-run preview of the normalisation plan."""

    def __init__(self, plan, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Normalisation preview")
        self.resize(900, 600)
        lay = QVBoxLayout(self)
        changes = [e for e in plan if not e.already_named]
        skipped = len(plan) - len(changes)
        lay.addWidget(
            QLabel(
                f"{len(changes)} file(s) will be moved/renamed; "
                f"{skipped} already normalised."
            )
        )
        table = QTableWidget(len(changes), 2)
        table.setHorizontalHeaderLabels(["Current path", "New path"])
        table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for row, entry in enumerate(changes):
            table.setItem(row, 0, QTableWidgetItem(str(entry.src)))
            table.setItem(row, 1, QTableWidgetItem(str(entry.dest)))
        lay.addWidget(table, 1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setText("Apply")
        ok.setEnabled(bool(changes))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)


class DupPage(QWidget):
    """Duplicate Deleter — group view with keep/delete actions."""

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
        self.mw.loader.loaded.connect(self._on_loaded)

    # ── UI ────────────────────────────────────────────────────
    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 24, 32, 24)
        lay.setSpacing(16)

        h = QHBoxLayout()
        hv = QVBoxLayout()
        hv.setSpacing(4)
        title = QLabel("Duplicate Deleter")
        title.setStyleSheet("font-size: 26px; font-weight: 800;")
        hv.addWidget(title)
        self.sub = QLabel("Select this mode to start analysis")
        self.sub.setStyleSheet(f"color: {C_MUTED}; font-size: 14px;")
        hv.addWidget(self.sub)
        h.addLayout(hv)
        h.addStretch()

        th_lbl = QLabel("Threshold")
        th_lbl.setStyleSheet(f"color: {C_MUTED}; font-size: 12px;")
        h.addWidget(th_lbl)
        self.thresh = QSpinBox()
        self.thresh.setRange(0, pc.MAX_THRESHOLD)
        self.thresh.setValue(
            int(QSettings("photo_sort", "photo_sort").value(
                "duplicates/threshold", DUP_THRESHOLD
            ))
        )
        self.thresh.setToolTip("pHash Hamming-distance threshold (0–10)")
        self.thresh.valueChanged.connect(
            lambda v: QSettings("photo_sort", "photo_sort").setValue(
                "duplicates/threshold", int(v)
            )
        )
        h.addWidget(self.thresh)

        self.cnt = QLabel("")
        self.cnt.setStyleSheet(
            f"color: {C_MUTED}; font-size: 14px; font-weight: 600;"
        )
        h.addWidget(self.cnt)
        lay.addLayout(h)

        self.prog = QProgressBar()
        self.prog.setVisible(False)
        lay.addWidget(self.prog)

        self.cmp = QWidget()
        cl = QHBoxLayout(self.cmp)
        cl.setSpacing(16)
        self.left = ImageCard("\u2605 BEST")
        self.right = ImageCard("DUPLICATE")
        cl.addWidget(self.left, 1)
        cl.addWidget(self.right, 1)
        lay.addWidget(self.cmp, 1)

        bl = QHBoxLayout()
        bl.setSpacing(10)
        self.b_prev = QPushButton("\u2191 Previous")
        self.b_prev.setObjectName("ghost")
        self.b_kb = QPushButton("\u2713 Keep Best\n[K]")
        self.b_kb.setObjectName("primary")
        self.b_ka = QPushButton("Keep All\n[B]")
        self.b_dr = QPushButton("Delete This \U0001F5D1\n[\u2192]")
        self.b_dr.setObjectName("danger")
        self.b_dg = QPushButton("\U0001F5D1 Delete Group\n[D]")
        self.b_dg.setObjectName("danger")
        for b in (self.b_prev, self.b_kb, self.b_ka, self.b_dr, self.b_dg):
            b.setFixedHeight(52)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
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
        self.empty.setStyleSheet(f"font-size: 20px; color: {C_MUTED};")
        self.empty.setVisible(False)
        lay.addWidget(self.empty)

    def _shortcuts(self):
        QShortcut(QKeySequence(Qt.Key.Key_Up), self, activated=self.prev)
        QShortcut(QKeySequence(Qt.Key.Key_Left), self, activated=self.prev)
        QShortcut(QKeySequence(Qt.Key.Key_K), self, activated=self.keep_best)
        QShortcut(QKeySequence(Qt.Key.Key_B), self, activated=self.keep_all)
        QShortcut(QKeySequence(Qt.Key.Key_Right), self,
                  activated=self.delete_right)
        QShortcut(QKeySequence(Qt.Key.Key_D), self,
                  activated=self.delete_group)

    # ── logic ─────────────────────────────────────────────────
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
        self.sub.setText("Analyzing photos for duplicates...")

        self.w = DupWorker(folder, threshold=self.thresh.value())
        self.w.progress.connect(
            lambda c, t: self.prog.setValue(int(c / max(t, 1) * 100))
        )
        self.w.done.connect(self._done)
        self.w.error.connect(self._error)
        self.w.start()

    def _error(self, msg: str):
        self.prog.setVisible(False)
        self.sub.setText(f"Analysis failed: {msg}")
        self.empty.setText(f"Error: {msg}")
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
            self.empty.setText("No photos found.")
            self.empty.setVisible(True)
            self.sub.setText("No photos found in this folder.")
            return
        if not groups:
            self.cmp.setVisible(False)
            self.empty.setText("\u2713 No duplicates found!")
            self.empty.setVisible(True)
            suffix = f" ({errors} unreadable)" if errors else ""
            self.sub.setText(f"No duplicate photos detected{suffix}.")
            return
        self.cmp.setVisible(True)
        self.empty.setVisible(False)
        suffix = f" ({errors} unreadable)" if errors else ""
        self.sub.setText(f"Found {len(groups)} duplicate group(s){suffix}")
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
            self.cnt.setText(
                f"Group {self.gidx + 1}/{len(self.groups)} — "
                f"{self.midx + 1}/{len(others)}"
            )
            self._request_images(guardian, others[self.midx])
            return
        self.cmp.setVisible(False)
        self.empty.setText("\u2713 All duplicates reviewed!")
        self.empty.setVisible(True)
        self.cnt.setText("")
        self.sub.setText("All groups processed.")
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
        trash = pc.ensure_trash(self.mw.current_folder)
        for p in paths:
            try:
                pc.move_to_trash(p, trash)
            except OSError as exc:
                log.error("Trash failed %s: %s", p, exc)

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
            self.groups[self.gidx] = [
                p for p in self.groups[self.gidx] if p != right
            ]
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

    def reset(self):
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
        self.sub.setText("Select this mode to start analysis")
        self.left.clear()
        self.right.clear()


class NormPage(QWidget):
    """Name Normaliser — preview, apply, manifest and undo."""

    def __init__(self, mw: "MainWindow"):
        super().__init__()
        self.mw = mw
        self.w: NormWorker | None = None
        self.undo_w: UndoWorker | None = None
        self.plan = None
        self._build()

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 24, 32, 24)
        lay.setSpacing(20)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        t = QLabel("Name Normaliser")
        t.setStyleSheet("font-size: 28px; font-weight: 800;")
        lay.addWidget(t)

        desc = QLabel(
            "This will:\n"
            "  \u2022  Flatten all photos to the root folder level\n"
            "  \u2022  Read EXIF metadata to find the oldest date\n"
            "  \u2022  Rename every photo to  YYYY_MM_DD_ID\n"
            "  \u2022  Show a preview before applying; an undo manifest is written"
        )
        desc.setStyleSheet(f"font-size: 15px; color: {C_MUTED};")
        lay.addWidget(desc)

        row = QHBoxLayout()
        row.setSpacing(12)
        self.btn = QPushButton("Preview & Normalise")
        self.btn.setObjectName("primary")
        self.btn.setFixedSize(260, 52)
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn.clicked.connect(self.start)
        row.addWidget(self.btn)

        self.undo_btn = QPushButton("Undo Last")
        self.undo_btn.setObjectName("ghost")
        self.undo_btn.setFixedSize(160, 52)
        self.undo_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.undo_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.undo_btn.clicked.connect(self.undo)
        row.addWidget(self.undo_btn)
        row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addLayout(row)

        self.prog = QProgressBar()
        self.prog.setVisible(False)
        self.prog.setFixedWidth(400)
        lay.addWidget(self.prog, alignment=Qt.AlignmentFlag.AlignCenter)

        self.st = QLabel("")
        self.st.setStyleSheet(f"color: {C_MUTED}; font-size: 14px;")
        self.st.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.st)

        self.res = QLabel("")
        self.res.setStyleSheet(
            f"color: {C_SUCCESS}; font-size: 16px; font-weight: 600;"
        )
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
        self.st.setText("Reading metadata...")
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
            self.res.setText("No photos found.")
            self.res.setStyleSheet(
                f"color: {C_WARNING}; font-size: 16px; font-weight: 600;"
            )
            self.btn.setVisible(True)
            self.undo_btn.setEnabled(True)
            return
        if all(entry.already_named for entry in plan):
            self.res.setText("Nothing to change — everything is already normalised.")
            self.res.setStyleSheet(
                f"color: {C_WARNING}; font-size: 16px; font-weight: 600;"
            )
            self.btn.setVisible(True)
            self.undo_btn.setEnabled(True)
            return
        dialog = NormPreviewDialog(plan, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            self.st.setText("Cancelled.")
            self.btn.setVisible(True)
            self.undo_btn.setEnabled(True)
            return
        self.plan = plan
        self.btn.setVisible(False)
        self.prog.setVisible(True)
        self.prog.setValue(0)
        self.st.setText("Applying...")
        old = self.w
        if old is not None and old.isRunning():
            old.wait()
        self.w = NormWorker(self.mw.current_folder, plan=plan)
        self.w.progress.connect(self._prog)
        self.w.done.connect(self._done)
        self.w.error.connect(self._error)
        self.w.start()

    def _done(self, moved: int, errors: int):
        self.prog.setVisible(False)
        self.st.setText("")
        self.btn.setVisible(True)
        self.btn.setText("Preview & Normalise")
        self.undo_btn.setEnabled(True)
        if errors:
            self.res.setText(
                f"Normalised {moved} photo(s), {errors} failed."
            )
            self.res.setStyleSheet(
                f"color: {C_WARNING}; font-size: 16px; font-weight: 600;"
            )
        elif moved == 0:
            self.res.setText("Nothing to change.")
            self.res.setStyleSheet(
                f"color: {C_WARNING}; font-size: 16px; font-weight: 600;"
            )
        else:
            self.res.setText(
                f"\u2713 Successfully normalised {moved} photos!"
            )
            self.res.setStyleSheet(
                f"color: {C_SUCCESS}; font-size: 16px; font-weight: 600;"
            )

    def _error(self, msg: str):
        self.prog.setVisible(False)
        self.st.setText("")
        self.btn.setVisible(True)
        self.undo_btn.setEnabled(True)
        self.res.setText(f"Error: {msg}")
        self.res.setStyleSheet(
            f"color: {C_DANGER}; font-size: 16px; font-weight: 600;"
        )

    def undo(self):
        folder = self.mw.current_folder
        if not folder or self.is_busy():
            return
        self.undo_btn.setEnabled(False)
        self.st.setText("Undoing last normalisation...")
        self.undo_w = UndoWorker(folder)
        self.undo_w.done.connect(self._undo_done)
        self.undo_w.error.connect(self._error)
        self.undo_w.start()

    def _undo_done(self, done: int, errors: int):
        self.undo_btn.setEnabled(True)
        self.st.setText("")
        if errors:
            self.res.setText(f"Restored {done} file(s), {errors} failed.")
            self.res.setStyleSheet(
                f"color: {C_WARNING}; font-size: 16px; font-weight: 600;"
            )
        else:
            self.res.setText(f"\u2713 Restored {done} file(s).")
            self.res.setStyleSheet(
                f"color: {C_SUCCESS}; font-size: 16px; font-weight: 600;"
            )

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
        self.btn.setText("Preview & Normalise")
        self.undo_btn.setEnabled(True)


class RankPage(QWidget):
    """Photo Ranker — rate photos 1-5 ($), 0 clears, arrows navigate."""

    def __init__(self, mw: "MainWindow"):
        super().__init__()
        self.mw = mw
        self.photos: list[Path] = []
        self.idx = 0
        self._gen = 0
        self._current: Path | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._reload_current)
        self._build()
        self._shortcuts()
        self.mw.loader.loaded.connect(self._on_loaded)

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 24, 32, 24)
        lay.setSpacing(16)

        h = QHBoxLayout()
        hv = QVBoxLayout()
        hv.setSpacing(4)
        title = QLabel("Photo Ranker")
        title.setStyleSheet("font-size: 26px; font-weight: 800;")
        hv.addWidget(title)
        self.sub = QLabel(
            "Press  1-5  to rate   |   0 clear   |   \u2190 previous   |   \u2192 skip"
        )
        self.sub.setStyleSheet(f"color: {C_MUTED}; font-size: 14px;")
        hv.addWidget(self.sub)
        h.addLayout(hv)
        h.addStretch()

        self.cnt = QLabel("")
        self.cnt.setStyleSheet(
            f"color: {C_MUTED}; font-size: 14px; font-weight: 600;"
        )
        h.addWidget(self.cnt)

        self.cur_rating = QLabel("")
        self.cur_rating.setStyleSheet(
            f"color: {C_WARNING}; font-size: 16px; font-weight: 700;"
        )
        h.addWidget(self.cur_rating)
        lay.addLayout(h)

        self.img = QLabel()
        self.img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.img.setStyleSheet(
            f"background-color: {C_CARD}; border-radius: 16px;"
            f"  border: 1px solid {C_BORDER};"
        )
        lay.addWidget(self.img, 1)

        self.info = QLabel("")
        self.info.setStyleSheet(f"color: {C_MUTED}; font-size: 13px;")
        self.info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.info)

        rl = QHBoxLayout()
        rl.setSpacing(10)
        self.rbtns: list[QPushButton] = []
        for i in range(1, 6):
            b = QPushButton(f"{'$' * i}\n[{i}]")
            b.setFixedHeight(56)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            b.clicked.connect(lambda _, r=i: self.rate(r))
            rl.addWidget(b)
            self.rbtns.append(b)
        lay.addLayout(rl)

        nl = QHBoxLayout()
        nl.setSpacing(10)
        self.bprev = QPushButton("\u2190 Previous")
        self.bprev.setObjectName("ghost")
        self.bprev.setFixedHeight(44)
        self.bprev.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bprev.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.bprev.clicked.connect(self.prev)

        self.bskip = QPushButton("Skip \u2192")
        self.bskip.setObjectName("ghost")
        self.bskip.setFixedHeight(44)
        self.bskip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bskip.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.bskip.clicked.connect(self.next)

        nl.addWidget(self.bprev)
        nl.addStretch()
        nl.addWidget(self.bskip)
        lay.addLayout(nl)

        self.empty = QLabel("")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setStyleSheet(f"font-size: 20px; color: {C_MUTED};")
        self.empty.setVisible(False)
        lay.addWidget(self.empty)

    def _shortcuts(self):
        for i in range(1, 6):
            QShortcut(QKeySequence(str(i)), self,
                      activated=lambda r=i: self.rate(r))
        QShortcut(QKeySequence("0"), self, activated=lambda: self.rate(0))
        QShortcut(QKeySequence(Qt.Key.Key_Left), self, activated=self.prev)
        QShortcut(QKeySequence(Qt.Key.Key_Right), self, activated=self.next)

    def start(self):
        folder = self.mw.current_folder
        if not folder:
            return
        self.photos = pc.find_photos(folder)
        self.idx = 0
        self._current = None
        self._gen += 1
        if not self.photos:
            self.img.setVisible(False)
            self.empty.setText("No photos found.")
            self.empty.setVisible(True)
            self.cnt.setText("")
            self.cur_rating.setText("")
            self.info.setText("")
            return
        self.img.setVisible(True)
        self.empty.setVisible(False)
        self._show()

    def _show(self):
        while self.idx < len(self.photos) and not self.photos[self.idx].exists():
            self.idx += 1

        if self.idx >= len(self.photos) or self.idx < 0:
            self.img.setVisible(False)
            self.empty.setText("\u2713 All photos rated!")
            self.empty.setVisible(True)
            self.cnt.setText("")
            self.cur_rating.setText("")
            self.info.setText("")
            self._current = None
            self._gen += 1
            return

        self.img.setVisible(True)
        self.empty.setVisible(False)
        p = self.photos[self.idx]
        self._current = p
        self._gen += 1
        gen = self._gen
        self.img.setPixmap(QPixmap())
        self.img.setText("Loading…")
        self.info.setText(p.name)
        self.cnt.setText(f"{self.idx + 1} / {len(self.photos)}")
        rating = pc.get_rating(p)
        self.cur_rating.setText(
            f"Current: {'$' * rating}" if rating else "Not rated"
        )
        size = self.img.size()
        self.mw.loader.request(
            p, max(1, size.width()), max(1, size.height()), gen
        )

    def _on_loaded(self, gen: int, path: str, pm, dims, err: str):
        if gen != self._gen or self._current is None:
            return
        if path != str(self._current):
            return
        if pm is None:
            self.img.setPixmap(QPixmap())
            self.img.setText("Failed to load")
            self.info.setText(f"{self._current.name}  |  {err}")
            return
        self.img.setText("")
        self.img.setPixmap(pm)
        w, h = dims or (0, 0)
        self.info.setText(f"{self._current.name}  |  {w}\u00d7{h}")

    def _reload_current(self):
        if self._current is not None and self.img.isVisible():
            self._show()

    def rate(self, n: int):
        if self.idx >= len(self.photos):
            return
        p = self.photos[self.idx]
        if not p.exists():
            self.next()
            return
        new = pc.rate_photo(p, n)
        self.photos[self.idx] = new
        self.next()

    def next(self):
        if self.idx < len(self.photos):
            self.idx += 1
            self._show()

    def prev(self):
        if self.idx > 0:
            self.idx -= 1
            self._show()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._current is not None:
            self._timer.start(150)

    def reset(self):
        self.photos = []
        self.idx = 0
        self._current = None
        self._gen += 1
        self.img.clear()
        self.img.setVisible(False)
        self.empty.setVisible(False)
        self.info.setText("")
        self.cnt.setText("")
        self.cur_rating.setText("")


# ═══════════════════════════════════════════════════════════════
#  MAIN WINDOW
# ═══════════════════════════════════════════════════════════════
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("photo_sort")
        self.setMinimumSize(1100, 750)
        self.resize(1400, 900)
        self.setAcceptDrops(True)
        self.settings = QSettings("photo_sort", "photo_sort")
        self.current_folder: str | None = None
        self.loader = ImageLoader()
        self.loader.start()
        self._build()
        self._shortcuts()
        last = self.settings.value("last_folder", "")
        if last and Path(str(last)).is_dir():
            self._set_folder(str(last))

    def _build(self):
        central = QWidget()
        self.setCentralWidget(central)
        ml = QHBoxLayout(central)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(0)

        # ── Sidebar ──────────────────────────────────────────
        sb = QFrame()
        sb.setFixedWidth(270)
        sb.setStyleSheet(
            f"QFrame {{"
            f"  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,"
            f"    stop:0 {C_BG2}, stop:1 {C_BG});"
            f"  border-right: 1px solid {C_BORDER};"
            f"}}"
        )
        sl = QVBoxLayout(sb)
        sl.setContentsMargins(18, 24, 18, 18)
        sl.setSpacing(14)

        ll = QHBoxLayout()
        li = QLabel("\U0001F5C2\uFE0F")
        li.setStyleSheet("font-size: 26px;")
        ll.addWidget(li)
        lt = QLabel("photo_sort")
        lt.setStyleSheet("font-size: 19px; font-weight: 800;")
        ll.addWidget(lt)
        ll.addStretch()
        sl.addLayout(ll)
        sl.addSpacing(8)

        fl = QLabel("FOLDER")
        fl.setStyleSheet(
            f"font-size: 10px; font-weight: 700; color: {C_MUTED};"
            f"  letter-spacing: 2px;"
        )
        sl.addWidget(fl)

        self.folder_lbl = QLabel("No folder selected")
        self.folder_lbl.setWordWrap(True)
        self.folder_lbl.setStyleSheet(
            f"background-color: {C_CARD}; border-radius: 8px;"
            f"  padding: 10px; font-size: 12px; color: {C_MUTED};"
        )
        sl.addWidget(self.folder_lbl)

        self.folder_btn = QPushButton("\U0001F4C2  Select Folder")
        self.folder_btn.setObjectName("primary")
        self.folder_btn.setFixedHeight(40)
        self.folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.folder_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.folder_btn.setToolTip("Select a folder (Ctrl+O)")
        self.folder_btn.clicked.connect(self._select_folder)
        sl.addWidget(self.folder_btn)

        sl.addSpacing(12)

        mlbl = QLabel("MODES")
        mlbl.setStyleSheet(
            f"font-size: 10px; font-weight: 700; color: {C_MUTED};"
            f"  letter-spacing: 2px;"
        )
        sl.addWidget(mlbl)

        self.modes: list[ModeButton] = []
        for icon, title, sub, idx in [
            ("\U0001F50D", "Duplicate Deleter", "Find & remove dupes", 1),
            ("\U0001F4DD", "Name Normaliser", "Standardize names", 2),
            ("\u2B50", "Photo Ranker", "Rate your photos", 3),
        ]:
            mb = ModeButton(icon, title, sub)
            mb.clicked.connect(lambda _, i=idx: self._switch(i))
            sl.addWidget(mb)
            self.modes.append(mb)

        sl.addStretch()

        ft = QLabel("photo_sort v1.0")
        ft.setStyleSheet(f"font-size: 11px; color: {C_MUTED};")
        ft.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sl.addWidget(ft)

        ml.addWidget(sb)

        # ── Content stack ────────────────────────────────────
        self.stack = QStackedWidget()
        self.welcome = WelcomePage()
        self.dup = DupPage(self)
        self.norm = NormPage(self)
        self.rank = RankPage(self)
        self.stack.addWidget(self.welcome)   # 0
        self.stack.addWidget(self.dup)       # 1
        self.stack.addWidget(self.norm)      # 2
        self.stack.addWidget(self.rank)      # 3
        ml.addWidget(self.stack, 1)

    def _shortcuts(self):
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self._select_folder)
        QShortcut(QKeySequence("Ctrl+1"), self, activated=lambda: self._switch(1))
        QShortcut(QKeySequence("Ctrl+2"), self, activated=lambda: self._switch(2))
        QShortcut(QKeySequence("Ctrl+3"), self, activated=lambda: self._switch(3))

    # ── actions ───────────────────────────────────────────────
    def _is_busy(self) -> bool:
        return self.dup.is_busy() or self.norm.is_busy()

    def _select_folder(self):
        if self._is_busy():
            QMessageBox.warning(
                self, "Busy", "A processing task is running. Please wait."
            )
            return
        d = QFileDialog.getExistingDirectory(self, "Select Photo Folder")
        if d:
            self._set_folder(d)

    def _set_folder(self, d: str):
        self.current_folder = d
        self.folder_lbl.setText(d)
        self.folder_lbl.setStyleSheet(
            f"background-color: {C_CARD}; border-radius: 8px;"
            f"  padding: 10px; font-size: 12px; color: {C_TEXT};"
            f"  border: 1px solid {C_ACCENT};"
        )
        self.settings.setValue("last_folder", d)
        self.dup.reset()
        self.norm.reset()
        self.rank.reset()
        idx = self.stack.currentIndex()
        if idx == 1:
            self.dup.start()
        elif idx == 3:
            self.rank.start()

    def _switch(self, idx: int):
        if not self.current_folder:
            QMessageBox.warning(
                self, "No Folder", "Please select a folder first."
            )
            return
        if self._is_busy():
            QMessageBox.warning(
                self, "Busy", "A processing task is running. Please wait."
            )
            return
        for i, b in enumerate(self.modes):
            b.set_active(i == idx - 1)
        self.stack.setCurrentIndex(idx)
        if idx == 1:
            self.dup.start()
        elif idx == 3:
            self.rank.start()

    # ── drag & drop ───────────────────────────────────────────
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
                        QMessageBox.warning(
                            self, "Busy",
                            "A processing task is running. Please wait.",
                        )
                    else:
                        self._set_folder(str(path))
                    break
        event.acceptProposedAction()

    def closeEvent(self, event):
        for worker in (self.dup.w, self.norm.w, self.norm.undo_w):
            if worker is not None and worker.isRunning():
                worker.requestInterruption()
                worker.wait()
        self.loader.stop()
        self.loader.wait()
        super().closeEvent(event)


# ═══════════════════════════════════════════════════════════════
#  ENTRY POINT
# ═══════════════════════════════════════════════════════════════
def main():
    setup_logging()
    app = QApplication(sys.argv)
    app.setOrganizationName("photo_sort")
    app.setApplicationName("photo_sort")
    app.setStyleSheet(STYLE)
    app.setFont(QFont("Segoe UI", 10))
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
