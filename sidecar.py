"""Non-destructive JSON sidecar metadata for photo_sort v2 (no Qt)."""
from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Iterable
from xml.etree import ElementTree as ET

SIDECAR_SUFFIX = ".photo_sort.json"
SIDECAR_VERSION = 1
COLORS = ("none", "red", "yellow", "green", "blue", "purple")
DATE_SOURCES = ("exif", "file", "manual")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")
_MAX_SIDECAR_BYTES = 1024 * 1024


class SidecarStatus(str, Enum):
    OK = "ok"
    ABSENT = "absent"
    CORRUPT = "corrupt"
    UNSUPPORTED = "unsupported"
    ERROR = "error"


@dataclass
class Sidecar:
    rating: int = 0
    color: str = "none"
    tags: list[str] = field(default_factory=list)
    favorite: bool = False
    date: str | None = None
    date_source: str | None = None
    updated: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        if isinstance(self.rating, bool) or not isinstance(self.rating, int):
            raise ValueError("rating must be an integer")
        if not 0 <= self.rating <= 5:
            raise ValueError("rating must be between 0 and 5")
        if self.color not in COLORS:
            raise ValueError(f"unknown color: {self.color!r}")
        if not isinstance(self.tags, list) or not all(
            isinstance(t, str) for t in self.tags
        ):
            raise ValueError("tags must be a list of strings")
        if not isinstance(self.favorite, bool):
            raise ValueError("favorite must be a boolean")
        if self.date is not None and not _DATE_RE.match(self.date):
            raise ValueError("date must be YYYY-MM-DDTHH:MM:SS")
        if self.date_source not in (None, *DATE_SOURCES):
            raise ValueError(f"unknown date_source: {self.date_source!r}")
        self.tags = list(dict.fromkeys(self.tags))

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        data: dict[str, Any] = {
            "version": SIDECAR_VERSION,
            "rating": self.rating,
            "color": self.color,
            "tags": self.tags,
            "favorite": self.favorite,
            "date": self.date,
            "date_source": self.date_source,
            "updated": self.updated,
        }
        for key, value in self.extra.items():
            if key not in data:
                data[key] = value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Sidecar":
        if not isinstance(data, dict):
            raise ValueError("sidecar must be a JSON object")
        version = data.get("version", SIDECAR_VERSION)
        if version != SIDECAR_VERSION:
            raise ValueError(f"unsupported sidecar version: {version!r}")
        known = {
            "version", "rating", "color", "tags", "favorite",
            "date", "date_source", "updated",
        }
        extra = {k: v for k, v in data.items() if k not in known}
        sc = cls(
            rating=data.get("rating", 0),
            color=data.get("color", "none"),
            tags=list(data.get("tags", [])),
            favorite=bool(data.get("favorite", False)),
            date=data.get("date"),
            date_source=data.get("date_source"),
            updated=data.get("updated"),
            extra=extra,
        )
        sc.validate()
        return sc


def sidecar_path(photo) -> Path:
    photo = Path(photo)
    return photo.with_name(photo.name + SIDECAR_SUFFIX)


def read_sidecar(photo) -> tuple[Sidecar | None, SidecarStatus]:
    path = sidecar_path(photo)
    if not path.exists():
        return None, SidecarStatus.ABSENT
    try:
        if path.stat().st_size > _MAX_SIDECAR_BYTES:
            return None, SidecarStatus.CORRUPT
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict):
            return None, SidecarStatus.CORRUPT
        if data.get("version", SIDECAR_VERSION) != SIDECAR_VERSION:
            return None, SidecarStatus.UNSUPPORTED
        return Sidecar.from_dict(data), SidecarStatus.OK
    except (OSError, ValueError, json.JSONDecodeError, UnicodeDecodeError):
        return None, SidecarStatus.CORRUPT


