#!/usr/bin/env python3
"""
photo_sort — A modern photo sorting application.

Modes:
  1. Duplicate Deleter — Find and remove duplicate/similar photos
  2. Name Normaliser   — Flatten & rename photos to YYYY_MM_DD_ID
  3. Photo Ranker      — Rate photos 1-5 ($) with keyboard shortcuts
"""

import sys
import os
import shutil
import re
from pathlib import Path
from datetime import datetime

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QFileDialog, QStackedWidget,
    QFrame, QGraphicsDropShadowEffect, QProgressBar, QMessageBox,
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QPixmap, QFont, QKeySequence, QShortcut, QColor
from PIL import Image, ExifTags
import imagehash

# Optional HEIC / HEIF support ────────────────────────────────
try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
    _HEIC = True
except ImportError:
    _HEIC = False

# ═══════════════════════════════════════════════════════════════
#  CONFIGURATION
# ═══════════════════════════════════════════════════════════════
SUPPORTED_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tiff", ".webp"}
if _HEIC:
    SUPPORTED_EXT |= {".heic", ".heif"}

TRASH_DIR = "_photo_sort_trash"
DUP_THRESHOLD = 5          # pHash hamming-distance threshold

# ═══════════════════════════════════════════════════════════════
#  THEME
# ═══════════════════════════════════════════════════════════════
C_BG       = "#0B0B14"
C_BG2      = "#14141F"
C_CARD     = "#1A1A2E"
C_CARD_HOV = "#22223A"
C_ACCENT   = "#7C5CFF"
C_ACCENT_L = "#9D7FFF"
C_ACCENT_D = "#5A3FD6"
C_TEXT     = "#E8E8F0"
C_MUTED    = "#8A8AA0"
C_DANGER   = "#FF4D6D"
C_DANGER_D = "#C73650"
C_SUCCESS  = "#4ADE80"
C_WARNING  = "#FBBF24"
C_BORDER   = "#2A2A40"

# ═══════════════════════════════════════════════════════════════
#  UTILITY FUNCTIONS
# ═══════════════════════════════════════════════════════════════
def get_photo_date(path: Path) -> datetime:
    """Return the oldest available date from EXIF or file timestamps."""
    dates: list[datetime] = []
    try:
        with Image.open(path) as img:
            exif = img._getexif()
            if exif:
                for tag_id, val in exif.items():
                    name = ExifTags.TAGS.get(tag_id, tag_id)
                    if name in ("DateTimeOriginal", "DateTimeDigitized", "DateTime"):
                        try:
                            dates.append(
                                datetime.strptime(str(val), "%Y:%m:%d %H:%M:%S")
                            )
                        except (ValueError, TypeError):
                            pass
    except Exception:
        pass
    st = path.stat()
    dates.append(datetime.fromtimestamp(st.st_mtime))
    dates.append(datetime.fromtimestamp(st.st_ctime))
    return min(dates) if dates else datetime.now()


def get_resolution(path: Path) -> tuple[int, int]:
    try:
        with Image.open(path) as img:
            return img.size
    except Exception:
        return (0, 0)


def find_photos(folder) -> list[Path]:
    """Recursively find all photos, skipping the trash folder."""
    folder = Path(folder)
    photos: list[Path] = []
    for root, _, files in os.walk(folder):
        if TRASH_DIR in Path(root).parts:
            continue
        for f in files:
            if Path(f).suffix.lower() in SUPPORTED_EXT:
                photos.append(Path(root) / f)
    return photos


def ensure_trash(folder) -> Path:
    trash = Path(folder) / TRASH_DIR
    trash.mkdir(exist_ok=True)
    return trash


