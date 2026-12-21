"""Shared UI helpers for photo_sort v2: image loading, toasts, dialogs."""
from __future__ import annotations

import os
import queue
import weakref
from collections import OrderedDict
from pathlib import Path

from PIL import Image, ImageOps
from PyQt6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QSize,
    Qt,
    QThread,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QImage,
    QImageIOHandler,
    QImageReader,
    QKeySequence,
    QPixmap,
    QShortcut,
)
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    QHeaderView,
    QAbstractItemView,
)

import catalog
import core as pc
import i18n
import sidecar
import theme

def weak_slot(obj, method_name: str):
    """Connect a cross-thread signal to a bound method without keeping obj alive.

    Queued events must never outlive the receiver: if the widget is destroyed
    while a worker signal is still in flight, Qt aborts in QObject::event.
    """
    ref = weakref.ref(obj)

    def slot(*args):
        target = ref()
        if target is not None:
            getattr(target, method_name)(*args)

    return slot


_SWAP_AXES = {
    QImageIOHandler.Transformation.TransformationRotate90,
    QImageIOHandler.Transformation.TransformationRotate270,
    QImageIOHandler.Transformation.TransformationFlipAndRotate90,
    QImageIOHandler.Transformation.TransformationMirrorAndRotate90,
}


def _pil_to_image(im: Image.Image, box_w: int, box_h: int):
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
        return q, (w, h), ""
    except Exception as exc:
        return None, None, str(exc)


def load_image_sync(path, box_w: int, box_h: int):
    """Load a scaled, EXIF-oriented QImage (safe off the GUI thread)."""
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
                return _pil_to_image(im, box_w, box_h)
        except Exception as exc:
            return None, None, str(exc)
    if ext in (".png", ".webp"):
        try:
            with Image.open(path) as im:
                orient = im.getexif().get(274, 1)
                if orient not in (None, 1):
                    return _pil_to_image(im, box_w, box_h)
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
    return img, (img.width(), img.height()), ""


def load_pixmap_sync(path, box_w: int, box_h: int):
    """GUI-thread wrapper: load_image_sync + QPixmap conversion."""
    img, dims, err = load_image_sync(path, box_w, box_h)
    return (QPixmap.fromImage(img) if img is not None else None), dims, err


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

    def run(self) -> None:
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
            pm, dims, err = load_image_sync(path, bw, bh)
            if pm is not None:
                self._cache[key] = (pm, dims, err)
                if len(self._cache) > self._max_cache:
                    self._cache.popitem(last=False)
            self.loaded.emit(gen, path, pm, dims, err)


class ThumbnailLoader(QThread):
    """Generate/load WebP thumbnails off the UI thread."""

    loaded = pyqtSignal(int, object, int)  # photo_id, QImage, size_px

    def __init__(self, max_cache: int = 300):
        super().__init__()
        self._queue: queue.Queue = queue.Queue()
        self._cache: OrderedDict = OrderedDict()
        self._max_cache = max_cache
        self._stop = False

    def request(self, photo_id: int, photo_path, dest_path, size_px: int) -> None:
        self._queue.put((int(photo_id), str(photo_path), str(dest_path), int(size_px)))

    def stop(self) -> None:
        self._stop = True
        self._queue.put(None)

    def run(self) -> None:
        while not self._stop:
            item = self._queue.get()
            if item is None:
                break
            photo_id, photo_path, dest_path, size_px = item
            if self._stop:
                break
            key = (photo_id, size_px)
            cached = self._cache.get(key)
            if cached is not None:
                self._cache.move_to_end(key)
                self.loaded.emit(photo_id, cached, size_px)
                continue
            try:
                dest = Path(dest_path)
                if not dest.exists():
                    catalog.generate_thumbnail(photo_path, dest, size_px)
                img = QImage(str(dest))
                if img.isNull():
                    continue
                self._cache[key] = img
                if len(self._cache) > self._max_cache:
                    self._cache.popitem(last=False)
                self.loaded.emit(photo_id, img, size_px)
            except Exception:
                continue