def write_sidecar(photo, sc: Sidecar, *, fsync: bool = True) -> Path:
    path = sidecar_path(photo)
    sc.updated = datetime.now().astimezone().isoformat(timespec="seconds")
    data = sc.to_dict()
    Sidecar.from_dict(data)  # validate before touching disk
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(
        prefix="." + path.name + ".", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(
                json.dumps(data, ensure_ascii=False, separators=(",", ":"))
                + "\n"
            )
            if fsync:
                f.flush()
                os.fsync(f.fileno())
        os.replace(tmp, path)
        if fsync and os.name != "nt":
            try:
                dir_fd = os.open(path.parent, os.O_RDONLY)
                try:
                    os.fsync(dir_fd)
                finally:
                    os.close(dir_fd)
            except OSError:
                pass
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def delete_sidecar(photo) -> bool:
    path = sidecar_path(photo)
    try:
        path.unlink()
        return True
    except FileNotFoundError:
        return False


@dataclass
class MigrationResult:
    migrated: int = 0
    renamed: int = 0
    conflicts: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    undo: list[tuple[str, str]] = field(default_factory=list)


def migrate_legacy_ratings(
    photos: Iterable,
    *,
    strip_prefix: bool = True,
    dry_run: bool = False,
) -> MigrationResult:
    """Move ``$`` filename ratings into sidecars (idempotent)."""
    from core import get_rating, strip_rating

    result = MigrationResult()
    for photo in photos:
        photo = Path(photo)
        rating = get_rating(photo)
        if rating == 0:
            continue
        sc, status = read_sidecar(photo)
        if status in (SidecarStatus.CORRUPT, SidecarStatus.UNSUPPORTED):
            result.skipped.append(str(photo))
            continue
        if status == SidecarStatus.OK and sc is not None and sc.rating != rating:
            result.conflicts.append(str(photo))
            continue
        if sc is None:
            sc = Sidecar(rating=rating)
        else:
            sc.rating = rating
        target = photo
        if strip_prefix:
            stem, _ = strip_rating(photo.stem)
            candidate = photo.with_name(stem + photo.suffix)
            if candidate.exists() and candidate != photo:
                result.conflicts.append(str(photo))
            else:
                target = candidate
        if dry_run:
            result.migrated += 1
            if target != photo:
                result.renamed += 1
            continue
        try:
            if target != photo:
                photo.rename(target)
                result.renamed += 1
                result.undo.append((str(photo), str(target)))
            write_sidecar(target, sc, fsync=False)
            result.migrated += 1
        except OSError:
            result.skipped.append(str(photo))
    return result


def export_xmp(photo, sc: Sidecar, dest=None, *, overwrite: bool = False) -> Path:
    """Write a digiKam-compatible XMP sidecar (optional M6 export)."""
    photo = Path(photo)
    dest = Path(dest) if dest else photo.with_name(photo.name + ".xmp")
    if dest.exists() and not overwrite:
        raise FileExistsError(dest)
    labels = {
        "none": "", "red": "Red", "yellow": "Yellow",
        "green": "Green", "blue": "Blue", "purple": "Purple",
    }
    tags = "".join(
        f"<rdf:li>{_xml_escape(t)}</rdf:li>" for t in sc.tags
    )
    date = (
        f"<photoshop:DateCreated>{sc.date}</photoshop:DateCreated>"
        if sc.date else ""
    )
    xml = (
        '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">\n'
        ' <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n'
        '  <rdf:Description rdf:about=""\n'
        '    xmlns:xmp="http://ns.adobe.com/xap/1.0/"\n'
        '    xmlns:dc="http://purl.org/dc/elements/1.1/"\n'
        '    xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/"\n'
        '    xmlns:photoSort="https://photo-sort.local/ns/1.0/"\n'
        f'    xmp:Rating="{sc.rating}"\n'
        f'    xmp:Label="{labels.get(sc.color, "")}"\n'
        f'    photoSort:Favorite="{str(sc.favorite).lower()}">\n'
        f'   <dc:subject><rdf:Bag>{tags}</rdf:Bag></dc:subject>\n'
        f'   {date}\n'
        '  </rdf:Description>\n'
        ' </rdf:RDF>\n'
        '</x:xmpmeta>\n'
        '<?xpacket end="w"?>\n'
    )
    dest.write_text(xml, encoding="utf-8")
    return dest


def _xml_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    )


def import_xmp(xmp_path) -> Sidecar | None:
    """Read a digiKam-style XMP sidecar (read-only import)."""
    ns = {
        "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
        "xmp": "http://ns.adobe.com/xap/1.0/",
        "dc": "http://purl.org/dc/elements/1.1/",
        "photoshop": "http://ns.adobe.com/photoshop/1.0/",
        "photoSort": "https://photo-sort.local/ns/1.0/",
    }
    try:
        root = ET.parse(xmp_path).getroot()
    except (ET.ParseError, OSError):
        return None
    desc = root.find(".//rdf:Description", ns)
    if desc is None:
        return None
    sc = Sidecar()
    rating = desc.get("{http://ns.adobe.com/xap/1.0/}Rating")
    if rating is not None:
        try:
            sc.rating = max(0, min(5, int(rating)))
        except ValueError:
            pass
    label = desc.get("{http://ns.adobe.com/xap/1.0/}Label", "").lower()
    if label in COLORS:
        sc.color = label
    fav = desc.get("{https://photo-sort.local/ns/1.0/}Favorite")
    if fav is not None:
        sc.favorite = fav.lower() == "true"
    tags = [
        (li.text or "").strip()
        for li in desc.findall(".//dc:subject//rdf:li", ns)
        if (li.text or "").strip()
    ]
    sc.tags = tags
    date = desc.find("photoshop:DateCreated", ns)
    if date is not None and date.text:
        sc.date = date.text.strip()
        sc.date_source = "manual"
    return sc