def move_to_trash(filepath, trash_dir: Path):
    src = Path(filepath)
    if not src.exists():
        return
    dest = trash_dir / src.name
    n = 1
    while dest.exists():
        dest = trash_dir / f"{src.stem}_{n}{src.suffix}"
        n += 1
    shutil.move(str(src), str(dest))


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
"""


# ═══════════════════════════════════════════════════════════════
#  WORKER THREADS
# ═══════════════════════════════════════════════════════════════
class DupWorker(QThread):
    """Detect duplicate / similar photos via perceptual hashing."""
    progress = pyqtSignal(int, int)
    done = pyqtSignal(list)

    def __init__(self, folder):
        super().__init__()
        self.folder = folder

    def run(self):
        photos = find_photos(self.folder)
        total = len(photos)
        hashes: dict[Path, imagehash.ImageHash] = {}
        for i, p in enumerate(photos):
            self.progress.emit(i, total)
            try:
                with Image.open(p) as img:
                    hashes[p] = imagehash.phash(img)
            except Exception:
                continue

        paths = list(hashes)
        used: set[Path] = set()
        groups: list[list[Path]] = []
        for i, a in enumerate(paths):
            if a in used:
                continue
            grp = [a]
            for b in paths[i + 1:]:
                if b in used:
                    continue
                try:
                    if hashes[a] - hashes[b] <= DUP_THRESHOLD:
                        grp.append(b)
                        used.add(b)
                except Exception:
                    continue
            if len(grp) > 1:
                groups.append(grp)
                used.add(a)

        # Flatten groups into consecutive pairs
        pairs: list[tuple[Path, Path]] = []
        for grp in groups:
            base = grp[0]
            for other in grp[1:]:
                pairs.append((base, other))
        self.done.emit(pairs)


class NormWorker(QThread):
    """Flatten photos to root folder and rename to YYYY_MM_DD_ID."""
    progress = pyqtSignal(int, int, str)
    done = pyqtSignal(int)

    def __init__(self, folder):
        super().__init__()
        self.folder = Path(folder)

    def run(self):
        photos = find_photos(self.folder)
        total = len(photos)
        if not photos:
            self.done.emit(0)
            return

        dated: list[tuple[Path, datetime]] = []
        for i, p in enumerate(photos):
            self.progress.emit(i, total * 2, f"Reading metadata: {p.name}")
            dated.append((p, get_photo_date(p)))

        dated.sort(key=lambda x: x[1])

        used: set[str] = set()
        for i, (p, dt) in enumerate(dated, 1):
            self.progress.emit(total + i, total * 2, f"Renaming: {p.name}")
            ds = dt.strftime("%Y_%m_%d")
            n = 1
            while True:
                name = f"{ds}_{n}{p.suffix}"
                dest = self.folder / name
                if str(dest) not in used and not dest.exists():
                    break
                n += 1
            used.add(str(dest))
            try:
                if p.parent != self.folder:
                    shutil.move(str(p), str(dest))
                elif p != dest:
                    p.rename(dest)
            except Exception as e:
                print(f"Error renaming {p}: {e}")
        self.done.emit(total)


# ═══════════════════════════════════════════════════════════════
#  CUSTOM WIDGETS
# ═══════════════════════════════════════════════════════════════
class ModeButton(QPushButton):
    """Sidebar mode-selection button with icon, title and subtitle."""

    def __init__(self, icon: str, title: str, subtitle: str):
        super().__init__()
        self.setFixedHeight(72)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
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

    def set_image(self, path):
        pm = QPixmap(str(path))
        if pm.isNull():
            self.img.setText("Failed to load")
            self.info.setText("")
            return
        sz = self.img.size()
        if sz.width() > 0 and sz.height() > 0:
            pm = pm.scaled(
                sz,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        self.img.setPixmap(pm)
        w, h = get_resolution(path)
        mb = path.stat().st_size / (1024 * 1024)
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


class DupPage(QWidget):
    """Duplicate Deleter — compare pairs side-by-side and remove dupes."""

    def __init__(self, mw: "MainWindow"):
        super().__init__()
        self.mw = mw
        self.pairs: list[tuple[Path, Path]] = []
        self.idx = 0
        self.w: DupWorker | None = None
        self._build()
        self._shortcuts()

    # ── UI ────────────────────────────────────────────────────
    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 24, 32, 24)
        lay.setSpacing(16)

        # Header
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
        self.cnt = QLabel("")
        self.cnt.setStyleSheet(
            f"color: {C_MUTED}; font-size: 14px; font-weight: 600;"
        )
        h.addWidget(self.cnt)
        lay.addLayout(h)

        self.prog = QProgressBar()
        self.prog.setVisible(False)
        lay.addWidget(self.prog)

        # Comparison area
        self.cmp = QWidget()
        cl = QHBoxLayout(self.cmp)
        cl.setSpacing(16)
        self.left = ImageCard("\u25c0 LEFT")
        self.right = ImageCard("RIGHT \u25b6")
        cl.addWidget(self.left, 1)
        cl.addWidget(self.right, 1)
        lay.addWidget(self.cmp, 1)

        # Action buttons
        bl = QHBoxLayout()
        bl.setSpacing(10)

        self.b_dl = QPushButton("\U0001F5D1  Delete Left\n[\u2190]")
        self.b_dl.setObjectName("danger")
        self.b_kb = QPushButton("\u2713  Keep Both\n[B]")
        self.b_dr = QPushButton("Delete Right  \U0001F5D1\n[\u2192]")
        self.b_dr.setObjectName("danger")
        self.b_db = QPushButton("\U0001F5D1  Delete Both\n[D]")
        self.b_db.setObjectName("danger")

        for b in (self.b_dl, self.b_kb, self.b_dr, self.b_db):
            b.setFixedHeight(52)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            bl.addWidget(b, 1)
        lay.addLayout(bl)

        self.b_dl.clicked.connect(lambda: self._act("left"))
        self.b_kb.clicked.connect(lambda: self._act("keep"))
        self.b_dr.clicked.connect(lambda: self._act("right"))
        self.b_db.clicked.connect(lambda: self._act("both"))

        self.empty = QLabel("")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setStyleSheet(f"font-size: 20px; color: {C_MUTED};")
        self.empty.setVisible(False)
        lay.addWidget(self.empty)

    def _shortcuts(self):
        QShortcut(QKeySequence(Qt.Key.Key_Left), self,
                  activated=lambda: self._act("left"))
        QShortcut(QKeySequence(Qt.Key.Key_Right), self,
                  activated=lambda: self._act("right"))
        QShortcut(QKeySequence(Qt.Key.Key_B), self,
                  activated=lambda: self._act("keep"))
        QShortcut(QKeySequence(Qt.Key.Key_D), self,
                  activated=lambda: self._act("both"))

    # ── logic ─────────────────────────────────────────────────
    def start(self):
        folder = self.mw.current_folder
        if not folder:
            return
        if self.w and self.w.isRunning():
            return
        self.pairs = []
        self.idx = 0
        self.prog.setVisible(True)
        self.prog.setValue(0)
        self.cmp.setVisible(False)
        self.empty.setVisible(False)
        self.sub.setText("Analyzing photos for duplicates...")

        self.w = DupWorker(folder)
        self.w.progress.connect(
            lambda c, t: self.prog.setValue(int(c / max(t, 1) * 100))
        )
        self.w.done.connect(self._done)
        self.w.start()

    def _done(self, pairs):
        self.prog.setVisible(False)
        self.pairs = pairs
        self.idx = 0
        if not pairs:
            self.cmp.setVisible(False)
            self.empty.setText("\u2713 No duplicates found!")
            self.empty.setVisible(True)
            self.sub.setText("No duplicate photos detected.")
            return
        self.cmp.setVisible(True)
        self.sub.setText(f"Found {len(pairs)} duplicate pair(s)")
        self._show()

    def _show(self):
        while self.idx < len(self.pairs):
            l, r = self.pairs[self.idx]
            if l.exists() and r.exists():
                self.left.set_image(l)
                self.right.set_image(r)
                self.cnt.setText(f"Pair {self.idx + 1} / {len(self.pairs)}")
                return
            self.idx += 1
        self.cmp.setVisible(False)
        self.empty.setText("\u2713 All duplicates reviewed!")
        self.empty.setVisible(True)
        self.sub.setText("All pairs processed.")

    def _act(self, action: str):
        if self.idx >= len(self.pairs):
            return
        l, r = self.pairs[self.idx]
        trash = ensure_trash(self.mw.current_folder)
        if action == "left":
            move_to_trash(l, trash)
        elif action == "right":
            move_to_trash(r, trash)
        elif action == "both":
            move_to_trash(l, trash)
            move_to_trash(r, trash)
        self.idx += 1
        self._show()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.idx < len(self.pairs):
            l, r = self.pairs[self.idx]
            if l.exists() and r.exists():
                self.left.set_image(l)
                self.right.set_image(r)


class NormPage(QWidget):
    """Name Normaliser — flatten & rename to YYYY_MM_DD_ID."""

    def __init__(self, mw: "MainWindow"):
        super().__init__()
        self.mw = mw
        self.w: NormWorker | None = None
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
            "  \u2022  Rename every photo to  YYYY_MM_DD_ID"
        )
        desc.setStyleSheet(
            f"font-size: 15px; color: {C_MUTED};"
        )
        lay.addWidget(desc)

        self.btn = QPushButton("Start Normalisation")
        self.btn.setObjectName("primary")
        self.btn.setFixedSize(260, 52)
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.clicked.connect(self.start)
        lay.addWidget(self.btn, alignment=Qt.AlignmentFlag.AlignCenter)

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
        lay.addWidget(self.res)

    def start(self):
        folder = self.mw.current_folder
        if not folder:
            return
        if self.w and self.w.isRunning():
            return
        reply = QMessageBox.question(
            self, "Confirm",
            "This will rename and move all photos in the folder.\nContinue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self.btn.setVisible(False)
        self.prog.setVisible(True)
        self.st.setText("Processing...")
        self.res.setText("")

        self.w = NormWorker(folder)
        self.w.progress.connect(self._prog)
        self.w.done.connect(self._done)
        self.w.start()

    def _prog(self, c, t, msg):
        self.prog.setValue(int(c / max(t, 1) * 100))
        self.st.setText(msg)

    def _done(self, n):
        self.prog.setVisible(False)
        self.st.setText("")
        if n == 0:
            self.res.setText("No photos found.")
            self.res.setStyleSheet(
                f"color: {C_WARNING}; font-size: 16px; font-weight: 600;"
            )
        else:
            self.res.setText(f"\u2713 Successfully normalised {n} photos!")
            self.res.setStyleSheet(
                f"color: {C_SUCCESS}; font-size: 16px; font-weight: 600;"
            )
        self.btn.setVisible(True)
        self.btn.setText("Run Again")


class RankPage(QWidget):
    """Photo Ranker — rate photos 1-5 ($) with instant keyboard shortcuts."""

    def __init__(self, mw: "MainWindow"):
        super().__init__()
        self.mw = mw
        self.photos: list[Path] = []
        self.idx = 0
        self._build()
        self._shortcuts()

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 24, 32, 24)
        lay.setSpacing(16)

        # Header
        h = QHBoxLayout()
        hv = QVBoxLayout()
        hv.setSpacing(4)
        title = QLabel("Photo Ranker")
        title.setStyleSheet("font-size: 26px; font-weight: 800;")
        hv.addWidget(title)
        self.sub = QLabel(
            "Press  1  2  3  4  5  to rate   |   \u2190 previous   |   \u2192 skip"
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

        # Image display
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

        # Rating buttons 1-5
        rl = QHBoxLayout()
        rl.setSpacing(10)
        self.rbtns: list[QPushButton] = []
        for i in range(1, 6):
            b = QPushButton(f"{'$' * i}\n[{i}]")
            b.setFixedHeight(56)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _, r=i: self.rate(r))
            rl.addWidget(b)
            self.rbtns.append(b)
        lay.addLayout(rl)

        # Navigation
        nl = QHBoxLayout()
        nl.setSpacing(10)
        self.bprev = QPushButton("\u2190 Previous")
        self.bprev.setObjectName("ghost")
        self.bprev.setFixedHeight(44)
        self.bprev.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bprev.clicked.connect(self.prev)

        self.bskip = QPushButton("Skip \u2192")
        self.bskip.setObjectName("ghost")
        self.bskip.setFixedHeight(44)
        self.bskip.setCursor(Qt.CursorShape.PointingHandCursor)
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
        QShortcut(QKeySequence(Qt.Key.Key_Left), self, activated=self.prev)
        QShortcut(QKeySequence(Qt.Key.Key_Right), self, activated=self.next)

    # ── logic ─────────────────────────────────────────────────
    def start(self):
        folder = self.mw.current_folder
        if not folder:
            return
        self.photos = find_photos(folder)
        self.idx = 0
        if not self.photos:
            self.img.setVisible(False)
            self.empty.setText("No photos found.")
            self.empty.setVisible(True)
            return
        self.img.setVisible(True)
        self.empty.setVisible(False)
        self._show()

    def _show(self):
        # Skip deleted / missing files
        while self.idx < len(self.photos) and not self.photos[self.idx].exists():
            self.idx += 1

        if self.idx >= len(self.photos) or self.idx < 0:
            self.img.setVisible(False)
            self.empty.setText("\u2713 All photos rated!")
            self.empty.setVisible(True)
            self.cnt.setText("")
            self.cur_rating.setText("")
            return

        p = self.photos[self.idx]
        pm = QPixmap(str(p))
        if pm.isNull():
            self.img.setText("Failed to load")
            return
        sz = self.img.size()
        if sz.width() > 0 and sz.height() > 0:
            pm = pm.scaled(
                sz,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        self.img.setPixmap(pm)
        w, h = get_resolution(p)
        self.info.setText(f"{p.name}  |  {w}\u00d7{h}")
        self.cnt.setText(f"{self.idx + 1} / {len(self.photos)}")

        m = re.match(r"^(\$+)_", p.stem)
        if m:
            self.cur_rating.setText(f"Current: {'$' * len(m.group(1))}")
        else:
            self.cur_rating.setText("Not rated")

    def rate(self, n: int):
        if self.idx >= len(self.photos):
            return
        p = self.photos[self.idx]
        new = self._apply(p, n)
        self.photos[self.idx] = new
        self.next()

    @staticmethod
    def _apply(path: Path, n: int) -> Path:
        name = path.stem
        ext = path.suffix
        # Strip any existing rating prefix
        name = re.sub(r"^\$+_", "", name)

        date_re = re.compile(r"\d{4}_\d{2}_\d{2}_\d+")
        if date_re.search(name):
            new_name = "$" * n + "_" + name
        else:
            dt = get_photo_date(path)
            new_name = "$" * n + "_" + dt.strftime("%Y_%m_%d") + "_1"

        new_path = path.parent / (new_name + ext)
        if new_path == path:
            return path

        c = 1
        while new_path.exists():
            if date_re.search(name):
                base = new_name.rsplit("_", 1)[0]
                new_name = base + f"_{c}"
            else:
                new_name = (
                    "$" * n + "_" + dt.strftime("%Y_%m_%d") + f"_{c}"
                )
            new_path = path.parent / (new_name + ext)
            c += 1

        try:
            path.rename(new_path)
        except Exception as e:
            print(f"Rename error: {e}")
            return path
        return new_path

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
        if self.photos and self.idx < len(self.photos):
            self._show()


# ═══════════════════════════════════════════════════════════════
#  MAIN WINDOW
# ═══════════════════════════════════════════════════════════════
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("photo_sort")
        self.setMinimumSize(1100, 750)
        self.resize(1400, 900)
        self.current_folder: str | None = None
        self._build()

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

        # Logo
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

        # Folder section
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

        bf = QPushButton("\U0001F4C2  Select Folder")
        bf.setObjectName("primary")
        bf.setFixedHeight(40)
        bf.setCursor(Qt.CursorShape.PointingHandCursor)
        bf.clicked.connect(self._select_folder)
        sl.addWidget(bf)

        sl.addSpacing(12)

        # Modes section
        mlbl = QLabel("MODES")
        mlbl.setStyleSheet(
            f"font-size: 10px; font-weight: 700; color: {C_MUTED};"
            f"  letter-spacing: 2px;"
        )
        sl.addWidget(mlbl)

        self.modes: list[ModeButton] = []
        for icon, title, sub, idx in [
            ("\U0001F50D", "Duplicate Deleter", "Find & remove dupes", 1),
            ("\U0001F4DD", "Name Normaliser",   "Standardize names",   2),
            ("\u2B50",     "Photo Ranker",      "Rate your photos",    3),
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

    # ── actions ───────────────────────────────────────────────
    def _select_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Select Photo Folder")
        if d:
            self.current_folder = d
            self.folder_lbl.setText(d)
            self.folder_lbl.setStyleSheet(
                f"background-color: {C_CARD}; border-radius: 8px;"
                f"  padding: 10px; font-size: 12px; color: {C_TEXT};"
                f"  border: 1px solid {C_ACCENT};"
            )

    def _switch(self, idx: int):
        if not self.current_folder:
            QMessageBox.warning(
                self, "No Folder", "Please select a folder first."
            )
            return
        for i, b in enumerate(self.modes):
            b.set_active(i == idx - 1)
        self.stack.setCurrentIndex(idx)
        if idx == 1:
            self.dup.start()
        elif idx == 3:
            self.rank.start()


# ═══════════════════════════════════════════════════════════════
#  ENTRY POINT
# ═══════════════════════════════════════════════════════════════
def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLE)
    app.setFont(QFont("Segoe UI", 10))
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()