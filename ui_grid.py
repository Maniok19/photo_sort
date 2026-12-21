"""Virtualised thumbnail grid for photo_sort v2."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QPoint,
    QPointF,
    QRect,
    QSize,
    Qt,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
    QShortcut,
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

import catalog
import i18n
import ui_common
import theme

PHOTO_ROLE = int(Qt.ItemDataRole.UserRole) + 1
ID_ROLE = PHOTO_ROLE + 1
RATING_ROLE = PHOTO_ROLE + 2
COLOR_ROLE = PHOTO_ROLE + 3
FAVORITE_ROLE = PHOTO_ROLE + 4
TAKEN_ROLE = PHOTO_ROLE + 5
THUMB_ROLE = PHOTO_ROLE + 6

COLOR_HEX = {
    "none": "#00000000",
    "red": "#FF4D6D",
    "yellow": "#FBBF24",
    "green": "#4ADE80",
    "blue": "#38BDF8",
    "purple": "#A78BFA",
}


class PhotoGridModel(QAbstractListModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[catalog.PhotoRow] = []
        self._thumbs: dict[int, QPixmap] = {}
        self._index_by_id: dict[int, int] = {}

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self.rows):
            return None
        row = self.rows[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return row.name
        if role == PHOTO_ROLE:
            return row
        if role == ID_ROLE:
            return row.id
        if role == RATING_ROLE:
            return row.rating
        if role == COLOR_ROLE:
            return row.color
        if role == FAVORITE_ROLE:
            return row.favorite
        if role == TAKEN_ROLE:
            return row.taken_at
        if role == THUMB_ROLE:
            return self._thumbs.get(row.id)
        if role == Qt.ItemDataRole.AccessibleTextRole:
            return f"{row.name}, note {row.rating} sur 5"
        return None

    def set_rows(self, rows: list[catalog.PhotoRow]) -> None:
        self.beginResetModel()
        self.rows = list(rows)
        self._index_by_id = {r.id: i for i, r in enumerate(self.rows)}
        self.endResetModel()

    def set_thumbnail(self, photo_id: int, image) -> None:
        idx = self._index_by_id.get(photo_id)
        if idx is None:
            return
        self._thumbs[photo_id] = QPixmap.fromImage(image)
        model_index = self.index(idx, 0)
        self.dataChanged.emit(model_index, model_index, [THUMB_ROLE])

    def update_row(self, photo_id: int, **fields) -> None:
        idx = self._index_by_id.get(photo_id)
        if idx is None:
            return
        row = self.rows[idx]
        for key, value in fields.items():
            if hasattr(row, key):
                setattr(row, key, value)
        model_index = self.index(idx, 0)
        self.dataChanged.emit(model_index, model_index)

    def row_by_id(self, photo_id: int):
        idx = self._index_by_id.get(photo_id)
        return self.rows[idx] if idx is not None else None

    def index_of_id(self, photo_id: int) -> QModelIndex:
        idx = self._index_by_id.get(photo_id)
        return self.index(idx, 0) if idx is not None else QModelIndex()


class PhotoGridDelegate(QStyledItemDelegate):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.cell = 200
        self.theme_name = "dark"
        self._c = theme.tokens("dark")

    def set_cell(self, cell: int) -> None:
        self.cell = max(140, min(240, int(cell)))

    def set_theme(self, name: str) -> None:
        self.theme_name = name
        self._c = theme.tokens(name)

    def sizeHint(self, option, index) -> QSize:
        return QSize(self.cell + 12, self.cell + 54)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self._c
        rect = option.rect.adjusted(4, 4, -4, -4)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        card = QRect(rect.x(), rect.y(), rect.width(), rect.height())
        painter.setPen(QPen(QColor(c["accent"] if selected else c["border"]), 2 if selected else 1))
        painter.setBrush(QColor(c["card_hover"] if hover else c["card"]))
        painter.drawRoundedRect(card, 12, 12)

        img_rect = QRect(card.x() + 8, card.y() + 8, card.width() - 16, card.height() - 44)
        pixmap = index.data(THUMB_ROLE)
        if isinstance(pixmap, QPixmap) and not pixmap.isNull():
            scaled = pixmap.scaled(
                img_rect.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = img_rect.x() + (img_rect.width() - scaled.width()) // 2
            y = img_rect.y() + (img_rect.height() - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)
        else:
            painter.setPen(QPen(QColor(c["border"])))
            painter.setBrush(QColor(c["bg"]))
            painter.drawRoundedRect(img_rect, 8, 8)
            painter.setPen(QColor(c["muted"]))
            painter.drawText(img_rect, Qt.AlignmentFlag.AlignCenter, "…")

        # bottom gradient + name
        grad = QLinearGradient(
            QPointF(card.bottomLeft()), QPointF(card.topLeft())
        )
        grad.setColorAt(0, QColor(0, 0, 0, 0))
        grad.setColorAt(1, QColor(0, 0, 0, 120))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(grad))
        painter.drawRoundedRect(QRect(card.x(), card.bottom() - 40, card.width(), 40), 10, 10)
        name = index.data(Qt.ItemDataRole.DisplayRole) or ""
        painter.setPen(QColor("#FFFFFF"))
        font = painter.font()
        font.setPointSize(9)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(
            QRect(card.x() + 10, card.bottom() - 32, card.width() - 20, 24),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            painter.fontMetrics().elidedText(name, Qt.TextElideMode.ElideMiddle, card.width() - 20),
        )

        # rating stars top-left
        rating = index.data(RATING_ROLE) or 0
        if rating:
            painter.setPen(QColor(c["warning"]))
            font.setPointSize(10)
            painter.setFont(font)
            painter.drawText(
                QRect(card.x() + 10, card.y() + 8, 90, 20),
                Qt.AlignmentFlag.AlignLeft,
                "★" * int(rating),
            )

        # favorite heart top-right
        if index.data(FAVORITE_ROLE):
            painter.setPen(QColor(c["danger"]))
            font.setPointSize(12)
            painter.setFont(font)
            painter.drawText(
                QRect(card.right() - 32, card.y() + 6, 24, 22),
                Qt.AlignmentFlag.AlignCenter,
                "♥",
            )

        # color dot
        color = index.data(COLOR_ROLE) or "none"
        if color != "none":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(COLOR_HEX.get(color, c["accent"])))
            painter.drawEllipse(card.right() - 26, card.bottom() - 30, 14, 14)

        painter.restore()


class PhotoListView(QListView):
    scrolled = pyqtSignal()

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        super().scrollContentsBy(dx, dy)
        self.scrolled.emit()


class GridPage(QWidget):
    photo_activated = pyqtSignal(int)
    selection_changed = pyqtSignal(list)
    rating_changed = pyqtSignal(int)
    trashed = pyqtSignal(int)
    export_requested = pyqtSignal(list)
    dates_requested = pyqtSignal(list)
    tags_requested = pyqtSignal(list)
    rescan_requested = pyqtSignal()
    migrate_requested = pyqtSignal()

    def __init__(self, cat: catalog.Catalog, thumb_loader, parent=None):
        super().__init__(parent)
        self.cat = cat
        self.thumb_loader = thumb_loader
        self.filters = catalog.Filters()
        self.sort = "taken_at_desc"
        self._theme = "dark"
        self._build()
        self._shortcuts()
        self.thumb_loader.loaded.connect(ui_common.weak_slot(self, "_on_thumb_loaded"))

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.setSpacing(12)

        header = QHBoxLayout()
        title = QLabel(i18n.t("grid.title"))
        title.setObjectName("title")
        header.addWidget(title)
        header.addStretch()
        self.count_lbl = QLabel("")
        self.count_lbl.setObjectName("badge")
        header.addWidget(self.count_lbl)
        lay.addLayout(header)

        # filter bar
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText(i18n.t("common.search"))
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(180)
        self.search.textChanged.connect(self._on_filter_changed)
        bar.addWidget(self.search)

        self.rating_filter = QComboBox()
        self.rating_filter.addItem(i18n.t("grid.filter_rating"), None)
        self.rating_filter.addItem("1+", 1)
        self.rating_filter.addItem("2+", 2)
        self.rating_filter.addItem("3+", 3)
        self.rating_filter.addItem("4+", 4)
        self.rating_filter.addItem("5", 5)
        self.rating_filter.addItem(i18n.t("grid.filter_unrated"), 0)
        self.rating_filter.currentIndexChanged.connect(self._on_filter_changed)
        bar.addWidget(self.rating_filter)

        self.color_filter = QComboBox()
        self.color_filter.addItem(i18n.t("grid.filter_color"), None)
        for color in ("red", "yellow", "green", "blue", "purple"):
            self.color_filter.addItem(i18n.t(f"color.{color}"), color)
        self.color_filter.currentIndexChanged.connect(self._on_filter_changed)
        bar.addWidget(self.color_filter)

        self.fav_filter = QCheckBox(i18n.t("grid.filter_favorite"))
        self.fav_filter.toggled.connect(self._on_filter_changed)
        bar.addWidget(self.fav_filter)

        self.dup_filter = QCheckBox(i18n.t("grid.filter_duplicates"))
        self.dup_filter.toggled.connect(self._on_filter_changed)
        bar.addWidget(self.dup_filter)

        self.sort_combo = QComboBox()
        for key in ("taken_at_desc", "taken_at_asc", "name", "rating_desc", "size_desc", "added_desc"):
            self.sort_combo.addItem(i18n.t(f"grid.sort_{key}"), key)
        self.sort_combo.currentIndexChanged.connect(self._on_filter_changed)
        bar.addWidget(self.sort_combo)
        bar.addStretch()

        self.rescan_btn = QPushButton(i18n.t("grid.rescan"))
        self.rescan_btn.setObjectName("ghost")
        self.rescan_btn.clicked.connect(self.rescan_requested.emit)
        bar.addWidget(self.rescan_btn)
        lay.addLayout(bar)

        # batch bar
        batch = QFrame()
        batch.setStyleSheet("QFrame { background-color: #14141F; border-radius: 10px; }"
            " QLabel { color: #E8E8F0; }"
            " QPushButton#ghost { color: #E8E8F0; }")
        bl = QHBoxLayout(batch)
        bl.setContentsMargins(10, 6, 10, 6)
        bl.setSpacing(6)
        self.sel_lbl = QLabel(i18n.t("grid.selected", count=0))
        self.sel_lbl.setObjectName("muted")
        bl.addWidget(self.sel_lbl)
        for n in range(0, 6):
            b = QPushButton("0" if n == 0 else "★" * n)
            b.setFixedHeight(32)
            b.setToolTip(f"Noter {n}")
            b.clicked.connect(lambda _, r=n: self.apply_rating(r))
            bl.addWidget(b)
        self.fav_btn = QPushButton("♥")
        self.fav_btn.setToolTip("Basculer favori (F)")
        self.fav_btn.clicked.connect(self.toggle_favorite)
        bl.addWidget(self.fav_btn)
        self.tag_btn = QPushButton(i18n.t("grid.tag"))
        self.tag_btn.clicked.connect(lambda: self.tags_requested.emit(self.selected_photo_ids()))
        bl.addWidget(self.tag_btn)
        self.dates_btn = QPushButton(i18n.t("grid.dates"))
        self.dates_btn.clicked.connect(lambda: self.dates_requested.emit(self.selected_photo_ids()))
        bl.addWidget(self.dates_btn)
        self.trash_btn = QPushButton(i18n.t("grid.trash"))
        self.trash_btn.setObjectName("danger")
        self.trash_btn.clicked.connect(self.trash_selected)
        bl.addWidget(self.trash_btn)
        self.export_btn = QPushButton(i18n.t("grid.export"))
        self.export_btn.clicked.connect(lambda: self.export_requested.emit(self.selected_photo_ids()))
        bl.addWidget(self.export_btn)
        bl.addStretch()
        lay.addWidget(batch)

        # list view
        self.model = PhotoGridModel(self)
        self.delegate = PhotoGridDelegate(self)
        self.view = PhotoListView()
        self.view.setModel(self.model)
        self.view.setItemDelegate(self.delegate)
        self.view.setViewMode(QListView.ViewMode.IconMode)
        self.view.setResizeMode(QListView.ResizeMode.Adjust)
        self.view.setMovement(QListView.Movement.Static)
        self.view.setUniformItemSizes(True)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.view.setSpacing(6)
        self.view.setMouseTracking(True)
        self.view.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.view.doubleClicked.connect(self._on_double_click)
        self.view.selectionModel().selectionChanged.connect(self._on_selection)
        self.view.scrolled.connect(self._request_visible_thumbs)
        lay.addWidget(self.view, 1)

        self.empty = QLabel(i18n.t("grid.empty_hint"))
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setObjectName("muted")
        self.empty.setVisible(False)
        lay.addWidget(self.empty)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._request_visible_thumbs)

    def _shortcuts(self):
        for n in range(0, 6):
            QShortcut(QKeySequence(str(n)), self, activated=lambda r=n: self.apply_rating(r))
        QShortcut(QKeySequence("F"), self, activated=self.toggle_favorite)
        QShortcut(QKeySequence("P"), self, activated=lambda: self.apply_rating(5))
        QShortcut(QKeySequence("X"), self, activated=self.reject_selected)
        QShortcut(QKeySequence(Qt.Key.Key_Delete), self, activated=self.trash_selected)
        QShortcut(QKeySequence(Qt.Key.Key_Return), self, activated=self._open_current)
        QShortcut(QKeySequence(Qt.Key.Key_Enter), self, activated=self._open_current)
        QShortcut(QKeySequence("Ctrl+A"), self, activated=self.view.selectAll)
        QShortcut(QKeySequence("F5"), self, activated=self.rescan_requested.emit)

    # ── data ─────────────────────────────────────────────────────────────
    def set_theme(self, name: str) -> None:
        self._theme = name
        self.delegate.set_theme(name)

    def shutdown(self) -> None:
        """Stop pending timers before the widget is destroyed."""
        self._timer.stop()

    def reset(self) -> None:
        self._timer.stop()
        self.model.set_rows([])
        self.count_lbl.setText("")
        self.empty.setVisible(False)
        self.view.setVisible(True)

    def _on_filter_changed(self, *args) -> None:
        self.filters.search = self.search.text().strip() or None
        rating = self.rating_filter.currentData()
        self.filters.rating_min = None
        self.filters.rating = None
        self.filters.unrated = False
        if rating == 0:
            self.filters.unrated = True
        elif rating is not None:
            self.filters.rating_min = int(rating)
        self.filters.color = self.color_filter.currentData()
        self.filters.favorite = True if self.fav_filter.isChecked() else None
        self.filters.duplicates = self.dup_filter.isChecked()
        self.sort = self.sort_combo.currentData() or "taken_at_desc"
        self.refresh()

    def refresh(self, keep_ids: list[int] | None = None) -> None:
        if keep_ids is None:
            keep_ids = self.selected_photo_ids()
        current_id = self.current_photo_id()
        rows = self.cat.query(self.filters, sort=self.sort, limit=2000)
        self.model.set_rows(rows)
        self.count_lbl.setText(i18n.t("grid.count", count=len(rows)))
        self.empty.setVisible(not rows)
        self.view.setVisible(bool(rows))
        if current_id is not None:
            self._select_ids([current_id])
        elif keep_ids:
            self._select_ids(keep_ids)
        self._update_selection_ui()
        self._timer.start(30)

    def _select_ids(self, ids: list[int]) -> None:
        selection = self.view.selectionModel()
        selection.clearSelection()
        for pid in ids:
            idx = self.model.index_of_id(pid)
            if idx.isValid():
                selection.select(idx, selection.SelectionFlag.Select)
                self.view.setCurrentIndex(idx)
        if ids:
            idx = self.model.index_of_id(ids[-1])
            if idx.isValid():
                self.view.scrollTo(idx, QAbstractItemView.ScrollHint.EnsureVisible)

    def _request_visible_thumbs(self) -> None:
        if not self.model.rows:
            return
        viewport = self.view.viewport().rect()
        first = self.view.indexAt(QPoint(0, 0))
        last = self.view.indexAt(QPoint(viewport.width() - 1, viewport.height() - 1))
        start = first.row() if first.isValid() else 0
        end = last.row() if last.isValid() else min(len(self.model.rows) - 1, 60)
        for i in range(max(0, start - 12), min(len(self.model.rows), end + 13)):
            self._request_thumb(self.model.rows[i])

    def _request_thumb(self, row: catalog.PhotoRow) -> None:
        if row.id in self.model._thumbs:
            return
        path, exists = self.cat.thumb_path(row.id, catalog.THUMB_SIZE_GRID)
        self.thumb_loader.request(row.id, row.path, path, catalog.THUMB_SIZE_GRID)

    def _on_thumb_loaded(self, photo_id: int, image, size_px: int) -> None:
        self.model.set_thumbnail(photo_id, image)
        try:
            key = self.cat.thumb_key(photo_id, size_px)
            rel = f"{key[:2]}/{key}.webp"
            path = self.cat.thumbs_dir / rel
            if path.exists():
                self.cat.register_thumb(
                    photo_id, size_px, rel, key,
                    image.width(), image.height(), path.stat().st_size,
                )
        except Exception:
            pass

    # ── selection / actions ──────────────────────────────────────────────
    def selected_photo_ids(self) -> list[int]:
        ids = []
        for idx in self.view.selectionModel().selectedIndexes():
            pid = idx.data(ID_ROLE)
            if pid is not None:
                ids.append(int(pid))
        return ids

    def current_photo_id(self) -> int | None:
        idx = self.view.currentIndex()
        if idx.isValid():
            pid = idx.data(ID_ROLE)
            return int(pid) if pid is not None else None
        return None

    def _on_selection(self, *args) -> None:
        self._update_selection_ui()
        self.selection_changed.emit(self.selected_photo_ids())

    def _update_selection_ui(self) -> None:
        ids = self.selected_photo_ids()
        self.sel_lbl.setText(i18n.t("grid.selected", count=len(ids)))
        enabled = bool(ids)
        for widget in (self.fav_btn, self.tag_btn, self.dates_btn, self.trash_btn, self.export_btn):
            widget.setEnabled(enabled)

    def _on_double_click(self, index: QModelIndex) -> None:
        pid = index.data(ID_ROLE)
        if pid is not None:
            self.photo_activated.emit(int(pid))

    def _open_current(self) -> None:
        pid = self.current_photo_id()
        if pid is not None:
            self.photo_activated.emit(pid)

    def apply_rating(self, rating: int) -> None:
        ids = self.selected_photo_ids()
        if not ids:
            return
        session = self.cat.begin_session("rank")
        for pid in ids:
            if self.cat.set_rating(pid, rating, session_id=session):
                self.model.update_row(pid, rating=rating)
        self.cat.end_session(session)
        self.rating_changed.emit(len(ids))

    def toggle_favorite(self) -> None:
        ids = self.selected_photo_ids()
        if not ids:
            return
        session = self.cat.begin_session("edit")
        for pid in ids:
            row = self.model.row_by_id(pid)
            if row is None:
                continue
            new = not row.favorite
            if self.cat.set_favorite(pid, new, session_id=session):
                self.model.update_row(pid, favorite=new)
        self.cat.end_session(session)

    def reject_selected(self) -> None:
        ids = self.selected_photo_ids()
        if not ids:
            return
        session = self.cat.begin_session("cull")
        for pid in ids:
            self.cat.set_rating(pid, 0, session_id=session)
            self.cat.set_color(pid, "red", session_id=session)
            self.model.update_row(pid, rating=0, color="red")
        self.cat.end_session(session)

    def trash_selected(self) -> None:
        ids = self.selected_photo_ids()
        if not ids:
            return
        session = self.cat.begin_session("trash")
        count = 0
        for pid in ids:
            if self.cat.trash_photo(pid, session_id=session) is not None:
                count += 1
        self.cat.end_session(session)
        self.refresh(keep_ids=[])
        self.trashed.emit(count)

    def set_color(self, color: str) -> None:
        ids = self.selected_photo_ids()
        if not ids:
            return
        session = self.cat.begin_session("edit")
        for pid in ids:
            if self.cat.set_color(pid, color, session_id=session):
                self.model.update_row(pid, color=color)
        self.cat.end_session(session)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        width = self.view.viewport().width()
        cols = max(4, min(6, width // 190))
        cell = max(160, min(220, (width - 40) // cols - 12))
        self.delegate.set_cell(cell)
        self.view.setGridSize(QSize(cell + 12, cell + 54))
        self._timer.start(80)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._timer.start(50)
