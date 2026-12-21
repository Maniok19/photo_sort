"""Full-screen culling view (loupe) for photo_sort v2."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QPoint, QPointF, QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QIcon,
    QImage,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
    QShortcut,
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import catalog
import i18n
import ui_common
import sidecar
import theme

COLOR_HEX = {
    "none": "#00000000", "red": "#FF4D6D", "yellow": "#FBBF24",
    "green": "#4ADE80", "blue": "#38BDF8", "purple": "#A78BFA",
}


class ZoomImage(QWidget):
    """Image canvas with wheel zoom, drag pan and fit/100% toggle."""

    view_changed = pyqtSignal(float, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(240, 180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._pixmap: QPixmap | None = None
        self._scale = 1.0
        self._offset = QPointF(0, 0)
        self._fit = True
        self._drag_start: QPoint | None = None
        self._drag_offset = QPointF(0, 0)
        self._syncing = False

    def set_image(self, pixmap: QPixmap | None) -> None:
        self._pixmap = pixmap
        self._fit = True
        self._offset = QPointF(0, 0)
        self._compute_fit()
        self.update()

    def clear(self) -> None:
        self._pixmap = None
        self.update()

    def _compute_fit(self) -> None:
        if self._pixmap is None or self._pixmap.isNull():
            self._scale = 1.0
            return
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return
        self._scale = min(w / self._pixmap.width(), h / self._pixmap.height())
        self._offset = QPointF(0, 0)

    def fit(self) -> None:
        self._fit = True
        self._compute_fit()
        self.update()
        self.view_changed.emit(self._scale, self._offset)

    def actual_size(self) -> None:
        self._fit = False
        self._scale = 1.0
        self._offset = QPointF(0, 0)
        self.update()
        self.view_changed.emit(self._scale, self._offset)

    def apply_view(self, scale: float, offset: QPointF) -> None:
        self._syncing = True
        self._fit = False
        self._scale = scale
        self._offset = QPointF(offset)
        self._syncing = False
        self.update()

    def wheelEvent(self, event) -> None:
        if self._pixmap is None:
            return
        delta = event.angleDelta().y()
        factor = 1.15 if delta > 0 else 1 / 1.15
        self._fit = False
        self._scale = max(0.05, min(20.0, self._scale * factor))
        self.update()
        self.view_changed.emit(self._scale, self._offset)
        event.accept()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start = event.position().toPoint()
            self._drag_offset = QPointF(self._offset)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_start is not None:
            delta = event.position().toPoint() - self._drag_start
            self._offset = self._drag_offset + QPointF(delta)
            self._fit = False
            self.update()
            self.view_changed.emit(self._scale, self._offset)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_start = None
        self.unsetCursor()

    def mouseDoubleClickEvent(self, event) -> None:
        if self._fit:
            self.actual_size()
        else:
            self.fit()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._fit:
            self._compute_fit()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#0B0B14"))
        if self._pixmap is None or self._pixmap.isNull():
            painter.setPen(QColor("#A0A0B8"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, i18n.t("common.loading"))
            return
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        w = self._pixmap.width() * self._scale
        h = self._pixmap.height() * self._scale
        x = (self.width() - w) / 2 + self._offset.x()
        y = (self.height() - h) / 2 + self._offset.y()
        painter.drawPixmap(QRect(int(x), int(y), int(w), int(h)), self._pixmap)


class CompareWidget(QWidget):
    """2–4 photos side by side with synchronised zoom/pan."""

    def __init__(self, count: int, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.panels: list[ZoomImage] = []
        for _ in range(count):
            panel = ZoomImage()
            panel.view_changed.connect(self._sync)
            lay.addWidget(panel, 1)
            self.panels.append(panel)

    def _sync(self, scale: float, offset) -> None:
        sender = self.sender()
        for panel in self.panels:
            if panel is not sender:
                panel.apply_view(scale, offset)

    def set_images(self, pixmaps: list[QPixmap]) -> None:
        for panel, pm in zip(self.panels, pixmaps):
            panel.set_image(pm)


class CullingPage(QWidget):
    back_requested = pyqtSignal()
    rating_changed = pyqtSignal(int)
    date_requested = pyqtSignal(int)

    def __init__(self, cat: catalog.Catalog, loader, thumb_loader, parent=None):
        super().__init__(parent)
        self.cat = cat
        self.loader = loader
        self.thumb_loader = thumb_loader
        self.photo_ids: list[int] = []
        self.idx = 0
        self._gen = 0
        self._current: catalog.PhotoRow | None = None
        self._compare_pixmaps: dict[str, QPixmap] = {}
        self._compare_ids: list[int] = []
        self._film_items: dict[int, QListWidgetItem] = {}
        self._build()
        self._shortcuts()
        self.loader.loaded.connect(ui_common.weak_slot(self, "_on_loaded"))
        self.thumb_loader.loaded.connect(ui_common.weak_slot(self, "_on_thumb_loaded"))

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(10)

        # top bar
        top = QHBoxLayout()
        top.setSpacing(8)
        self.back_btn = QPushButton("← " + i18n.t("common.back"))
        self.back_btn.setObjectName("ghost")
        self.back_btn.clicked.connect(self.back_requested.emit)
        top.addWidget(self.back_btn)
        self.title_lbl = QLabel("")
        self.title_lbl.setStyleSheet("font-weight: 700;")
        top.addWidget(self.title_lbl)
        top.addStretch()
        self.counter_lbl = QLabel("")
        self.counter_lbl.setObjectName("badge")
        top.addWidget(self.counter_lbl)
        for n in range(0, 6):
            b = QPushButton("0" if n == 0 else "★" * n)
            b.setFixedHeight(32)
            b.setToolTip(f"Noter {n}")
            b.clicked.connect(lambda _, r=n: self.set_rating(r))
            top.addWidget(b)
        self.fav_btn = QPushButton("♥")
        self.fav_btn.setToolTip(i18n.t("cull.favorite"))
        self.fav_btn.clicked.connect(self.toggle_favorite)
        top.addWidget(self.fav_btn)
        self.color_combo = QComboBox()
        self.color_combo.addItem(i18n.t("color.none"), "none")
        for color in ("red", "yellow", "green", "blue", "purple"):
            self.color_combo.addItem(i18n.t(f"color.{color}"), color)
        self.color_combo.currentIndexChanged.connect(self._on_color)
        top.addWidget(self.color_combo)
        self.compare_btn = QPushButton(i18n.t("cull.compare"))
        self.compare_btn.setCheckable(True)
        self.compare_btn.toggled.connect(self._toggle_compare)
        top.addWidget(self.compare_btn)
        self.exif_btn = QPushButton(i18n.t("cull.exif"))
        self.exif_btn.setCheckable(True)
        self.exif_btn.setChecked(True)
        self.exif_btn.toggled.connect(self._toggle_exif)
        top.addWidget(self.exif_btn)
        self.date_btn = QPushButton(i18n.t("cull.date_edit"))
        self.date_btn.clicked.connect(self._request_date)
        top.addWidget(self.date_btn)
        lay.addLayout(top)

        # main area: image stack + EXIF panel
        main = QHBoxLayout()
        main.setSpacing(10)
        self.stack = QStackedWidget()
        self.zoom = ZoomImage()
        self.stack.addWidget(self.zoom)
        self.compare_widget: CompareWidget | None = None
        main.addWidget(self.stack, 1)

        self.exif_panel = QFrame()
        self.exif_panel.setFixedWidth(280)
        self.exif_panel.setStyleSheet(
            "QFrame { background-color: #14141F; border: 1px solid #2A2A40;"
            " border-radius: 12px; }"
        )
        el = QVBoxLayout(self.exif_panel)
        el.setContentsMargins(12, 12, 12, 12)
        exif_title = QLabel(i18n.t("cull.exif"))
        exif_title.setStyleSheet("font-weight: 700;")
        el.addWidget(exif_title)
        self.exif_form = QFormLayout()
        self.exif_labels: dict[str, QLabel] = {}
        for key in ("date", "camera", "lens", "iso", "aperture", "shutter",
                    "focal", "gps", "dimensions", "size", "path", "sidecar"):
            lbl = QLabel("—")
            lbl.setWordWrap(True)
            lbl.setStyleSheet("color: #A0A0B8;")
            self.exif_labels[key] = lbl
            self.exif_form.addRow(key.capitalize(), lbl)
        el.addLayout(self.exif_form)
        el.addStretch()
        main.addWidget(self.exif_panel)
        lay.addLayout(main, 1)

        # filmstrip
        self.film = QListWidget()
        self.film.setFlow(QListWidget.Flow.LeftToRight)
        self.film.setViewMode(QListWidget.ViewMode.IconMode)
        self.film.setIconSize(QSize(96, 72))
        self.film.setFixedHeight(104)
        self.film.setSpacing(4)
        self.film.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.film.currentRowChanged.connect(self._on_film_row)
        lay.addWidget(self.film)

    def _shortcuts(self):
        QShortcut(QKeySequence(Qt.Key.Key_Left), self, activated=self.prev)
        QShortcut(QKeySequence(Qt.Key.Key_Right), self, activated=self.next)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self.back_requested.emit)
        QShortcut(QKeySequence("P"), self, activated=lambda: self.set_rating(5))
        QShortcut(QKeySequence("X"), self, activated=self.reject)
        QShortcut(QKeySequence("F"), self, activated=self.toggle_favorite)
        for n in range(0, 6):
            QShortcut(QKeySequence(str(n)), self, activated=lambda r=n: self.set_rating(r))

    def set_theme(self, name: str) -> None:
        c = theme.tokens(name)
        self.exif_panel.setStyleSheet(
            f"QFrame {{ background-color: {c['bg2']}; border: 1px solid {c['border']};"
            " border-radius: 12px; }"
        )

    # ── navigation ───────────────────────────────────────────────────────
    def open_photos(self, photo_ids: list[int], start_id: int | None = None) -> None:
        self.photo_ids = list(photo_ids)
        self.idx = 0
        if start_id is not None and start_id in self.photo_ids:
            self.idx = self.photo_ids.index(start_id)
        self._populate_filmstrip()
        self._show_index(self.idx)

    def _populate_filmstrip(self) -> None:
        self.film.blockSignals(True)
        self.film.clear()
        self._film_items.clear()
        for pid in self.photo_ids:
            row = self.cat.get_photo(pid)
            item = QListWidgetItem(row.name if row else str(pid))
            item.setData(Qt.ItemDataRole.UserRole, pid)
            item.setSizeHint(QSize(104, 88))
            self.film.addItem(item)
            self._film_items[pid] = item
            if row is not None:
                path, _ = self.cat.thumb_path(pid, catalog.THUMB_SIZE_GRID)
                self.thumb_loader.request(pid, row.path, path, catalog.THUMB_SIZE_GRID)
        self.film.blockSignals(False)

    def _on_thumb_loaded(self, photo_id: int, image, size_px: int) -> None:
        item = self._film_items.get(photo_id)
        if item is not None:
            item.setIcon(QIcon(QPixmap.fromImage(image)))

    def _on_film_row(self, row: int) -> None:
        if 0 <= row < len(self.photo_ids) and row != self.idx:
            self._show_index(row)

    def _show_index(self, index: int) -> None:
        if not self.photo_ids:
            return
        self.idx = max(0, min(len(self.photo_ids) - 1, index))
        pid = self.photo_ids[self.idx]
        row = self.cat.get_photo(pid)
        if row is None:
            return
        self._current = row
        self.title_lbl.setText(row.name)
        self.counter_lbl.setText(f"{self.idx + 1} / {len(self.photo_ids)}")
        self.fav_btn.setText("♥" if row.favorite else "♡")
        self.color_combo.blockSignals(True)
        self.color_combo.setCurrentIndex(max(0, self.color_combo.findData(row.color)))
        self.color_combo.blockSignals(False)
        self._update_exif(row)
        self.film.blockSignals(True)
        self.film.setCurrentRow(self.idx)
        self.film.blockSignals(False)
        self._gen += 1
        gen = self._gen
        self.zoom.clear()
        size = self.zoom.size()
        self.loader.request(row.path, max(1, size.width()), max(1, size.height()), gen)
        # Prefetch neighbours.
        for offset in (-1, 1):
            j = self.idx + offset
            if 0 <= j < len(self.photo_ids):
                nrow = self.cat.get_photo(self.photo_ids[j])
                if nrow is not None:
                    path, _ = self.cat.thumb_path(nrow.id, catalog.THUMB_SIZE_GRID)
                    self.thumb_loader.request(nrow.id, nrow.path, path, catalog.THUMB_SIZE_GRID)

    def _on_loaded(self, gen: int, path: str, pm, dims, err: str) -> None:
        if gen != self._gen or self._current is None:
            return
        if path != str(self._current.path):
            return
        if isinstance(pm, QImage):
            pm = QPixmap.fromImage(pm)
        if self.compare_btn.isChecked():
            self._compare_pixmaps[path] = pm
            self._maybe_finish_compare()
            return
        if pm is None:
            self.zoom.set_image(None)
            return
        self.zoom.set_image(pm)

    def prev(self) -> None:
        if self.idx > 0:
            self._show_index(self.idx - 1)

    def next(self) -> None:
        if self.idx < len(self.photo_ids) - 1:
            self._show_index(self.idx + 1)

    # ── actions ──────────────────────────────────────────────────────────
    def set_rating(self, rating: int) -> None:
        if self._current is None:
            return
        session = self.cat.begin_session("cull")
        if self.cat.set_rating(self._current.id, rating, session_id=session):
            self._current.rating = rating
            self.rating_changed.emit(self._current.id)
        self.cat.end_session(session)

    def reject(self) -> None:
        if self._current is None:
            return
        session = self.cat.begin_session("cull")
        self.cat.set_rating(self._current.id, 0, session_id=session)
        self.cat.set_color(self._current.id, "red", session_id=session)
        self._current.rating = 0
        self._current.color = "red"
        self.color_combo.blockSignals(True)
        self.color_combo.setCurrentIndex(self.color_combo.findData("red"))
        self.color_combo.blockSignals(False)
        self.rating_changed.emit(self._current.id)
        self.cat.end_session(session)

    def toggle_favorite(self) -> None:
        if self._current is None:
            return
        session = self.cat.begin_session("cull")
        new = not self._current.favorite
        if self.cat.set_favorite(self._current.id, new, session_id=session):
            self._current.favorite = new
            self.fav_btn.setText("♥" if new else "♡")
        self.cat.end_session(session)

    def _on_color(self, index: int) -> None:
        if self._current is None:
            return
        color = self.color_combo.itemData(index) or "none"
        if color == self._current.color:
            return
        session = self.cat.begin_session("cull")
        if self.cat.set_color(self._current.id, color, session_id=session):
            self._current.color = color
        self.cat.end_session(session)

    def _request_date(self) -> None:
        if self._current is not None:
            self.date_requested.emit(self._current.id)

    def _toggle_exif(self, visible: bool) -> None:
        self.exif_panel.setVisible(visible)

    def _toggle_compare(self, enabled: bool) -> None:
        if not enabled:
            if self.compare_widget is not None:
                self.stack.removeWidget(self.compare_widget)
                self.compare_widget.deleteLater()
                self.compare_widget = None
            self.stack.setCurrentWidget(self.zoom)
            if self._current is not None:
                self._show_index(self.idx)
            return
        if not self.photo_ids:
            return
        count = min(4, max(2, len(self.photo_ids) - self.idx))
        ids = self.photo_ids[self.idx:self.idx + count]
        if len(ids) < 2:
            ids = self.photo_ids[:2]
        self._compare_ids = ids
        self._compare_pixmaps = {}
        if self.compare_widget is not None:
            self.stack.removeWidget(self.compare_widget)
            self.compare_widget.deleteLater()
        self.compare_widget = CompareWidget(len(ids))
        self.stack.addWidget(self.compare_widget)
        self.stack.setCurrentWidget(self.compare_widget)
        self._gen += 1
        gen = self._gen
        for pid in ids:
            row = self.cat.get_photo(pid)
            if row is not None:
                self.loader.request(row.path, 900, 700, gen)

    def _maybe_finish_compare(self) -> None:
        if self.compare_widget is None:
            return
        pixmaps = []
        for pid in self._compare_ids:
            row = self.cat.get_photo(pid)
            if row is None:
                return
            pm = self._compare_pixmaps.get(str(row.path))
            if pm is None:
                return
            pixmaps.append(pm)
        self.compare_widget.set_images(pixmaps)

    def _update_exif(self, row: catalog.PhotoRow) -> None:
        def val(x):
            return str(x) if x not in (None, "") else "—"

        self.exif_labels["date"].setText(val(row.taken_at))
        camera = " ".join(x for x in (row.camera_make, row.camera_model) if x)
        self.exif_labels["camera"].setText(val(camera))
        self.exif_labels["lens"].setText(val(row.lens))
        self.exif_labels["iso"].setText(val(row.iso))
        self.exif_labels["aperture"].setText(
            f"f/{row.aperture:g}" if row.aperture else "—"
        )
        self.exif_labels["shutter"].setText(val(row.shutter))
        self.exif_labels["focal"].setText(
            f"{row.focal_mm:g} mm" if row.focal_mm else "—"
        )
        gps = (
            f"{row.gps_lat:.5f}, {row.gps_lon:.5f}"
            if row.gps_lat is not None and row.gps_lon is not None else "—"
        )
        self.exif_labels["gps"].setText(gps)
        self.exif_labels["dimensions"].setText(
            f"{row.width}×{row.height}" if row.width else "—"
        )
        self.exif_labels["size"].setText(f"{row.size_bytes / (1024*1024):.1f} Mo")
        self.exif_labels["path"].setText(str(row.path))
        self.exif_labels["sidecar"].setText(row.sidecar_status)

    def is_busy(self) -> bool:
        return False

    def reset(self) -> None:
        self.photo_ids = []
        self.idx = 0
        self._current = None
        self._gen += 1
        self.zoom.clear()
        self.film.clear()
        self._film_items.clear()
        self.title_lbl.setText("")
        self.counter_lbl.setText("")
