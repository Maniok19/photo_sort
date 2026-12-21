"""Design tokens, light/dark stylesheets and SVG icons for photo_sort v2."""
from __future__ import annotations

from PyQt6.QtCore import QByteArray, QSize, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

DARK = {
    "bg": "#0B0B14",
    "bg2": "#14141F",
    "card": "#1A1A2E",
    "card_hover": "#22223A",
    "accent": "#7C5CFF",
    "accent_light": "#9D7FFF",
    "accent_dark": "#5A3FD6",
    "text": "#E8E8F0",
    "muted": "#A0A0B8",
    "danger": "#FF4D6D",
    "danger_dark": "#C73650",
    "success": "#4ADE80",
    "warning": "#FBBF24",
    "border": "#2A2A40",
    "selection": "#2B2450",
    "overlay": "rgba(11, 11, 20, 0.88)",
}

LIGHT = {
    "bg": "#F5F5FA",
    "bg2": "#ECECF5",
    "card": "#FFFFFF",
    "card_hover": "#F0EEFF",
    "accent": "#6D4AFF",
    "accent_light": "#8B6BFF",
    "accent_dark": "#4F2FD6",
    "text": "#1B1B2A",
    "muted": "#5A5A72",
    "danger": "#D92D4B",
    "danger_dark": "#B01F38",
    "success": "#15803D",
    "warning": "#B45309",
    "border": "#D6D6E6",
    "selection": "#E4DEFF",
    "overlay": "rgba(245, 245, 250, 0.92)",
}


def tokens(theme: str = "dark") -> dict[str, str]:
    return LIGHT if theme == "light" else DARK


def stylesheet(theme: str = "dark", font_size: int = 10) -> str:
    c = tokens(theme)
    base = max(8, int(font_size))
    small = max(7, base - 1)
    title = base + 8
    return f"""
* {{
    font-family: 'Inter', 'Segoe UI', 'SF Pro Display', 'Helvetica Neue', Arial;
    font-size: {base}pt;
}}
QMainWindow, QWidget {{
    background-color: {c['bg']};
    color: {c['text']};
}}
QLabel {{ background: transparent; }}
QLabel#title {{ font-size: {title}pt; font-weight: 800; }}
QLabel#subtitle {{ color: {c['muted']}; font-size: {base}pt; }}
QLabel#muted {{ color: {c['muted']}; font-size: {small}pt; }}
QLabel#badge {{
    background-color: {c['card']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    padding: 4px 8px;
    color: {c['muted']};
    font-size: {small}pt;
}}

QPushButton {{
    background-color: {c['card']};
    color: {c['text']};
    border: 1px solid {c['border']};
    border-radius: 10px;
    padding: 8px 14px;
    font-weight: 500;
}}
QPushButton:hover {{ background-color: {c['card_hover']}; border-color: {c['accent']}; }}
QPushButton:pressed {{ background-color: {c['accent_dark']}; color: #FFFFFF; }}
QPushButton:focus {{ border: 2px solid {c['accent_light']}; }}
QPushButton:disabled {{ color: {c['muted']}; border-color: {c['border']}; }}
QPushButton#primary {{
    background-color: {c['accent']};
    color: #FFFFFF;
    border: none;
    font-weight: 600;
}}
QPushButton#primary:hover {{ background-color: {c['accent_light']}; }}
QPushButton#danger {{
    background-color: {c['danger']};
    color: #FFFFFF;
    border: none;
    font-weight: 600;
}}
QPushButton#danger:hover {{ background-color: {c['danger_dark']}; }}
QPushButton#ghost {{
    background-color: transparent;
    border: 1px solid {c['border']};
}}
QPushButton#ghost:hover {{ background-color: {c['card']}; border-color: {c['accent']}; }}
QPushButton#nav {{
    text-align: left;
    padding: 10px 14px;
    border: none;
    background-color: transparent;
    border-radius: 10px;
}}
QPushButton#nav:hover {{ background-color: {c['card']}; }}
QPushButton#nav:checked {{
    background-color: {c['accent']};
    color: #FFFFFF;
    font-weight: 700;
}}

QLineEdit, QComboBox, QSpinBox, QDateTimeEdit, QPlainTextEdit {{
    background-color: {c['card']};
    color: {c['text']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    padding: 6px 10px;
    selection-background-color: {c['accent']};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDateTimeEdit:focus {{
    border: 2px solid {c['accent_light']};
}}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background-color: {c['card']};
    color: {c['text']};
    selection-background-color: {c['accent']};
    border: 1px solid {c['border']};
}}

QProgressBar {{
    background-color: {c['card']};
    border: none;
    border-radius: 4px;
    max-height: 8px;
}}
QProgressBar::chunk {{ background-color: {c['accent']}; border-radius: 4px; }}

QListView, QListWidget, QTableWidget, QTreeView {{
    background-color: {c['bg']};
    color: {c['text']};
    border: 1px solid {c['border']};
    border-radius: 10px;
    outline: none;
}}
QListView::item, QListWidget::item {{ border-radius: 10px; }}
QListView::item:selected, QListWidget::item:selected {{
    background-color: {c['selection']};
    border: 1px solid {c['accent']};
}}
QHeaderView::section {{
    background-color: {c['bg2']};
    color: {c['muted']};
    border: none;
    padding: 6px;
}}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{
    background: {c['border']};
    border-radius: 5px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{ background: {c['accent']}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{
    background: {c['border']};
    border-radius: 5px;
    min-width: 30px;
}}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}

QToolTip {{
    background-color: {c['card']};
    color: {c['text']};
    border: 1px solid {c['border']};
    padding: 4px 6px;
}}
QDialog {{ background-color: {c['bg']}; }}
QMenu {{ background-color: {c['card']}; color: {c['text']}; border: 1px solid {c['border']}; }}
QMenu::item:selected {{ background-color: {c['accent']}; }}
QStatusBar {{ background-color: {c['bg2']}; color: {c['muted']}; }}
"""


