"""SQLite catalog and thumbnail cache for photo_sort v2 (no Qt)."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Sequence

from PIL import Image, ImageOps, ExifTags

import core
import sidecar

THUMB_VERSION = 1
THUMB_SIZE_GRID = 256
THUMB_SIZE_LARGE = 512
THUMB_BUDGET_BYTES = 512 * 1024 * 1024

SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS photos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL UNIQUE,
    folder TEXT NOT NULL,
    name TEXT NOT NULL,
    ext TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    inode INTEGER,
    device INTEGER,
    width INTEGER,
    height INTEGER,
    taken_at TEXT,
    date_source TEXT DEFAULT 'mtime',
    camera_make TEXT,
    camera_model TEXT,
    lens TEXT,
    iso INTEGER,
    aperture REAL,
    shutter TEXT,
    focal_mm REAL,
    gps_lat REAL,
    gps_lon REAL,
    phash TEXT,
    state TEXT NOT NULL DEFAULT 'active',
    missing_since TEXT,
    last_scan_id INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_photos_folder_taken
    ON photos(folder, taken_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_photos_state_taken
    ON photos(state, taken_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_photos_name_nocase
    ON photos(name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_photos_inode
    ON photos(device, inode, size_bytes) WHERE inode IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_photos_phash
    ON photos(phash) WHERE phash IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_photos_missing
    ON photos(missing_since) WHERE state = 'missing';

CREATE TABLE IF NOT EXISTS notes (
    photo_id INTEGER PRIMARY KEY REFERENCES photos(id) ON DELETE CASCADE,
    rating INTEGER NOT NULL DEFAULT 0,
    color_label TEXT NOT NULL DEFAULT 'none',
    favorite INTEGER NOT NULL DEFAULT 0,
    comment TEXT,
    updated_at TEXT,
    sidecar_dirty INTEGER NOT NULL DEFAULT 0,
    sidecar_mtime_ns INTEGER,
    sidecar_size INTEGER,
    sidecar_status TEXT NOT NULL DEFAULT 'absent'
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS idx_notes_rating
    ON notes(rating) WHERE rating > 0;
CREATE INDEX IF NOT EXISTS idx_notes_dirty
    ON notes(photo_id) WHERE sidecar_dirty = 1;

CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS photo_tags (
    photo_id INTEGER NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    added_at TEXT NOT NULL,
    PRIMARY KEY (photo_id, tag_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS idx_photo_tags_tag
    ON photo_tags(tag_id, photo_id);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'open',
    started_at TEXT NOT NULL,
    ended_at TEXT,
    payload TEXT
);
CREATE INDEX IF NOT EXISTS idx_sessions_kind
    ON sessions(kind, started_at DESC);

CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    action TEXT NOT NULL,
    session_id INTEGER REFERENCES sessions(id) ON DELETE SET NULL,
    photo_id INTEGER REFERENCES photos(id) ON DELETE SET NULL,
    old_path TEXT,
    new_path TEXT,
    payload TEXT,
    undone_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_history_ts ON history(ts DESC);
CREATE INDEX IF NOT EXISTS idx_history_photo ON history(photo_id, ts DESC);
CREATE INDEX IF NOT EXISTS idx_history_session ON history(session_id);

CREATE TABLE IF NOT EXISTS trash (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    photo_id INTEGER REFERENCES photos(id) ON DELETE SET NULL,
    original_path TEXT NOT NULL,
    trash_path TEXT NOT NULL,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    deleted_at TEXT NOT NULL,
    restored_at TEXT,
    purged_at TEXT,
    session_id INTEGER REFERENCES sessions(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_trash_photo ON trash(photo_id);
CREATE INDEX IF NOT EXISTS idx_trash_deleted ON trash(deleted_at DESC);

CREATE TABLE IF NOT EXISTS thumbnails (
    photo_id INTEGER NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
    size_px INTEGER NOT NULL,
    key TEXT NOT NULL UNIQUE,
    rel_path TEXT NOT NULL,
    format TEXT NOT NULL DEFAULT 'webp',
    width INTEGER,
    height INTEGER,
    bytes INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    last_used_at TEXT NOT NULL,
    hits INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (photo_id, size_px)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS idx_thumbs_lru ON thumbnails(last_used_at);
"""

MIGRATIONS: list[tuple[int, str]] = [(1, SCHEMA_V1)]


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _cache_root() -> Path:
    env = os.environ.get("PHOTO_SORT_CACHE_DIR")
    return Path(env) if env else Path.home() / ".cache" / "photo_sort"


@dataclass
class PhotoRow:
    id: int
    path: Path
    folder: str
    name: str
    ext: str
    size_bytes: int
    mtime_ns: int
    width: int
    height: int
    taken_at: str | None
    date_source: str | None
    camera_make: str | None
    camera_model: str | None
    lens: str | None
    iso: int | None
    aperture: float | None
    shutter: str | None
    focal_mm: float | None
    gps_lat: float | None
    gps_lon: float | None
    phash: str | None
    state: str
    rating: int
    color: str
    favorite: bool
    tags: list[str]
    sidecar_status: str


@dataclass
class Filters:
    folder: str | None = None
    rating_min: int | None = None
    rating: int | None = None
    color: str | None = None
    favorite: bool | None = None
    unrated: bool = False
    format: str | None = None
    tags: list[str] = field(default_factory=list)
    date_from: str | None = None
    date_to: str | None = None
    search: str | None = None
    include_missing: bool = False
    duplicates: bool = False


