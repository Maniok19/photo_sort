"""Core logic for photo_sort — no Qt imports.

Contains file traversal, EXIF dates, normalisation planning/apply/undo,
rating renames, perceptual hashing with SQLite cache, and duplicate grouping
(MIH + union-find, NumPy fallback).
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable, Sequence

import imagehash
from PIL import Image, ExifTags

try:  # Optional HEIC / HEIF support
    from pillow_heif import register_heif_opener

    register_heif_opener()
    HEIC_SUPPORTED = True
except ImportError:  # pragma: no cover - depends on environment
    HEIC_SUPPORTED = False

log = logging.getLogger(__name__)

# ── Configuration ───────────────────────────────────────────────────────────
SUPPORTED_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tiff", ".webp"}
if HEIC_SUPPORTED:
    SUPPORTED_EXT |= {".heic", ".heif"}

TRASH_DIR = "_photo_sort_trash"
MANIFEST_NAME = ".photo_sort_manifest.json"
KEPT_NAME = ".photo_sort_kept.json"

DUP_THRESHOLD = 5
MAX_THRESHOLD = 10
MIH_MAX_THRESHOLD = 8
HASH_ALGO = "phash64-v1"

CACHE_DIR = Path.home() / ".cache" / "photo_sort"
CACHE_DB = CACHE_DIR / "hashes.sqlite3"

_EXIF_DATE_TAGS = ("DateTimeOriginal", "DateTimeDigitized", "DateTime")
_RATING_RE = re.compile(r"^(\$+)_")
_DATE_NAME_RE = re.compile(r"^\d{4}_\d{2}_\d{2}_\d+$")


# ── Dates ───────────────────────────────────────────────────────────────────
def _parse_exif_date(value) -> datetime | None:
    if value is None:
        return None
    text = str(value).strip("\x00").strip()
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def get_exif_dates(path) -> list[datetime]:
    """Return every valid EXIF date found in IFD0 and the Exif sub-IFD."""
    dates: list[datetime] = []
    try:
        with Image.open(path) as img:
            exif = img.getexif()
            if not exif:
                return dates
            sources = [exif]
            try:
                sources.append(exif.get_ifd(ExifTags.IFD.Exif))
            except Exception:
                pass
            for source in sources:
                for tag_id, value in source.items():
                    name = ExifTags.TAGS.get(tag_id, tag_id)
                    if name in _EXIF_DATE_TAGS:
                        dt = _parse_exif_date(value)
                        if dt is not None:
                            dates.append(dt)
    except Exception:
        log.debug("EXIF read failed for %s", path, exc_info=True)
    return dates


def get_photo_date(path) -> datetime:
    """Return the oldest available date: EXIF, file mtime, or birth time.

    On Linux ctime is an inode-change time, not a creation date, so it is
    deliberately not used.
    """
    path = Path(path)
    dates = get_exif_dates(path)
    try:
        st = path.stat()
    except OSError:
        return min(dates) if dates else datetime.now()
    dates.append(datetime.fromtimestamp(st.st_mtime))
    birth = getattr(st, "st_birthtime", None)
    if birth:
        dates.append(datetime.fromtimestamp(birth))
    return min(dates) if dates else datetime.now()


def get_resolution(path) -> tuple[int, int]:
    try:
        with Image.open(path) as img:
            return img.size
    except Exception:
        return (0, 0)


# ── Traversal ───────────────────────────────────────────────────────────────
def _is_hidden(name: str) -> bool:
    return name.startswith(".")


def find_photos(folder) -> list[Path]:
    """Recursively find photos, sorted by path.

    Skips hidden files/directories (including macOS ``._*`` AppleDouble files)
    and prunes the trash directory during the walk.
    """
    folder = Path(folder)
    photos: list[Path] = []

    def onerror(err: OSError) -> None:  # pragma: no cover - filesystem dependent
        log.warning("Cannot scan %s: %s", getattr(err, "filename", "?"), err)

    for root, dirs, files in os.walk(folder, onerror=onerror):
        root_path = Path(root)
        dirs[:] = sorted(
            d for d in dirs if not _is_hidden(d) and d != TRASH_DIR
        )
        for name in sorted(files):
            if _is_hidden(name):
                continue
            if Path(name).suffix.lower() in SUPPORTED_EXT:
                photos.append(root_path / name)
    photos.sort(key=lambda p: str(p))
    return photos


def ensure_trash(folder) -> Path:
    trash = Path(folder) / TRASH_DIR
    trash.mkdir(exist_ok=True)
    return trash


def move_to_trash(filepath, trash_dir: Path) -> Path | None:
    src = Path(filepath)
    if not src.exists():
        return None
    trash_dir = Path(trash_dir)
    trash_dir.mkdir(parents=True, exist_ok=True)
    dest = trash_dir / src.name
    n = 1
    while dest.exists():
        dest = trash_dir / f"{src.stem}_{n}{src.suffix}"
        n += 1
    shutil.move(str(src), str(dest))
    return dest


# ── Normalisation ───────────────────────────────────────────────────────────
@dataclass(frozen=True)
class NormEntry:
    src: Path
    dest: Path
    date: datetime
    already_named: bool = False


def plan_normalization(
    folder,
    progress: Callable[[int, int], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> list[NormEntry]:
    """Compute the flatten/rename plan without touching the filesystem.

    Idempotent: a file already in the root folder named ``YYYY_MM_DD_ID.ext``
    with the matching date is kept as-is.
    """
    folder = Path(folder)
    photos = find_photos(folder)
    total = len(photos)
    dated: list[tuple[Path, datetime]] = []
    for i, p in enumerate(photos):
        if should_cancel and should_cancel():
            return []
        dated.append((p, get_photo_date(p)))
        if progress:
            progress(i + 1, total)
    dated.sort(key=lambda item: (item[1], str(item[0])))

    used: set[Path] = set()
    plan: list[NormEntry] = []
    for p, dt in dated:
        if should_cancel and should_cancel():
            return []
        ds = dt.strftime("%Y_%m_%d")
        match = re.fullmatch(r"(\d{4}_\d{2}_\d{2})_(\d+)(\.[^.]+)?", p.name)
        if p.parent == folder and match and match.group(1) == ds:
            used.add(p)
            plan.append(NormEntry(p, p, dt, already_named=True))
            continue
        n = 1
        while True:
            dest = folder / f"{ds}_{n}{p.suffix}"
            if (
                dest not in used
                and not dest.exists()
                and not Path(str(dest) + ".photo_sort.json").exists()
            ):
                break
            n += 1
        used.add(dest)
        plan.append(NormEntry(p, dest, dt))
    return plan


def _load_manifest(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("sessions"), list):
            return data
    except Exception:
        pass
    return {"version": 1, "sessions": []}


def apply_normalization(
    plan: Sequence[NormEntry],
    folder,
    manifest_path: Path | None = None,
    progress: Callable[[int, int], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> tuple[int, int, Path | None]:
    """Apply a normalisation plan and append a session to the manifest.

    Returns ``(moved, errors, manifest_path_or_None)``.
    """
    folder = Path(folder)
    manifest_path = Path(manifest_path) if manifest_path else folder / MANIFEST_NAME
    moves: list[dict[str, str]] = []
    errors = 0
    total = len(plan)
    for i, entry in enumerate(plan):
        if should_cancel and should_cancel():
            break
        if progress:
            progress(i + 1, total)
        if entry.already_named or entry.src == entry.dest:
            continue
        try:
            if not entry.src.exists():
                log.warning("Missing source, skipped: %s", entry.src)
                errors += 1
                continue
            entry.dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(entry.src), str(entry.dest))
            move = {"old": str(entry.src), "new": str(entry.dest)}
            src_sc = Path(str(entry.src) + ".photo_sort.json")
            dest_sc = Path(str(entry.dest) + ".photo_sort.json")
            if src_sc.exists():
                shutil.move(str(src_sc), str(dest_sc))
                move["sidecar_old"] = str(src_sc)
                move["sidecar_new"] = str(dest_sc)
            moves.append(move)
        except OSError as exc:
            log.error("Rename failed %s -> %s: %s", entry.src, entry.dest, exc)
            errors += 1

    written: Path | None = None
    if moves:
        data = _load_manifest(manifest_path)
        data["sessions"].append(
            {
                "created": datetime.now().isoformat(timespec="seconds"),
                "moves": moves,
            }
        )
        try:
            manifest_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            written = manifest_path
        except OSError as exc:
            log.error("Manifest write failed %s: %s", manifest_path, exc)
    return len(moves), errors, written


def undo_last_normalization(folder) -> tuple[int, int]:
    """Revert the last normalisation session recorded in the manifest."""
    folder = Path(folder)
    manifest_path = folder / MANIFEST_NAME
    if not manifest_path.exists():
        return 0, 0
    data = _load_manifest(manifest_path)
    sessions = data.get("sessions", [])
    if not sessions:
        return 0, 0
    session = sessions.pop()
    done = errors = 0
    for move in reversed(session.get("moves", [])):
        old = Path(move["old"])
        new = Path(move["new"])
        try:
            if new.exists() and not old.exists():
                old.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(new), str(old))
                sc_new = Path(move.get("sidecar_new", "")) if move.get("sidecar_new") else None
                sc_old = Path(move.get("sidecar_old", "")) if move.get("sidecar_old") else None
                if sc_new and sc_old and sc_new.exists():
                    sc_old.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(sc_new), str(sc_old))
                done += 1
            else:
                errors += 1
        except OSError as exc:
            log.error("Undo failed %s -> %s: %s", new, old, exc)
            errors += 1
    try:
        if sessions:
            data["sessions"] = sessions
            manifest_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        else:
            manifest_path.unlink(missing_ok=True)
    except OSError as exc:
        log.error("Manifest update failed %s: %s", manifest_path, exc)
    return done, errors


# ── Rating ──────────────────────────────────────────────────────────────────
def get_rating(path) -> int:
    match = _RATING_RE.match(Path(path).stem)
    return len(match.group(1)) if match else 0


def strip_rating(stem: str) -> tuple[str, int]:
    match = _RATING_RE.match(stem)
    if match:
        return stem[match.end():], len(match.group(1))
    return stem, 0


def rate_photo(path, n: int) -> Path:
    """Set the ``$`` rating prefix (0 clears it) and return the new path.

    Non-dated names keep their original stem (``$$_vacation.jpg``); dated
    names keep the normalised stem (``$$_2023_10_25_1.jpg``). Collisions get
    a ``_2``, ``_3``… suffix.
    """
    if n < 0 or n > 5:
        raise ValueError("rating must be between 0 and 5")
    path = Path(path)
    stem, _ = strip_rating(path.stem)
    ext = path.suffix
    new_stem = stem if n == 0 else "$" * n + "_" + stem
    if new_stem == path.stem:
        return path
    dest = path.parent / (new_stem + ext)
    if dest.exists() and dest != path:
        c = 2
        while dest.exists():
            dest = path.parent / f"{new_stem}_{c}{ext}"
            c += 1
    try:
        path.rename(dest)
    except OSError as exc:
        log.error("Rating rename failed %s -> %s: %s", path, dest, exc)
        return path
    return dest


# ── Hashing and cache ───────────────────────────────────────────────────────
@dataclass(frozen=True)
class HashEntry:
    path: Path
    mtime_ns: int
    size: int
    hash: int


def photo_hash(path) -> int:
    with Image.open(path) as img:
        return int(str(imagehash.phash(img)), 16)


class HashCache:
    """SQLite cache keyed by ``(path, mtime_ns, size)`` with an algo version."""

    def __init__(self, db_path: Path | str = CACHE_DB, algo: str = HASH_ALGO):
        self.db_path = Path(db_path)
        self.algo = algo
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS hashes("
            "path TEXT PRIMARY KEY, mtime_ns INTEGER NOT NULL, "
            "size INTEGER NOT NULL, hash BLOB NOT NULL)"
        )
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        row = self._conn.execute(
            "SELECT value FROM meta WHERE key='algo'"
        ).fetchone()
        if row and row[0] != algo:
            self._conn.execute("DELETE FROM hashes")
        self._conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES('algo', ?)", (algo,)
        )
        self._conn.commit()

    def load_valid(
        self, photos: Sequence[Path]
    ) -> tuple[dict[Path, int], list[Path]]:
        rows = {
            Path(p): (m, s, h)
            for p, m, s, h in self._conn.execute(
                "SELECT path, mtime_ns, size, hash FROM hashes"
            )
        }
        hits: dict[Path, int] = {}
        missing: list[Path] = []
        for p in photos:
            try:
                st = p.stat()
            except OSError:
                missing.append(p)
                continue
            row = rows.get(p)
            if row and row[0] == st.st_mtime_ns and row[1] == st.st_size:
                hits[p] = int.from_bytes(row[2], "big")
            else:
                missing.append(p)
        return hits, missing

    def store(self, entries: Sequence[HashEntry]) -> None:
        if not entries:
            return
        self._conn.executemany(
            "INSERT OR REPLACE INTO hashes(path, mtime_ns, size, hash) "
            "VALUES(?, ?, ?, ?)",
            [
                (str(e.path), e.mtime_ns, e.size, e.hash.to_bytes(8, "big"))
                for e in entries
            ],
        )
        self._conn.commit()

    def prune(self, alive_paths: Iterable[str]) -> int:
        alive = set(alive_paths)
        rows = self._conn.execute("SELECT path FROM hashes").fetchall()
        stale = [(p,) for (p,) in rows if p not in alive]
        if stale:
            self._conn.executemany("DELETE FROM hashes WHERE path = ?", stale)
            self._conn.commit()
        return len(stale)

    def close(self) -> None:
        self._conn.close()


def collect_hashes(
    photos: Sequence[Path],
    cache: HashCache | None = None,
    progress: Callable[[int, int], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> tuple[list[HashEntry], int]:
    """Hash photos, reusing the cache when valid. Returns (entries, errors)."""
    photos = list(photos)
    total = len(photos)
    entries: list[HashEntry] = []
    errors = 0
    hits: dict[Path, int] = {}
    missing = photos
    if cache is not None:
        hits, missing = cache.load_valid(photos)
    for p, h in hits.items():
        try:
            st = p.stat()
        except OSError:
            continue
        entries.append(HashEntry(p, st.st_mtime_ns, st.st_size, h))
    done = len(hits)
    if progress and done:
        progress(done, total)
    new_entries: list[HashEntry] = []
    for p in missing:
        if should_cancel and should_cancel():
            break
        try:
            st = p.stat()
            h = photo_hash(p)
            entry = HashEntry(p, st.st_mtime_ns, st.st_size, h)
            entries.append(entry)
            new_entries.append(entry)
        except Exception as exc:
            errors += 1
            log.warning("Hash failed %s: %s", p, exc)
        done += 1
        if progress:
            progress(done, total)
    if cache is not None and new_entries:
        cache.store(new_entries)
    entries.sort(key=lambda e: str(e.path))
    return entries, errors


# ── Duplicate grouping ──────────────────────────────────────────────────────
class DSU:
    def __init__(self, n: int):
        self.parent = list(range(n))
        self.rank = [0] * n

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> bool:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return False
        if self.rank[ra] < self.rank[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1
        return True

    def groups(self) -> list[list[int]]:
        buckets: dict[int, list[int]] = {}
        for i in range(len(self.parent)):
            buckets.setdefault(self.find(i), []).append(i)
        result = [sorted(v) for v in buckets.values() if len(v) > 1]
        result.sort(key=lambda g: g[0])
        return result


def _mih_blocks(threshold: int) -> list[tuple[int, int]]:
    """Split 64 bits into ``threshold + 1`` balanced (shift, mask) blocks."""
    b = threshold + 1
    sizes = [64 // b + (1 if i < 64 % b else 0) for i in range(b)]
    blocks: list[tuple[int, int]] = []
    pos = 0
    for size in sizes:
        blocks.append((pos, (1 << size) - 1))
        pos += size
    return blocks


def _groups_mih(hashes: Sequence[int], threshold: int) -> list[list[int]]:
    n = len(hashes)
    dsu = DSU(n)
    for shift, mask in _mih_blocks(threshold):
        buckets: dict[int, list[int]] = {}
        for i, h in enumerate(hashes):
            buckets.setdefault((h >> shift) & mask, []).append(i)
        for idxs in buckets.values():
            if len(idxs) < 2:
                continue
            for a_pos in range(len(idxs)):
                i = idxs[a_pos]
                for b_pos in range(a_pos + 1, len(idxs)):
                    j = idxs[b_pos]
                    if dsu.find(i) == dsu.find(j):
                        continue
                    if (hashes[i] ^ hashes[j]).bit_count() <= threshold:
                        dsu.union(i, j)
    return dsu.groups()


def _groups_numpy(hashes: Sequence[int], threshold: int) -> list[list[int]]:
    import numpy as np

    n = len(hashes)
    if n < 2:
        return []
    arr = np.array(hashes, dtype=np.uint64)
    dsu = DSU(n)
    # Keep the temporary distance matrix around ~64 MiB.
    chunk = max(1, min(n, (64 * 1024 * 1024) // max(1, n * 8)))
    for start in range(0, n, chunk):
        end = min(n, start + chunk)
        xor = arr[start:end, None] ^ arr[None, :]
        bits = np.unpackbits(
            xor.view(np.uint8).reshape(end - start, n, 8), axis=2
        )
        dist = bits.sum(axis=2)
        ii, jj = np.where(dist <= threshold)
        for i, j in zip(ii.tolist(), jj.tolist()):
            gi = start + i
            if gi < j:
                dsu.union(gi, j)
    return dsu.groups()


def find_duplicate_groups(
    hashes: Sequence[int], threshold: int = DUP_THRESHOLD
) -> list[list[int]]:
    """Return transitive groups of indices whose hashes are within threshold."""
    t = max(0, min(int(threshold), MAX_THRESHOLD))
    if len(hashes) < 2:
        return []
    if t <= MIH_MAX_THRESHOLD:
        return _groups_mih(hashes, t)
    return _groups_numpy(hashes, t)


def choose_guardian(paths: Sequence[Path]) -> Path:
    """Pick the best photo: largest resolution, then largest file size."""
    def key(p: Path):
        w, h = get_resolution(p)
        try:
            size = p.stat().st_size
        except OSError:
            size = 0
        return (w * h, size, str(p))

    return max(paths, key=key)


def group_signature(paths: Sequence[Path]) -> str:
    return "|".join(sorted(str(p) for p in paths))


def load_kept(folder) -> set[str]:
    path = Path(folder) / KEPT_NAME
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return set(data.get("groups", []))
    except Exception:
        return set()


def save_kept(folder, kept: set[str]) -> None:
    path = Path(folder) / KEPT_NAME
    try:
        path.write_text(
            json.dumps({"groups": sorted(kept)}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError as exc:
        log.error("Kept write failed %s: %s", path, exc)