_ICONS: dict[str, str] = {
    "home": "M3 11l9-8 9 8v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
    "grid": "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
    "copy": "M8 8h12v12H8zM4 4h12v2H6v10H4z",
    "star": "M12 2l3 6.5 7 .9-5 4.8 1.2 7L12 17.8 5.8 21.2 7 14.2 2 9.4l7-.9z",
    "trash": "M4 6h16M9 6V4h6v2M6 6l1 14h10l1-14M10 10v7M14 10v7",
    "settings": "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM4 12l-2-1 2-3 2 1a8 8 0 0 1 2-1V5h4v3a8 8 0 0 1 2 1l2-1 2 3-2 1a8 8 0 0 1 0 2l2 1-2 3-2-1a8 8 0 0 1-2 1v3h-4v-3a8 8 0 0 1-2-1l-2 1-2-3 2-1a8 8 0 0 1 0-2z",
    "help": "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zM9.5 9a2.5 2.5 0 1 1 4 2c-.9.6-1.5 1.2-1.5 2.5M12 17h.01",
    "sun": "M12 4V2M12 22v-2M4 12H2M22 12h-2M5.6 5.6L4.2 4.2M19.8 19.8l-1.4-1.4M5.6 18.4l-1.4 1.4M19.8 4.2l-1.4 1.4M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z",
    "moon": "M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5z",
    "folder": "M3 6a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
    "search": "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4",
    "filter": "M3 5h18l-7 8v5l-4 2v-7z",
    "heart": "M12 20s-7-4.4-7-9.5A3.9 3.9 0 0 1 12 7a3.9 3.9 0 0 1 7 3.5C19 15.6 12 20 12 20z",
    "zoom": "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4M8 11h6M11 8v6",
    "compare": "M4 5h7v14H4zM13 5h7v14h-7z",
    "export": "M12 3v12M7 10l5 5 5-5M4 20h16",
    "wand": "M4 20l10-10M13 5l1 3 3 1-3 1-1 3-1-3-3-1 3-1zM18 14l.7 1.8L20.5 17l-1.8.7L18 19.5l-.7-1.8L15.5 17l1.8-.7z",
    "check": "M5 12l5 5L20 6",
    "x": "M6 6l12 12M18 6L6 18",
    "chevron_left": "M15 5l-7 7 7 7",
    "chevron_right": "M9 5l7 7-7 7",
    "plus": "M12 5v14M5 12h14",
    "calendar": "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4",
    "tag": "M3 12l9-9h7v7l-9 9zM16 8h.01",
}


def icon(name: str, color: str = "#E8E8F0", size: int = 20) -> QIcon:
    path = _ICONS.get(name)
    if not path:
        return QIcon()
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="2" '
        f'stroke-linecap="round" stroke-linejoin="round"><path d="{path}"/></svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return QIcon(pixmap)