@dataclass
class ScanStats:
    added: int = 0
    updated: int = 0
    moved: int = 0
    missing: int = 0
    total: int = 0
    errors: int = 0


@dataclass
class UndoResult:
    undone: int = 0
    errors: int = 0


def _exif_float(value) -> float | None:
    try:
        if isinstance(value, tuple) and len(value) == 2 and value[1]:
            return float(value[0]) / float(value[1])
        return float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _exif_int(value) -> int | None:
    try:
        if isinstance(value, (tuple, list)):
            value = value[0]
        return int(value)
    except (TypeError, ValueError):
        return None


def _exif_str(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip("\x00").strip()
    return text or None


def read_photo_meta(path: Path) -> dict[str, Any]:
    """Read dimensions, dates and EXIF fields with Pillow."""
    meta: dict[str, Any] = {
        "width": None, "height": None, "taken_at": None,
        "date_source": "mtime", "camera_make": None, "camera_model": None,
        "lens": None, "iso": None, "aperture": None, "shutter": None,
        "focal_mm": None, "gps_lat": None, "gps_lon": None,
    }
    exif_dates: list[datetime] = []
    try:
        with Image.open(path) as img:
            meta["width"], meta["height"] = img.size
            exif = img.getexif()
            if exif:
                sources = [exif]
                try:
                    sources.append(exif.get_ifd(ExifTags.IFD.Exif))
                except Exception:
                    pass
                for source in sources:
                    for tag_id, value in source.items():
                        name = ExifTags.TAGS.get(tag_id, tag_id)
                        if name in ("DateTimeOriginal", "DateTimeDigitized",
                                    "DateTime"):
                            dt = core._parse_exif_date(value)
                            if dt:
                                exif_dates.append(dt)
                        elif name == "Make":
                            meta["camera_make"] = _exif_str(value)
                        elif name == "Model":
                            meta["camera_model"] = _exif_str(value)
                        elif name == "LensModel":
                            meta["lens"] = _exif_str(value)
                        elif name == "ISOSpeedRatings":
                            meta["iso"] = _exif_int(value)
                        elif name == "FNumber":
                            meta["aperture"] = _exif_float(value)
                        elif name == "ExposureTime":
                            val = _exif_float(value)
                            if val:
                                meta["shutter"] = (
                                    f"1/{round(1 / val)}" if val < 1
                                    else f"{val:g}s"
                                )
                        elif name == "FocalLength":
                            meta["focal_mm"] = _exif_float(value)
                try:
                    gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
                    if gps:
                        lat = _gps_decimal(gps.get(2), gps.get(1))
                        lon = _gps_decimal(gps.get(4), gps.get(3))
                        meta["gps_lat"], meta["gps_lon"] = lat, lon
                except Exception:
                    pass
    except Exception:
        pass
    try:
        st = path.stat()
        mtime = datetime.fromtimestamp(st.st_mtime)
    except OSError:
        mtime = datetime.now()
    if exif_dates:
        dt = min(exif_dates)
        meta["taken_at"] = dt.strftime("%Y-%m-%d %H:%M:%S")
        meta["date_source"] = "exif"
    else:
        meta["taken_at"] = mtime.strftime("%Y-%m-%d %H:%M:%S")
        meta["date_source"] = "mtime"
    return meta


def _gps_decimal(coord, ref) -> float | None:
    if not coord:
        return None
    try:
        d, m, s = (float(x) for x in coord)
        value = d + m / 60 + s / 3600
        if ref in ("S", "W"):
            value = -value
        return value
    except (TypeError, ValueError):
        return None


class Catalog:
    def __init__(
        self,
        db_path: Path | str | None = None,
        thumbs_dir: Path | str | None = None,
        trash_dir: Path | str | None = None,
    ):
        root = _cache_root()
        self.db_path = Path(db_path) if db_path else root / "catalog.sqlite3"
        self.thumbs_dir = (
            Path(thumbs_dir) if thumbs_dir else root / "thumbs"
        )
        self.trash_dir = (
            Path(trash_dir) if trash_dir else root / "trash"
        )
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.thumbs_dir.mkdir(parents=True, exist_ok=True)
        self.trash_dir.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            str(self.db_path), isolation_level=None
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA synchronous = NORMAL")
        self._conn.execute("PRAGMA busy_timeout = 5000")
        self._conn.execute("PRAGMA temp_store = MEMORY")
        self._migrate()

    # ── lifecycle ────────────────────────────────────────────────────────
    def _migrate(self) -> None:
        version = self._conn.execute("PRAGMA user_version").fetchone()[0]
        for target, sql in MIGRATIONS:
            if target <= version:
                continue
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                for statement in _split_sql(sql):
                    self._conn.execute(statement)
                self._conn.execute(f"PRAGMA user_version = {target}")
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def close(self) -> None:
        try:
            self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error:
            pass
        self._conn.close()

    # ── scan ─────────────────────────────────────────────────────────────
    def scan(
        self,
        root,
        progress=None,
        should_cancel=None,
    ) -> ScanStats:
        root = Path(root).resolve()
        stats = ScanStats()
        seen: dict[str, os.stat_result] = {}
        for path in _walk_photos(root):
            if should_cancel and should_cancel():
                return stats
            try:
                seen[str(path)] = path.stat()
            except OSError:
                stats.errors += 1
        stats.total = len(seen)
        rows = {
            row["path"]: dict(row)
            for row in self._conn.execute(
                "SELECT id, path, size_bytes, mtime_ns, inode, device, state "
                "FROM photos"
            )
        }
        inode_index = {
            (r["device"], r["inode"], r["size_bytes"]): r
            for r in rows.values()
            if r["inode"] is not None
        }
        seen_paths = set(seen)
        moved_sources: set[str] = set()
        total = len(seen)
        for i, (path_str, st) in enumerate(seen.items()):
            if should_cancel and should_cancel():
                return stats
            if progress:
                progress(i + 1, total)
            path = Path(path_str)
            row = rows.get(path_str)
            if row and row["size_bytes"] == st.st_size and row["mtime_ns"] == st.st_mtime_ns and (
                row["inode"] is None or row["inode"] == st.st_ino
            ):
                if row["state"] != "active":
                    self._set_state(row["id"], "active")
                continue
            if row is None:
                moved = inode_index.get((st.st_dev, st.st_ino, st.st_size))
                if moved and moved["path"] not in seen_paths and moved["path"] not in moved_sources:
                    self._move_row(moved["id"], path, st)
                    moved_sources.add(moved["path"])
                    stats.moved += 1
                    self._sync_sidecar(moved["id"], path)
                    continue
                self._insert_photo(path, st)
                stats.added += 1
            else:
                self._update_photo(row["id"], path, st)
                stats.updated += 1
                self._sync_sidecar(row["id"], path)
        if not (should_cancel and should_cancel()):
            for path_str, row in rows.items():
                if path_str not in seen_paths and path_str not in moved_sources and row["state"] == "active":
                    self._set_state(row["id"], "missing")
                    stats.missing += 1
        self._conn.execute("ANALYZE")
        return stats

    def _insert_photo(self, path: Path, st: os.stat_result) -> int:
        meta = read_photo_meta(path)
        now = _now()
        cur = self._conn.execute("BEGIN IMMEDIATE")
        try:
            cur = self._conn.execute(
                "INSERT INTO photos(path, folder, name, ext, size_bytes, mtime_ns, "
                "inode, device, width, height, taken_at, date_source, camera_make, "
                "camera_model, lens, iso, aperture, shutter, focal_mm, gps_lat, "
                "gps_lon, state, created_at, updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    str(path), str(path.parent), path.name, path.suffix.lower(),
                    st.st_size, st.st_mtime_ns, st.st_ino, st.st_dev,
                    meta["width"], meta["height"], meta["taken_at"],
                    meta["date_source"], meta["camera_make"],
                    meta["camera_model"], meta["lens"], meta["iso"],
                    meta["aperture"], meta["shutter"], meta["focal_mm"],
                    meta["gps_lat"], meta["gps_lon"], "active", now, now,
                ),
            )
            photo_id = cur.lastrowid
            self._conn.execute(
                "INSERT INTO notes(photo_id, updated_at) VALUES(?, ?)",
                (photo_id, now),
            )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        self._sync_sidecar(photo_id, path)
        return photo_id

    def _update_photo(self, photo_id: int, path: Path, st: os.stat_result) -> None:
        meta = read_photo_meta(path)
        self._conn.execute(
            "UPDATE photos SET size_bytes=?, mtime_ns=?, inode=?, device=?, "
            "width=?, height=?, taken_at=?, date_source=?, camera_make=?, "
            "camera_model=?, lens=?, iso=?, aperture=?, shutter=?, focal_mm=?, "
            "gps_lat=?, gps_lon=?, state='active', missing_since=NULL, "
            "updated_at=? WHERE id=?",
            (
                st.st_size, st.st_mtime_ns, st.st_ino, st.st_dev,
                meta["width"], meta["height"], meta["taken_at"],
                meta["date_source"], meta["camera_make"], meta["camera_model"],
                meta["lens"], meta["iso"], meta["aperture"], meta["shutter"],
                meta["focal_mm"], meta["gps_lat"], meta["gps_lon"], _now(),
                photo_id,
            ),
        )

    def _move_row(self, photo_id: int, path: Path, st: os.stat_result) -> None:
        self._conn.execute(
            "UPDATE photos SET path=?, folder=?, name=?, ext=?, size_bytes=?, "
            "mtime_ns=?, inode=?, device=?, state='active', updated_at=? "
            "WHERE id=?",
            (
                str(path), str(path.parent), path.name, path.suffix.lower(),
                st.st_size, st.st_mtime_ns, st.st_ino, st.st_dev, _now(),
                photo_id,
            ),
        )

    def _set_state(self, photo_id: int, state: str) -> None:
        self._conn.execute(
            "UPDATE photos SET state=?, missing_since=?, updated_at=? WHERE id=?",
            (state, _now() if state == "missing" else None, _now(), photo_id),
        )

    def _sync_sidecar(self, photo_id: int, path: Path) -> None:
        sc, status = sidecar.read_sidecar(path)
        now = _now()
        if status == sidecar.SidecarStatus.OK and sc is not None:
            self._conn.execute(
                "UPDATE notes SET rating=?, color_label=?, favorite=?, "
                "sidecar_status=?, sidecar_dirty=0, updated_at=? WHERE photo_id=?",
                (sc.rating, sc.color, int(sc.favorite), status.value, now, photo_id),
            )
            if sc.tags:
                self.set_tags(photo_id, sc.tags, write_sidecar=False)
            if sc.date:
                self._conn.execute(
                    "UPDATE photos SET taken_at=?, date_source=? WHERE id=?",
                    (sc.date.replace("T", " "), sc.date_source or "manual", photo_id),
                )
        else:
            self._conn.execute(
                "UPDATE notes SET sidecar_status=? WHERE photo_id=?",
                (status.value, photo_id),
            )

    # ── queries ──────────────────────────────────────────────────────────
    def _where(self, filters: Filters | None) -> tuple[str, list[Any]]:
        filters = filters or Filters()
        clauses = ["p.state = 'active'" if not filters.include_missing else "1=1"]
        params: list[Any] = []
        if filters.folder:
            clauses.append("p.folder = ?")
            params.append(str(Path(filters.folder).resolve()))
        if filters.rating_min is not None:
            clauses.append("n.rating >= ?")
            params.append(int(filters.rating_min))
        if filters.rating is not None:
            clauses.append("n.rating = ?")
            params.append(int(filters.rating))
        if filters.color:
            clauses.append("n.color_label = ?")
            params.append(filters.color)
        if filters.favorite:
            clauses.append("n.favorite = 1")
        if filters.unrated:
            clauses.append("n.rating = 0")
        if filters.format:
            clauses.append("p.ext = ?")
            params.append(filters.format.lower())
        if filters.date_from:
            clauses.append("p.taken_at >= ?")
            params.append(filters.date_from)
        if filters.date_to:
            clauses.append("p.taken_at <= ?")
            params.append(filters.date_to)
        if filters.search:
            clauses.append("p.name LIKE ? COLLATE NOCASE")
            params.append(f"%{filters.search}%")
        if filters.tags:
            placeholders = ",".join("?" for _ in filters.tags)
            clauses.append(
                "p.id IN (SELECT pt.photo_id FROM photo_tags pt "
                "JOIN tags t ON t.id = pt.tag_id "
                f"WHERE t.name IN ({placeholders}))"
            )
            params.extend(filters.tags)
        if filters.duplicates:
            clauses.append(
                "p.phash IS NOT NULL AND p.phash IN ("
                "SELECT phash FROM photos WHERE state='active' AND phash IS NOT NULL "
                "GROUP BY phash HAVING COUNT(*) > 1)"
            )
        return " AND ".join(clauses), params

    def query(
        self,
        filters: Filters | None = None,
        sort: str = "taken_at_desc",
        limit: int = 500,
        after: tuple[str, int] | None = None,
    ) -> list[PhotoRow]:
        where, params = self._where(filters)
        order = {
            "taken_at_desc": "p.taken_at DESC, p.id DESC",
            "taken_at_asc": "p.taken_at ASC, p.id ASC",
            "name": "p.name COLLATE NOCASE ASC, p.id ASC",
            "rating_desc": "n.rating DESC, p.taken_at DESC, p.id DESC",
            "size_desc": "p.size_bytes DESC, p.id DESC",
            "added_desc": "p.id DESC",
        }.get(sort, "p.taken_at DESC, p.id DESC")
        extra = ""
        if after and sort == "taken_at_desc":
            extra = " AND (p.taken_at, p.id) < (?, ?)"
            params = params + [after[0], after[1]]
        sql = (
            "SELECT p.*, n.rating, n.color_label, n.favorite, n.sidecar_status, "
            "(SELECT group_concat(t.name, ',') FROM photo_tags pt "
            " JOIN tags t ON t.id = pt.tag_id WHERE pt.photo_id = p.id) AS tags_csv "
            "FROM photos p JOIN notes n ON n.photo_id = p.id "
            f"WHERE {where}{extra} ORDER BY {order} LIMIT ?"
        )
        params.append(int(limit))
        rows = self._conn.execute(sql, params).fetchall()
        return [self._row_to_photo(r) for r in rows]

    def count(self, filters: Filters | None = None) -> int:
        where, params = self._where(filters)
        row = self._conn.execute(
            "SELECT COUNT(*) FROM photos p JOIN notes n ON n.photo_id = p.id "
            f"WHERE {where}",
            params,
        ).fetchone()
        return int(row[0])

    def _row_to_photo(self, row: sqlite3.Row) -> PhotoRow:
        tags = [t for t in (row["tags_csv"] or "").split(",") if t]
        return PhotoRow(
            id=row["id"], path=Path(row["path"]), folder=row["folder"],
            name=row["name"], ext=row["ext"], size_bytes=row["size_bytes"],
            mtime_ns=row["mtime_ns"], width=row["width"] or 0,
            height=row["height"] or 0, taken_at=row["taken_at"],
            date_source=row["date_source"], camera_make=row["camera_make"],
            camera_model=row["camera_model"], lens=row["lens"],
            iso=row["iso"], aperture=row["aperture"], shutter=row["shutter"],
            focal_mm=row["focal_mm"], gps_lat=row["gps_lat"],
            gps_lon=row["gps_lon"], phash=row["phash"], state=row["state"],
            rating=row["rating"], color=row["color_label"],
            favorite=bool(row["favorite"]), tags=tags,
            sidecar_status=row["sidecar_status"],
        )

    def get_photo(self, photo_id: int) -> PhotoRow | None:
        # direct lookup
        row = self._conn.execute(
            "SELECT p.*, n.rating, n.color_label, n.favorite, n.sidecar_status, "
            "(SELECT group_concat(t.name, ',') FROM photo_tags pt "
            " JOIN tags t ON t.id = pt.tag_id WHERE pt.photo_id = p.id) AS tags_csv "
            "FROM photos p JOIN notes n ON n.photo_id = p.id WHERE p.id = ?",
            (photo_id,),
        ).fetchone()
        return self._row_to_photo(row) if row else None

    def id_for_path(self, path) -> int | None:
        row = self._conn.execute(
            "SELECT id FROM photos WHERE path = ?", (str(Path(path).resolve()),)
        ).fetchone()
        return int(row["id"]) if row else None

    def legacy_rating_paths(self) -> list[Path]:
        """Return active photos whose filename still carries a ``$`` rating."""
        rows = self._conn.execute(
            "SELECT path FROM photos WHERE state = 'active' AND name LIKE '$%'"
        ).fetchall()
        result = []
        for row in rows:
            path = Path(row["path"])
            if core.get_rating(path) > 0:
                result.append(path)
        return result

    # ── notes / sidecar writes ───────────────────────────────────────────
    def _photo_path(self, photo_id: int) -> Path | None:
        row = self._conn.execute(
            "SELECT path FROM photos WHERE id = ?", (photo_id,)
        ).fetchone()
        return Path(row["path"]) if row else None

    def _mutate_sidecar(self, photo_id: int, mutate) -> bool:
        path = self._photo_path(photo_id)
        if path is None:
            return False
        sc, status = sidecar.read_sidecar(path)
        if status in (sidecar.SidecarStatus.CORRUPT, sidecar.SidecarStatus.UNSUPPORTED):
            return False
        if sc is None:
            sc = sidecar.Sidecar()
        mutate(sc)
        sidecar.write_sidecar(path, sc, fsync=True)
        self._conn.execute(
            "UPDATE notes SET sidecar_status='ok', sidecar_dirty=0, "
            "sidecar_mtime_ns=?, sidecar_size=?, updated_at=? WHERE photo_id=?",
            (
                sidecar.sidecar_path(path).stat().st_mtime_ns,
                sidecar.sidecar_path(path).stat().st_size,
                _now(), photo_id,
            ),
        )
        return True

    def set_rating(self, photo_id: int, rating: int, session_id: int | None = None) -> bool:
        rating = max(0, min(5, int(rating)))
        old = self._conn.execute(
            "SELECT rating FROM notes WHERE photo_id = ?", (photo_id,)
        ).fetchone()
        old_rating = old["rating"] if old else 0
        if not self._mutate_sidecar(photo_id, lambda sc: setattr(sc, "rating", rating)):
            return False
        self._conn.execute(
            "UPDATE notes SET rating=?, updated_at=? WHERE photo_id=?",
            (rating, _now(), photo_id),
        )
        self.record_history(
            "rating", photo_id, session_id=session_id,
            payload={"old": old_rating, "new": rating},
        )
        return True

    def set_color(self, photo_id: int, color: str, session_id: int | None = None) -> bool:
        if color not in sidecar.COLORS:
            raise ValueError(color)
        old = self._conn.execute(
            "SELECT color_label FROM notes WHERE photo_id = ?", (photo_id,)
        ).fetchone()
        old_color = old["color_label"] if old else "none"
        if not self._mutate_sidecar(photo_id, lambda sc: setattr(sc, "color", color)):
            return False
        self._conn.execute(
            "UPDATE notes SET color_label=?, updated_at=? WHERE photo_id=?",
            (color, _now(), photo_id),
        )
        self.record_history(
            "color", photo_id, session_id=session_id,
            payload={"old": old_color, "new": color},
        )
        return True

    def set_favorite(self, photo_id: int, favorite: bool, session_id: int | None = None) -> bool:
        old = self._conn.execute(
            "SELECT favorite FROM notes WHERE photo_id = ?", (photo_id,)
        ).fetchone()
        old_fav = bool(old["favorite"]) if old else False
        if not self._mutate_sidecar(photo_id, lambda sc: setattr(sc, "favorite", bool(favorite))):
            return False
        self._conn.execute(
            "UPDATE notes SET favorite=?, updated_at=? WHERE photo_id=?",
            (int(bool(favorite)), _now(), photo_id),
        )
        self.record_history(
            "favorite", photo_id, session_id=session_id,
            payload={"old": old_fav, "new": bool(favorite)},
        )
        return True

    def set_tags(self, photo_id: int, tags: Sequence[str], *, write_sidecar: bool = True, session_id: int | None = None) -> bool:
        clean = list(dict.fromkeys(t.strip() for t in tags if t.strip()))
        old = [
            r["name"] for r in self._conn.execute(
                "SELECT t.name FROM photo_tags pt JOIN tags t ON t.id=pt.tag_id "
                "WHERE pt.photo_id=?", (photo_id,)
            )
        ]
        if write_sidecar:
            if not self._mutate_sidecar(photo_id, lambda sc: setattr(sc, "tags", clean)):
                return False
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            self._conn.execute("DELETE FROM photo_tags WHERE photo_id=?", (photo_id,))
            for name in clean:
                self._conn.execute(
                    "INSERT OR IGNORE INTO tags(name, created_at) VALUES(?, ?)",
                    (name, _now()),
                )
                tag_id = self._conn.execute(
                    "SELECT id FROM tags WHERE name = ? COLLATE NOCASE", (name,)
                ).fetchone()["id"]
                self._conn.execute(
                    "INSERT OR IGNORE INTO photo_tags(photo_id, tag_id, added_at) "
                    "VALUES(?, ?, ?)", (photo_id, tag_id, _now())
                )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        if write_sidecar:
            self.record_history(
                "tags", photo_id, session_id=session_id,
                payload={"old": old, "new": clean},
            )
        return True

    def add_tag(self, photo_id: int, name: str) -> bool:
        photo = self.get_photo(photo_id)
        if photo is None:
            return False
        return self.set_tags(photo_id, photo.tags + [name])

    def list_tags(self) -> list[tuple[str, int]]:
        rows = self._conn.execute(
            "SELECT t.name, COUNT(pt.photo_id) AS n FROM tags t "
            "LEFT JOIN photo_tags pt ON pt.tag_id=t.id "
            "GROUP BY t.id ORDER BY t.name COLLATE NOCASE"
        ).fetchall()
        return [(r["name"], r["n"]) for r in rows]

    def set_date(self, photo_id: int, date: str | None, source: str = "manual", session_id: int | None = None) -> bool:
        path = self._photo_path(photo_id)
        if path is None:
            return False
        old = self._conn.execute(
            "SELECT taken_at, date_source FROM photos WHERE id=?", (photo_id,)
        ).fetchone()
        old_sc, _ = sidecar.read_sidecar(path)
        old_date = old_sc.date if old_sc else None
        old_date_source = old_sc.date_source if old_sc else None
        if not self._mutate_sidecar(
            photo_id,
            lambda sc: (
                setattr(sc, "date", date),
                setattr(sc, "date_source", source if date else None),
            ),
        ):
            return False
        taken = date.replace("T", " ") if date else old["taken_at"]
        self._conn.execute(
            "UPDATE photos SET taken_at=?, date_source=? WHERE id=?",
            (taken, source if date else old["date_source"], photo_id),
        )
        self.record_history(
            "date", photo_id, session_id=session_id,
            payload={
                "old_taken_at": old["taken_at"],
                "old_taken_source": old["date_source"],
                "old_date": old_date,
                "old_date_source": old_date_source,
                "new": taken,
            },
        )
        return True

    # ── sessions / history / undo ────────────────────────────────────────
    def begin_session(self, kind: str, payload: dict | None = None) -> int:
        cur = self._conn.execute(
            "INSERT INTO sessions(kind, state, started_at, payload) VALUES(?, 'open', ?, ?)",
            (kind, _now(), json.dumps(payload or {}, ensure_ascii=False)),
        )
        return int(cur.lastrowid)

    def end_session(self, session_id: int, state: str = "done") -> None:
        self._conn.execute(
            "UPDATE sessions SET state=?, ended_at=? WHERE id=?",
            (state, _now(), session_id),
        )

    def record_history(
        self, action: str, photo_id: int | None = None, *,
        session_id: int | None = None, old_path: str | None = None,
        new_path: str | None = None, payload: dict | None = None,
    ) -> int:
        cur = self._conn.execute(
            "INSERT INTO history(ts, action, session_id, photo_id, old_path, "
            "new_path, payload) VALUES(?, ?, ?, ?, ?, ?, ?)",
            (
                _now(), action, session_id, photo_id, old_path, new_path,
                json.dumps(payload or {}, ensure_ascii=False),
            ),
        )
        return int(cur.lastrowid)

    def history(self, limit: int = 100, photo_id: int | None = None, session_id: int | None = None) -> list[dict]:
        clauses = ["1=1"]
        params: list[Any] = []
        if photo_id is not None:
            clauses.append("photo_id = ?")
            params.append(photo_id)
        if session_id is not None:
            clauses.append("session_id = ?")
            params.append(session_id)
        params.append(limit)
        rows = self._conn.execute(
            f"SELECT * FROM history WHERE {' AND '.join(clauses)} "
            "ORDER BY id DESC LIMIT ?", params
        ).fetchall()
        return [dict(r) for r in rows]

    def undo_last(self, session_id: int | None = None) -> UndoResult:
        if session_id is None:
            row = self._conn.execute(
                "SELECT session_id FROM history WHERE undone_at IS NULL "
                "AND session_id IS NOT NULL ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if not row:
                return UndoResult()
            session_id = row["session_id"]
        rows = self._conn.execute(
            "SELECT * FROM history WHERE session_id = ? AND undone_at IS NULL "
            "ORDER BY id DESC", (session_id,)
        ).fetchall()
        result = UndoResult()
        for row in rows:
            try:
                self._undo_row(row)
                self._conn.execute(
                    "UPDATE history SET undone_at = ? WHERE id = ?",
                    (_now(), row["id"]),
                )
                result.undone += 1
            except Exception:
                result.errors += 1
        return result

    def _undo_row(self, row: sqlite3.Row) -> None:
        payload = json.loads(row["payload"] or "{}")
        action = row["action"]
        photo_id = row["photo_id"]
        if action == "rating" and photo_id:
            self._mutate_sidecar(photo_id, lambda sc: setattr(sc, "rating", payload.get("old", 0)))
            self._conn.execute(
                "UPDATE notes SET rating=? WHERE photo_id=?",
                (payload.get("old", 0), photo_id),
            )
        elif action == "color" and photo_id:
            self._mutate_sidecar(photo_id, lambda sc: setattr(sc, "color", payload.get("old", "none")))
            self._conn.execute(
                "UPDATE notes SET color_label=? WHERE photo_id=?",
                (payload.get("old", "none"), photo_id),
            )
        elif action == "favorite" and photo_id:
            self._mutate_sidecar(photo_id, lambda sc: setattr(sc, "favorite", bool(payload.get("old", False))))
            self._conn.execute(
                "UPDATE notes SET favorite=? WHERE photo_id=?",
                (int(bool(payload.get("old", False))), photo_id),
            )
        elif action == "tags" and photo_id:
            self.set_tags(photo_id, payload.get("old", []), write_sidecar=True)
        elif action == "date" and photo_id:
            old_date = payload.get("old_date")
            old_date_source = payload.get("old_date_source")
            old_taken = payload.get("old_taken_at")
            old_taken_source = payload.get("old_taken_source", "mtime")
            self._mutate_sidecar(
                photo_id,
                lambda sc: (
                    setattr(sc, "date", old_date),
                    setattr(sc, "date_source", old_date_source),
                ),
            )
            self._conn.execute(
                "UPDATE photos SET taken_at=?, date_source=? WHERE id=?",
                (old_taken, old_taken_source, photo_id),
            )
        elif action == "trash":
            trash_id = payload.get("trash_id")
            if trash_id:
                self.restore_trash(trash_id)
        elif action == "rename":
            old_path, new_path = row["old_path"], row["new_path"]
            if old_path and new_path and Path(new_path).exists():
                Path(new_path).rename(old_path)
                self._conn.execute(
                    "UPDATE photos SET path=?, folder=?, name=? WHERE id=?",
                    (old_path, str(Path(old_path).parent), Path(old_path).name, photo_id),
                )

    # ── trash ────────────────────────────────────────────────────────────
    def trash_photo(self, photo_id: int, session_id: int | None = None) -> int | None:
        path = self._photo_path(photo_id)
        if path is None or not path.exists():
            return None
        dest = self.trash_dir / f"{photo_id}_{path.name}"
        n = 1
        while dest.exists():
            dest = self.trash_dir / f"{photo_id}_{path.stem}_{n}{path.suffix}"
            n += 1
        shutil.move(str(path), str(dest))
        size = dest.stat().st_size
        cur = self._conn.execute(
            "INSERT INTO trash(photo_id, original_path, trash_path, size_bytes, "
            "deleted_at, session_id) VALUES(?, ?, ?, ?, ?, ?)",
            (photo_id, str(path), str(dest), size, _now(), session_id),
        )
        trash_id = int(cur.lastrowid)
        self._conn.execute(
            "UPDATE photos SET state='trashed', updated_at=? WHERE id=?",
            (_now(), photo_id),
        )
        self.record_history(
            "trash", photo_id, session_id=session_id,
            old_path=str(path), new_path=str(dest),
            payload={"trash_id": trash_id},
        )
        return trash_id

    def list_trash(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT * FROM trash WHERE restored_at IS NULL AND purged_at IS NULL "
            "ORDER BY deleted_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]

    def restore_trash(self, trash_id: int) -> Path | None:
        row = self._conn.execute(
            "SELECT * FROM trash WHERE id = ?", (trash_id,)
        ).fetchone()
        if not row or row["restored_at"] or row["purged_at"]:
            return None
        src = Path(row["trash_path"])
        dest = Path(row["original_path"])
        if not src.exists():
            return None
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            n = 2
            while dest.exists():
                dest = dest.with_name(f"{dest.stem}_{n}{dest.suffix}")
                n += 1
        shutil.move(str(src), str(dest))
        self._conn.execute(
            "UPDATE trash SET restored_at=? WHERE id=?", (_now(), trash_id)
        )
        if row["photo_id"]:
            self._conn.execute(
                "UPDATE photos SET path=?, folder=?, name=?, state='active', "
                "updated_at=? WHERE id=?",
                (str(dest), str(dest.parent), dest.name, _now(), row["photo_id"]),
            )
        self.record_history(
            "restore", row["photo_id"], old_path=str(src), new_path=str(dest),
            payload={"trash_id": trash_id},
        )
        return dest

    def purge_trash(self, older_than_days: int | None = None) -> int:
        rows = self.list_trash()
        count = 0
        for row in rows:
            if older_than_days is not None:
                deleted = datetime.fromisoformat(row["deleted_at"])
                if (datetime.now() - deleted).days < older_than_days:
                    continue
            try:
                Path(row["trash_path"]).unlink(missing_ok=True)
            except OSError:
                continue
            self._conn.execute(
                "UPDATE trash SET purged_at=? WHERE id=?", (_now(), row["id"])
            )
            count += 1
        return count

    # ── thumbnails ───────────────────────────────────────────────────────
    def thumb_key(self, photo_id: int, size_px: int = THUMB_SIZE_GRID) -> str:
        row = self._conn.execute(
            "SELECT mtime_ns, size_bytes FROM photos WHERE id=?", (photo_id,)
        ).fetchone()
        if row is None:
            raise KeyError(photo_id)
        raw = f"{photo_id}:{row['mtime_ns']}:{row['size_bytes']}:{size_px}:{THUMB_VERSION}"
        return hashlib.sha1(raw.encode()).hexdigest()[:24]

    def thumb_path(self, photo_id: int, size_px: int = THUMB_SIZE_GRID) -> tuple[Path, bool]:
        key = self.thumb_key(photo_id, size_px)
        rel = f"{key[:2]}/{key}.webp"
        path = self.thumbs_dir / rel
        return path, path.exists()

    def register_thumb(self, photo_id: int, size_px: int, rel_path: str, key: str, width: int, height: int, nbytes: int) -> None:
        now = _now()
        self._conn.execute(
            "INSERT OR REPLACE INTO thumbnails(photo_id, size_px, key, rel_path, "
            "format, width, height, bytes, created_at, last_used_at, hits) "
            "VALUES(?, ?, ?, ?, 'webp', ?, ?, ?, ?, ?, 0)",
            (photo_id, size_px, key, rel_path, width, height, nbytes, now, now),
        )

    def touch_thumbs(self, photo_ids: Sequence[int]) -> None:
        now = _now()
        self._conn.executemany(
            "UPDATE thumbnails SET last_used_at=?, hits=hits+1 WHERE photo_id=?",
            [(now, pid) for pid in photo_ids],
        )

    def evict_thumbs(self, budget_bytes: int = THUMB_BUDGET_BYTES) -> int:
        total = self._conn.execute(
            "SELECT COALESCE(SUM(bytes), 0) FROM thumbnails"
        ).fetchone()[0]
        removed = 0
        if total <= budget_bytes:
            return 0
        rows = self._conn.execute(
            "SELECT photo_id, size_px, rel_path, bytes FROM thumbnails "
            "ORDER BY (size_px = 512), last_used_at ASC"
        ).fetchall()
        for row in rows:
            if total <= budget_bytes:
                break
            try:
                (self.thumbs_dir / row["rel_path"]).unlink(missing_ok=True)
            except OSError:
                pass
            self._conn.execute(
                "DELETE FROM thumbnails WHERE photo_id=? AND size_px=?",
                (row["photo_id"], row["size_px"]),
            )
            total -= row["bytes"]
            removed += 1
        return removed

    def sweep_orphan_thumbs(self) -> int:
        rows = self._conn.execute(
            "SELECT photo_id, size_px, rel_path FROM thumbnails"
        ).fetchall()
        removed = 0
        for row in rows:
            if not (self.thumbs_dir / row["rel_path"]).exists():
                self._conn.execute(
                    "DELETE FROM thumbnails WHERE photo_id=? AND size_px=?",
                    (row["photo_id"], row["size_px"]),
                )
                removed += 1
        return removed

    # ── stats ────────────────────────────────────────────────────────────
    def stats(self) -> dict[str, Any]:
        active = self._conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(size_bytes),0) FROM photos WHERE state='active'"
        ).fetchone()
        missing = self._conn.execute(
            "SELECT COUNT(*) FROM photos WHERE state='missing'"
        ).fetchone()[0]
        trashed = self._conn.execute(
            "SELECT COUNT(*) FROM photos WHERE state='trashed'"
        ).fetchone()[0]
        rated = self._conn.execute(
            "SELECT COUNT(*) FROM notes WHERE rating > 0"
        ).fetchone()[0]
        trash_size = self._conn.execute(
            "SELECT COALESCE(SUM(size_bytes),0) FROM trash "
            "WHERE restored_at IS NULL AND purged_at IS NULL"
        ).fetchone()[0]
        return {
            "active": active[0], "total_bytes": active[1], "missing": missing,
            "trashed": trashed, "rated": rated, "trash_bytes": trash_size,
        }