class Toast(QFrame):
    """Small transient notification with an optional action."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("toast")
        self.setStyleSheet(
            "QFrame#toast { background-color: #1A1A2E; border: 1px solid #7C5CFF;"
            " border-radius: 12px; }"
        )
        self._effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._effect)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.setSpacing(12)
        self.label = QLabel("")
        self.label.setStyleSheet("color: #E8E8F0;")
        lay.addWidget(self.label)
        self.action = QPushButton("")
        self.action.setObjectName("ghost")
        self.action.setVisible(False)
        lay.addWidget(self.action)
        self.setVisible(False)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._hide)
        self._callback = None
        self.action.clicked.connect(self._run_action)

    def show_message(self, text: str, action_text: str = "", callback=None, duration: int = 4500):
        self.label.setText(text)
        self._callback = callback
        self.action.setVisible(bool(action_text))
        self.action.setText(action_text)
        self.adjustSize()
        self.reposition()
        self.setVisible(True)
        self.raise_()
        self._effect.setOpacity(1.0)
        self._timer.start(duration)

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is not None:
            self.move(
                max(12, (parent.width() - self.width()) // 2),
                max(12, parent.height() - self.height() - 42),
            )

    def _run_action(self):
        self._timer.stop()
        self._hide()
        if self._callback:
            self._callback()

    def stop(self) -> None:
        self._timer.stop()
        self.setVisible(False)

    def _hide(self):
        self.setVisible(False)


class HelpDialog(QDialog):
    """Keyboard shortcuts overlay (``?``)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(i18n.t("help.title"))
        self.resize(640, 560)
        lay = QVBoxLayout(self)
        title = QLabel(i18n.t("help.title"))
        title.setObjectName("title")
        lay.addWidget(title)
        rows = [
            (i18n.t("help.global"), [
                ("Ctrl+O", "Choisir un dossier"),
                ("Ctrl+1 / 2 / 3 / 4 / 5", "Grille / Doublons / Normaliser / Corbeille / Réglages"),
                ("?", "Afficher cette aide"),
                ("Échap", "Fermer la loupe / revenir"),
            ]),
            (i18n.t("help.grid"), [
                ("0–5", "Noter la sélection"),
                ("F", "Basculer favori"),
                ("P / X", "Choisir / rejeter"),
                ("Entrée", "Ouvrir dans la loupe"),
                ("Suppr", "Mettre à la corbeille"),
                ("Ctrl+A", "Tout sélectionner"),
                ("F5", "Rescanner le dossier"),
            ]),
            (i18n.t("help.culling"), [
                ("← / →", "Photo précédente / suivante"),
                ("Molette", "Zoom"),
                ("Double-clic", "Ajuster / 100 %"),
                ("F", "Plein écran"),
                ("P / X", "Choisir / rejeter"),
                ("0–5", "Noter"),
                ("Échap", "Retour à la grille"),
            ]),
            (i18n.t("help.duplicates"), [
                ("↑ / ←", "Groupe précédent"),
                ("K", "Garder la meilleure"),
                ("B", "Tout garder"),
                ("→", "Supprimer celle-ci"),
                ("D", "Supprimer le groupe"),
            ]),
        ]
        table = QTableWidget(sum(len(r[1]) for r in rows), 2)
        table.setHorizontalHeaderLabels(["Raccourci", "Action"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        row = 0
        for section, items in rows:
            for key, desc in items:
                table.setItem(row, 0, QTableWidgetItem(key))
                table.setItem(row, 1, QTableWidgetItem(f"{section} — {desc}"))
                row += 1
        lay.addWidget(table, 1)
        close = QPushButton(i18n.t("help.close"))
        close.setObjectName("primary")
        close.clicked.connect(self.accept)
        lay.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)


class ImageCard(QFrame):
    """Framed image card with metadata (used by duplicate comparison)."""

    def __init__(self, title: str = ""):
        super().__init__()
        self.setStyleSheet(
            "QFrame { background-color: #1A1A2E; border-radius: 16px;"
            " border: 1px solid #2A2A40; }"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)
        self.lbl = QLabel(title)
        self.lbl.setStyleSheet("font-size: 13px; font-weight: 700; color: #9D7FFF;")
        lay.addWidget(self.lbl)
        self.img = QLabel()
        self.img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.img.setMinimumSize(300, 300)
        self.img.setStyleSheet("background-color: #0B0B14; border-radius: 12px;")
        lay.addWidget(self.img, 1)
        self.info = QLabel("")
        self.info.setStyleSheet("font-size: 12px; color: #A0A0B8;")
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
        self.img.setText(i18n.t("common.loading"))
        self.info.setText(path.name)

    def set_result(self, pm, dims, err: str, path: Path) -> None:
        if pm is None:
            self.img.setPixmap(QPixmap())
            self.img.setText(i18n.t("common.failed_load"))
            self.info.setText(f"{path.name}  |  {err}" if err else path.name)
            return
        self.img.setText("")
        self.img.setPixmap(pm)
        w, h = dims or (0, 0)
        try:
            mb = path.stat().st_size / (1024 * 1024)
        except OSError:
            mb = 0.0
        self.info.setText(f"{w}×{h}  |  {mb:.1f} Mo  |  {path.name}")

    def clear(self):
        self.img.clear()
        self.img.setText("")
        self.info.setText("")


class ModeButton(QPushButton):
    """Sidebar navigation button with icon, title and subtitle."""

    def __init__(self, icon_name: str, title: str, subtitle: str = ""):
        super().__init__()
        self.setObjectName("nav")
        self.setCheckable(True)
        self.setFixedHeight(56)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setIcon(theme.icon(icon_name))
        self.setIconSize(QSize(20, 20))
        self.setText(f"  {title}" + (f"\n  {subtitle}" if subtitle else ""))
        self.setStyleSheet("text-align: left; padding: 8px 12px;")


class ScanWorker(QThread):
    progress = pyqtSignal(int, int)
    done = pyqtSignal(object)
    error = pyqtSignal(str)

    def __init__(self, root, db_path, thumbs_dir, trash_dir):
        super().__init__()
        self.root = str(root)
        self.db_path = db_path
        self.thumbs_dir = thumbs_dir
        self.trash_dir = trash_dir

    def run(self) -> None:
        cat = None
        try:
            cat = catalog.Catalog(self.db_path, self.thumbs_dir, self.trash_dir)
            stats = cat.scan(
                self.root,
                progress=lambda c, t: self.progress.emit(c, t),
                should_cancel=self.isInterruptionRequested,
            )
            self.done.emit(stats)
        except Exception as exc:
            self.error.emit(str(exc))
        finally:
            if cat is not None:
                cat.close()


class MigrationWorker(QThread):
    done = pyqtSignal(object)
    error = pyqtSignal(str)

    def __init__(self, photos):
        super().__init__()
        self.photos = [Path(p) for p in photos]

    def run(self) -> None:
        try:
            result = sidecar.migrate_legacy_ratings(self.photos)
            self.done.emit(result)
        except Exception as exc:
            self.error.emit(str(exc))


def export_subfolder(row, by: str) -> str:
    if by == "rating":
        return f"{row.rating} etoiles" if row.rating else "non notees"
    return (row.taken_at or "date inconnue")[:10]


def export_name(row, prefix: bool) -> str:
    if prefix and row.rating:
        return "$" * row.rating + "_" + row.name
    return row.name


class ExportWorker(QThread):
    progress = pyqtSignal(int, int)
    done = pyqtSignal(int)
    error = pyqtSignal(str)

    def __init__(self, rows, dest: Path, mode: str, by: str, prefix: bool, move: bool):
        super().__init__()
        self.rows = rows
        self.dest = Path(dest)
        self.mode = mode  # "csv" | "folders"
        self.by = by      # "rating" | "date"
        self.prefix = prefix
        self.move = move

    def run(self) -> None:
        import csv
        import shutil

        try:
            self.dest.mkdir(parents=True, exist_ok=True)
            if self.mode == "csv":
                path = self.dest / "photo_sort_export.csv"
                with path.open("w", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    writer.writerow([
                        "path", "name", "taken_at", "rating", "color",
                        "favorite", "tags", "width", "height", "size_bytes",
                    ])
                    for row in self.rows:
                        writer.writerow([
                            str(row.path), row.name, row.taken_at or "",
                            row.rating, row.color, int(row.favorite),
                            ",".join(row.tags), row.width, row.height,
                            row.size_bytes,
                        ])
                self.done.emit(len(self.rows))
                return
            total = len(self.rows)
            done = 0
            for row in self.rows:
                if self.isInterruptionRequested():
                    break
                sub = export_subfolder(row, self.by)
                target_dir = self.dest / sub
                target_dir.mkdir(parents=True, exist_ok=True)
                name = export_name(row, self.prefix)
                target = target_dir / name
                n = 2
                while target.exists():
                    target = target_dir / f"{Path(name).stem}_{n}{Path(name).suffix}"
                    n += 1
                if self.move:
                    shutil.move(str(row.path), str(target))
                else:
                    shutil.copy2(str(row.path), str(target))
                done += 1
                self.progress.emit(done, total)
            self.done.emit(done)
        except Exception as exc:
            self.error.emit(str(exc))