def _walk_photos(root: Path) -> Iterable[Path]:
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            entries = list(os.scandir(current))
        except OSError:
            continue
        for entry in entries:
            name = entry.name
            if name.startswith(".") or name == core.TRASH_DIR:
                continue
            try:
                if entry.is_dir(follow_symlinks=False):
                    stack.append(Path(entry.path))
                elif entry.is_file(follow_symlinks=False):
                    if Path(name).suffix.lower() in core.SUPPORTED_EXT:
                        yield Path(entry.path)
            except OSError:
                continue


def _split_sql(sql: str) -> list[str]:
    statements: list[str] = []
    current: list[str] = []
    for line in sql.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        current.append(line)
        if stripped.endswith(";"):
            statements.append("\n".join(current))
            current = []
    if current:
        statements.append("\n".join(current))
    return statements


def generate_thumbnail(photo_path, dest_path, size_px: int = THUMB_SIZE_GRID) -> tuple[int, int, int]:
    """Generate a WebP thumbnail atomically. Returns (width, height, bytes)."""
    photo_path = Path(photo_path)
    dest_path = Path(dest_path)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(photo_path) as im:
        try:
            im.draft("RGB", (size_px * 2, size_px * 2))
        except Exception:
            pass
        im = ImageOps.exif_transpose(im)
        im.thumbnail((size_px, size_px), Image.Resampling.LANCZOS)
        has_alpha = im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info
        im = im.convert("RGBA" if has_alpha else "RGB")
        w, h = im.size
        fd, tmp = tempfile.mkstemp(
            prefix="." + dest_path.name + ".", suffix=".tmp", dir=dest_path.parent
        )
        os.close(fd)
        try:
            im.save(tmp, format="WEBP", quality=80, method=4)
            os.replace(tmp, dest_path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    return w, h, dest_path.stat().st_size
