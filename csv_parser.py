"""Parser for ZWO Seestar `_sub` photometry CSV files and generic photometry CSVs.

Public API:
    - DataPoint
    - StarSeries
    - FolderLoadResult
    - load_seestar_sub_folder(folder_path: str) -> FolderLoadResult
"""

from __future__ import annotations

import csv
import io
import math
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, Sequence

# ---------------------------------------------------------------------------
# Public data structures
# ---------------------------------------------------------------------------


@dataclass
class DataPoint:
    time_utc: datetime
    jd: float | None
    mag: float
    mag_err: float | None
    source_file: str


@dataclass
class StarSeries:
    star_id: str
    is_target: bool
    points: list[DataPoint]
    ra: float | None = None
    dec: float | None = None
    is_reference: bool = False


@dataclass
class FolderLoadResult:
    folder: str
    csv_files_found: int
    csv_files_parsed: int
    stars: dict[str, StarSeries]
    warnings: list[str]


# ---------------------------------------------------------------------------
# Schema & constants
# ---------------------------------------------------------------------------

_EPOCH_1970_UTC = datetime(1970, 1, 1, tzinfo=timezone.utc)
_JD_UNIX_EPOCH = 2440587.5  # 1970-01-01 00:00:00 UTC
_MJD_OFFSET = 2400000.5
_COORD_MATCH_ARCSEC = 30.0

_COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "name": (
        "name",
        "star",
        "star_id",
        "starid",
        "star id",
        "object",
        "target",
        "id",
    ),
    "type": ("type", "star type", "star_type", "role", "kind"),
    "ra": ("ra", "ra(deg)", "ra_deg", "ra (j2000)", "ra_j2000", "raj2000"),
    "dec": ("dec", "dec(deg)", "dec_deg", "dec (j2000)", "dec_j2000", "decj2000"),
    "ref_mag": ("reference magnitude", "ref mag", "ref_mag", "catalog mag", "cat_mag"),
    "mag": (
        "mag(obs)",
        "mag",
        "magnitude",
        "obs mag",
        "obs_mag",
        "mag_obs",
        "v_mag",
        "inst_mag",
    ),
    "merr": (
        "mag(err)",
        "merr",
        "mag err",
        "mag_err",
        "error",
        "err",
        "sigma",
        "mag_sigma",
    ),
    "utc_start": (
        "exp start",
        "utc",
        "utc_start",
        "start time",
        "date-obs",
        "date_obs",
        "time",
        "time_utc",
        "datetime",
        "timestamp",
        "date",
    ),
    "utc_end": ("exp end", "end time", "utc_end"),
    "jd_start": (
        "exp start(jd)",
        "jd start",
        "jd_start",
        "jd",
        "jd_mid",
        "bjd",
        "hjd",
        "jd_utc",
    ),
    "jd_end": ("exp end(jd)", "jd end", "jd_end"),
    "mjd_start": ("exp start(mjd)", "mjd start", "mjd_start", "mjd"),
    "mjd_end": ("exp end(mjd)", "mjd end", "mjd_end"),
    "saturated": ("saturated", "sat", "is_saturated", "is saturated"),
    "flag": ("flag", "flags", "quality", "status", "qc", "qc_flag"),
    "valid": ("valid", "is_valid", "is valid"),
    "is_variable": ("is variable", "is_variable", "variable"),
}

_LEGACY_19COL_MAP: dict[str, int] = {
    "name": 0,
    "type": 1,
    "ra": 2,
    "dec": 3,
    "ref_mag": 5,
    "mag": 6,
    "merr": 7,
    "utc_start": 11,
    "jd_start": 12,
    "mjd_start": 13,
    "utc_end": 14,
    "jd_end": 15,
    "mjd_end": 16,
}

_ALL_HEADER_ALIASES = {a for aliases in _COLUMN_ALIASES.values() for a in aliases}

_UNNAMED_TOKENS = {"", "/", "-", "--", "na", "n/a", "none", "null", "unknown"}
_TRUTHY_TOKENS = {"true", "1", "yes", "y", "sat", "saturated"}
_FALSY_TOKENS = {"false", "0", "no", "n"}
_BAD_FLAG_TOKENS = ("sat", "saturated", "bad", "invalid", "reject", "fail", "err", "clip")

_UTC_FORMATS = (
    "%Y.%m.%d %H:%M:%S.%f",
    "%Y.%m.%d %H:%M:%S",
    "%Y-%m-%d %H:%M:%S.%f",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S.%f",
    "%Y-%m-%dT%H:%M:%S",
    "%Y/%m/%d %H:%M:%S.%f",
    "%Y/%m/%d %H:%M:%S",
    "%Y-%m-%d",
    "%Y.%m.%d",
)

_RE_FN_FULL_DT = re.compile(
    r"(?<!\d)(\d{4})[-_.]?(\d{2})[-_.]?(\d{2})[-_T](\d{2})[-_:]?(\d{2})[-_:]?(\d{2})(?!\d)"
)
_RE_FN_TIME_ONLY = re.compile(r"(?:_|-)(\d{2})(\d{2})(\d{2})$")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


@dataclass
class _StarBucket:
    star_id: str
    is_target: bool
    canonical_name: str | None
    is_reference: bool = False
    ra_sum: float = 0.0
    dec_sum: float = 0.0
    coord_count: int = 0
    points: list[DataPoint] = None  # type: ignore[assignment]
    seen_time_keys: set[tuple[str, int]] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.points is None:
            self.points = []
        if self.seen_time_keys is None:
            self.seen_time_keys = set()

    @property
    def mean_ra(self) -> float | None:
        return (self.ra_sum / self.coord_count) if self.coord_count > 0 else None

    @property
    def mean_dec(self) -> float | None:
        return (self.dec_sum / self.coord_count) if self.coord_count > 0 else None

    def add_coord(self, ra: float | None, dec: float | None) -> None:
        if ra is not None and dec is not None:
            self.ra_sum += ra
            self.dec_sum += dec
            self.coord_count += 1


def _norm_header(raw: str) -> str:
    s = str(raw or "").strip().lstrip("\ufeff").lower()
    return re.sub(r"\s+", " ", s)


def _canonical_star_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _clean_star_name(raw: str) -> str:
    s = str(raw or "").strip()
    if s.lower() in _UNNAMED_TOKENS:
        return ""
    return re.sub(r"\s+", " ", s)


def _parse_float(raw: str, decimal_comma: bool = False) -> float | None:
    s = str(raw or "").strip()
    if not s or s.lower() in _UNNAMED_TOKENS:
        return None
    if decimal_comma and "," in s and "." not in s:
        s = s.replace(",", ".")
    try:
        val = float(s)
    except ValueError:
        return None
    if not math.isfinite(val):
        return None
    return val


def _jd_to_utc(jd: float) -> datetime:
    return _EPOCH_1970_UTC + timedelta(days=jd - _JD_UNIX_EPOCH)


def _utc_to_jd(dt: datetime) -> float:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return _JD_UNIX_EPOCH + (dt - _EPOCH_1970_UTC).total_seconds() / 86400.0


def _parse_utc_string(raw: str) -> datetime | None:
    s = str(raw or "").strip()
    if not s or s.lower() in _UNNAMED_TOKENS:
        return None
    # Try ISO 8601 directly first (handles offsets like +00:00 and Z in Python 3.11+)
    try:
        iso_candidate = s[:-1] + "+00:00" if s.endswith(("Z", "z")) else s
        if "-" in iso_candidate and (":" in iso_candidate or "T" in iso_candidate):
            dt = datetime.fromisoformat(iso_candidate)
            if dt.tzinfo is None:
                return dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
    except ValueError:
        pass

    cleaned = s.rstrip("Zz").strip()
    for fmt in _UTC_FORMATS:
        try:
            dt = datetime.strptime(cleaned, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _parse_filename_timestamp(file_path: Path) -> tuple[datetime | None, bool]:
    """Extract timestamp from filename.

    Returns (datetime_utc, has_full_date).
    """
    stem = file_path.stem
    m = _RE_FN_FULL_DT.search(stem)
    if m:
        try:
            y, mo, d, hh, mm, ss = (int(g) for g in m.groups())
            return datetime(y, mo, d, hh, mm, ss, tzinfo=timezone.utc), True
        except ValueError:
            pass

    m_time = _RE_FN_TIME_ONLY.search(stem)
    if m_time:
        try:
            hh, mm, ss = (int(g) for g in m_time.groups())
            if 0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59:
                try:
                    mtime = datetime.fromtimestamp(file_path.stat().st_mtime, tz=timezone.utc)
                    base_date = mtime.date()
                except OSError:
                    base_date = _EPOCH_1970_UTC.date()
                return (
                    datetime(
                        base_date.year,
                        base_date.month,
                        base_date.day,
                        hh,
                        mm,
                        ss,
                        tzinfo=timezone.utc,
                    ),
                    False,
                )
        except ValueError:
            pass

    return None, False


def _ang_dist_arcsec(ra1: float, dec1: float, ra2: float, dec2: float) -> float:
    d_dec = dec1 - dec2
    cos_dec = math.cos(math.radians(0.5 * (dec1 + dec2)))
    d_ra = ((ra1 - ra2 + 540.0) % 360.0 - 180.0) * cos_dec
    return math.hypot(d_ra, d_dec) * 3600.0


def _detect_delimiter(line: str) -> str:
    counts = {
        ",": line.count(","),
        ";": line.count(";"),
        "\t": line.count("\t"),
    }
    best = max(counts, key=counts.get)  # type: ignore[arg-type]
    return best if counts[best] > 0 else ","


def _split_csv_line(line: str, delimiter: str) -> list[str]:
    if '"' not in line:
        return line.split(delimiter)
    try:
        return next(csv.reader(io.StringIO(line), delimiter=delimiter))
    except StopIteration:
        return []


def _resolve_columns(header_cols: Sequence[str]) -> dict[str, int]:
    normed = [_norm_header(c) for c in header_cols]
    col_map: dict[str, int] = {}
    for canonical, aliases in _COLUMN_ALIASES.items():
        for alias in aliases:
            for idx, tok in enumerate(normed):
                if tok == alias:
                    col_map[canonical] = idx
                    break
            if canonical in col_map:
                break
    return col_map


def _is_header_row(cols: Sequence[str]) -> bool:
    if len(cols) < 2:
        return False
    normed = [_norm_header(c) for c in cols]
    if len(normed) > 1 and normed[1] in ("non-reference star", "reference star"):
        return False
    hits = sum(1 for tok in normed if tok in _ALL_HEADER_ALIASES)
    if hits >= 2:
        col_map = _resolve_columns(cols)
        return "mag" in col_map
    return False


def _get_cell(cols: Sequence[str], col_map: dict[str, int], key: str) -> str:
    idx = col_map.get(key)
    if idx is None or idx < 0 or idx >= len(cols):
        return ""
    return str(cols[idx]).strip()


def _is_row_flagged_bad(cols: Sequence[str], col_map: dict[str, int]) -> str | None:
    sat_val = _get_cell(cols, col_map, "saturated").lower()
    if sat_val in _TRUTHY_TOKENS:
        return f"saturated={sat_val}"

    valid_val = _get_cell(cols, col_map, "valid").lower()
    if valid_val in _FALSY_TOKENS:
        return f"valid={valid_val}"

    flag_val = _get_cell(cols, col_map, "flag").lower()
    if flag_val and flag_val not in ("ok", "good", "0", "none", "na", "n/a", "/", "-"):
        for bad_tok in _BAD_FLAG_TOKENS:
            if bad_tok in flag_val:
                return f"flag={flag_val}"

    return None


def _classify_is_target(
    type_raw: str,
    star_name: str,
    in_ref_data: bool,
    is_variable_raw: str = "",
) -> bool:
    if in_ref_data:
        return False
    iv = is_variable_raw.strip().lower()
    if iv in _TRUTHY_TOKENS:
        return True
    t = type_raw.strip().lower()
    if t:
        if "non-reference" in t or t in ("target", "var", "variable", "obj", "object", "program"):
            if iv in _FALSY_TOKENS and not _clean_star_name(star_name):
                return False
            return True
        if "reference" in t or t in ("ref", "comp", "comparison", "check", "chk", "field"):
            return False
    if star_name:
        low = star_name.lower()
        if re.match(r"^(ref|comp|chk|check)[\s_\-0-9]", low):
            return False
    return True


def _extract_row_time(
    cols: Sequence[str],
    col_map: dict[str, int],
    decimal_comma: bool,
    fallback_dt: datetime | None,
    fallback_jd: float | None,
) -> tuple[datetime | None, float | None, str | None]:
    """Return (time_utc, jd, error_reason)."""
    jd_s = _parse_float(_get_cell(cols, col_map, "jd_start"), decimal_comma)
    jd_e = _parse_float(_get_cell(cols, col_map, "jd_end"), decimal_comma)

    if jd_s is None:
        mjd_s = _parse_float(_get_cell(cols, col_map, "mjd_start"), decimal_comma)
        mjd_e = _parse_float(_get_cell(cols, col_map, "mjd_end"), decimal_comma)
        if mjd_s is not None and 20000.0 < mjd_s < 200000.0:
            jd_s = mjd_s + _MJD_OFFSET
        if mjd_e is not None and 20000.0 < mjd_e < 200000.0:
            jd_e = mjd_e + _MJD_OFFSET

    if jd_s is not None:
        if not (2400000.0 < jd_s < 2600000.0):
            return None, None, f"JD out of valid range ({jd_s})"
        if jd_e is not None:
            if not (2400000.0 < jd_e < 2600000.0):
                jd_e = None
            elif jd_e < jd_s:
                return None, None, f"EXP end(JD) < EXP start(JD) ({jd_e} < {jd_s})"
        jd_mid = 0.5 * (jd_s + jd_e) if jd_e is not None else jd_s
        return _jd_to_utc(jd_mid), jd_mid, None

    utc_s = _parse_utc_string(_get_cell(cols, col_map, "utc_start"))
    utc_e = _parse_utc_string(_get_cell(cols, col_map, "utc_end"))
    if utc_s is not None:
        if utc_e is not None:
            if utc_e < utc_s:
                return None, None, "EXP end < EXP start"
            dt_mid = utc_s + (utc_e - utc_s) / 2
        else:
            dt_mid = utc_s
        return dt_mid, _utc_to_jd(dt_mid), None

    if fallback_dt is not None:
        return fallback_dt, fallback_jd, None

    return None, None, "missing timestamp/JD"


def _read_text_safe(path: Path) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return path.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
    return path.read_bytes().decode("latin-1", errors="replace")


def _discover_csv_files(folder: Path) -> list[Path]:
    direct = sorted(
        (p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".csv"),
        key=lambda p: p.name.lower(),
    )
    if direct:
        return direct

    # Fallback: scan immediate subdirectories (preferring *_sub folders first)
    subdirs = sorted(
        (p for p in folder.iterdir() if p.is_dir()),
        key=lambda p: (0 if p.name.lower().endswith("_sub") else 1, p.name.lower()),
    )
    nested: list[Path] = []
    for sub in subdirs:
        try:
            nested.extend(
                sorted(
                    (p for p in sub.iterdir() if p.is_file() and p.suffix.lower() == ".csv"),
                    key=lambda p: p.name.lower(),
                )
            )
        except OSError:
            continue
    return nested


def _is_likely_per_frame_file(path: Path, text: str) -> bool:
    if _RE_FN_FULL_DT.search(path.stem) or _RE_FN_TIME_ONLY.search(path.stem):
        return True
    head = text[:2048].lower()
    if ",reference star," in head or ";reference star;" in head or "\treference star\t" in head or "refdata:" in head:
        return True
    return False


_GRID_CELL_DEG = 0.02  # 72 arcsec (> _COORD_MATCH_ARCSEC = 30 arcsec)
_GRID_RA_CELLS = int(round(360.0 / _GRID_CELL_DEG))


class _BucketIndex:
    """O(1) lookup by canonical star name and 2D spatial hash grid for RA/Dec."""

    def __init__(self) -> None:
        self.buckets: list[_StarBucket] = []
        self.by_canon: dict[str, _StarBucket] = {}
        self.grid: dict[tuple[int, int], list[_StarBucket]] = {}
        self.polar_buckets: list[_StarBucket] = []

    @staticmethod
    def _cell(ra: float, dec: float) -> tuple[int, int]:
        ra_c = int(math.floor((ra % 360.0) / _GRID_CELL_DEG)) % _GRID_RA_CELLS
        dec_c = int(math.floor((dec + 90.0) / _GRID_CELL_DEG))
        return ra_c, dec_c

    def _index_coord(self, bucket: _StarBucket, ra: float, dec: float) -> None:
        if abs(dec) >= 85.0:
            self.polar_buckets.append(bucket)
            return
        cell = self._cell(ra, dec)
        lst = self.grid.get(cell)
        if lst is None:
            self.grid[cell] = [bucket]
        elif bucket not in lst:
            lst.append(bucket)

    def match_or_create(
        self,
        raw_name: str,
        is_target: bool,
        ra: float | None,
        dec: float | None,
        fallback_stem: str,
    ) -> _StarBucket:
        clean_name = _clean_star_name(raw_name)
        if not clean_name and (ra is None or dec is None):
            clean_name = fallback_stem or ("Target" if is_target else "Ref")
        canon = _canonical_star_name(clean_name) if clean_name else None

        # 1. Exact canonical name match (O(1))
        if canon:
            existing = self.by_canon.get(canon)
            if existing is not None:
                if is_target:
                    existing.is_target = True
                had_coord = existing.coord_count > 0
                existing.add_coord(ra, dec)
                if not had_coord and ra is not None and dec is not None:
                    self._index_coord(existing, ra, dec)
                return existing

        # 2. Coordinate match within 30 arcsec using spatial grid (O(1) average)
        if ra is not None and dec is not None:
            best_bucket: _StarBucket | None = None
            best_dist = _COORD_MATCH_ARCSEC

            if abs(dec) >= 85.0:
                candidates: Iterable[_StarBucket] = self.polar_buckets
            else:
                ra_c, dec_c = self._cell(ra, dec)
                # At higher declinations, 30 arcsec in RA spans more degrees: scale RA cell radius
                cos_dec = max(0.08, math.cos(math.radians(dec)))
                ra_rad = max(1, int(math.ceil((_COORD_MATCH_ARCSEC / 3600.0) / (_GRID_CELL_DEG * cos_dec))))
                cand_list: list[_StarBucket] = []
                grid_get = self.grid.get
                for d_dec in (-1, 0, 1):
                    nc = dec_c + d_dec
                    for d_ra in range(-ra_rad, ra_rad + 1):
                        cell_buckets = grid_get(((ra_c + d_ra) % _GRID_RA_CELLS, nc))
                        if cell_buckets:
                            cand_list.extend(cell_buckets)
                candidates = cand_list

            for b in candidates:
                b_ra, b_dec = b.mean_ra, b.mean_dec
                if b_ra is None or b_dec is None:
                    continue
                if canon and b.canonical_name and canon != b.canonical_name:
                    continue
                dist = _ang_dist_arcsec(ra, dec, b_ra, b_dec)
                if dist < best_dist or (
                    abs(dist - best_dist) < 1e-6
                    and best_bucket is not None
                    and b.is_target == is_target
                    and best_bucket.is_target != is_target
                ):
                    best_dist = dist
                    best_bucket = b

            if best_bucket is not None:
                if canon and not best_bucket.canonical_name:
                    best_bucket.star_id = clean_name
                    best_bucket.canonical_name = canon
                    self.by_canon[canon] = best_bucket
                if is_target:
                    best_bucket.is_target = True
                best_bucket.add_coord(ra, dec)
                return best_bucket

        # 3. Create new bucket
        if clean_name:
            star_id = clean_name
        elif ra is not None and dec is not None:
            prefix = "Target" if is_target else "Stella"
            star_id = f"{prefix} RA {ra:.3f} Dec {dec:+.3f}"
        else:
            star_id = fallback_stem or ("Target" if is_target else "Ref")

        bucket = _StarBucket(
            star_id=star_id,
            is_target=is_target,
            canonical_name=canon,
        )
        bucket.add_coord(ra, dec)
        self.buckets.append(bucket)
        if canon:
            self.by_canon[canon] = bucket
        if ra is not None and dec is not None:
            self._index_coord(bucket, ra, dec)
        return bucket


def _clean_stem_for_star_name(path: Path) -> str:
    stem = path.stem
    stem = re.sub(r"^Magnitude[_\s-]+", "", stem, flags=re.IGNORECASE)
    stem = _RE_FN_FULL_DT.sub("", stem)
    stem = _RE_FN_TIME_ONLY.sub("", stem)
    stem = stem.replace("_", " ").strip(" -_")
    # Avoid weird coordinate symbols in fallback filename stem
    stem = re.sub(r'[<>:"/\\|?*]', "", stem).strip()
    return stem or "Target"


def _parse_single_csv(
    file_path: Path,
    text: str,
    bucket_index: _BucketIndex,
    warnings: list[str],
) -> tuple[int, int]:
    """Parse one CSV file into `bucket_index`.

    Returns (points_added, duplicates_skipped).
    """
    lines = text.splitlines()
    if not lines:
        warnings.append(f"{file_path.name}: file vuoto.")
        return 0, 0

    fn_dt, fn_has_date = _parse_filename_timestamp(file_path)
    fn_jd = _utc_to_jd(fn_dt) if (fn_dt is not None and fn_has_date) else None
    fallback_star_name = _clean_stem_for_star_name(file_path)

    delimiter = ","
    main_col_map: dict[str, int] | None = None
    ref_col_map: dict[str, int] | None = None
    in_ref_data = False

    frame_dt: datetime | None = None
    frame_jd: float | None = None
    last_time_sig: tuple[str, str, str, str] | None = None
    last_time_res: tuple[datetime | None, float | None, str | None] = (None, None, None)

    points_added = 0
    duplicates_skipped = 0
    skipped_rows = 0
    first_skip_reason: str | None = None

    def _note_skip(reason: str) -> None:
        nonlocal skipped_rows, first_skip_reason
        skipped_rows += 1
        if first_skip_reason is None:
            first_skip_reason = reason

    for line_idx, raw_line in enumerate(lines, start=1):
        s = raw_line.strip().lstrip("\ufeff")
        if not s or s.startswith("#"):
            continue

        if s.lower().startswith("refdata:"):
            in_ref_data = True
            ref_col_map = None
            remainder = s[len("refdata:") :].strip()
            if not remainder:
                continue
            s = remainder

        if main_col_map is None and not in_ref_data:
            delimiter = _detect_delimiter(s)
            cols = _split_csv_line(s, delimiter)
            if not cols:
                continue
            if _is_header_row(cols):
                main_col_map = _resolve_columns(cols)
                continue
            # Legacy headerless 19-column Seestar row
            if len(cols) >= 19 and cols[1].strip().lower() in (
                "non-reference star",
                "reference star",
            ):
                main_col_map = dict(_LEGACY_19COL_MAP)
                # Fall through to parse this row
            else:
                # Could be a preamble/title line before the real header; keep scanning
                continue
        else:
            active_delim = _detect_delimiter(s) if (in_ref_data and ref_col_map is None) else delimiter
            cols = _split_csv_line(s, active_delim)
            if not cols:
                continue
            if in_ref_data and ref_col_map is None:
                if _is_header_row(cols):
                    delimiter = active_delim
                    ref_col_map = _resolve_columns(cols)
                    continue
                # No separate header in refData: reuse main_col_map if compatible
                if main_col_map is not None:
                    ref_col_map = main_col_map
                else:
                    continue

        col_map = ref_col_map if in_ref_data else main_col_map
        if col_map is None or "mag" not in col_map:
            continue

        decimal_comma = delimiter == ";"

        mag_raw = _get_cell(cols, col_map, "mag")
        mag = _parse_float(mag_raw, decimal_comma)
        if mag is None:
            # Only run expensive header check if mag wasn't numeric (e.g. repeated header)
            if _is_header_row(cols):
                continue
            _note_skip(f"riga {line_idx}: magnitudine non valida ({mag_raw!r})")
            continue
        if mag == 0.0 or mag < -5.0 or mag > 35.0:
            _note_skip(f"riga {line_idx}: magnitudine non valida ({mag_raw!r})")
            continue

        bad_reason = _is_row_flagged_bad(cols, col_map)
        if bad_reason:
            _note_skip(f"riga {line_idx}: {bad_reason}")
            continue

        merr_raw = _get_cell(cols, col_map, "merr")
        mag_err = _parse_float(merr_raw, decimal_comma)
        if mag_err is not None and mag_err <= 0.0:
            mag_err = None

        time_sig = (
            _get_cell(cols, col_map, "jd_start"),
            _get_cell(cols, col_map, "jd_end"),
            _get_cell(cols, col_map, "utc_start"),
            _get_cell(cols, col_map, "utc_end"),
        )
        if time_sig == last_time_sig and (time_sig[0] or time_sig[2]):
            time_utc, jd_val, time_err = last_time_res
        else:
            row_fallback_dt = frame_dt if (in_ref_data and frame_dt is not None) else fn_dt
            row_fallback_jd = frame_jd if (in_ref_data and frame_dt is not None) else fn_jd
            time_utc, jd_val, time_err = _extract_row_time(
                cols,
                col_map,
                decimal_comma,
                fallback_dt=row_fallback_dt,
                fallback_jd=row_fallback_jd,
            )
            if time_sig[0] or time_sig[2]:
                last_time_sig = time_sig
                last_time_res = (time_utc, jd_val, time_err)

        if time_utc is None:
            _note_skip(f"riga {line_idx}: {time_err or 'timestamp mancante'}")
            continue

        if not in_ref_data and frame_dt is None:
            frame_dt = time_utc
            frame_jd = jd_val

        ra = _parse_float(_get_cell(cols, col_map, "ra"), decimal_comma)
        dec = _parse_float(_get_cell(cols, col_map, "dec"), decimal_comma)
        if ra is not None and not (0.0 <= ra <= 360.0):
            ra = None
        if dec is not None and not (-90.0 <= dec <= 90.0):
            dec = None

        raw_name = _get_cell(cols, col_map, "name")
        type_raw = _get_cell(cols, col_map, "type")
        is_var_raw = _get_cell(cols, col_map, "is_variable")
        is_target = _classify_is_target(type_raw, raw_name, in_ref_data, is_var_raw)

        bucket = bucket_index.match_or_create(
            raw_name=raw_name,
            is_target=is_target,
            ra=ra,
            dec=dec,
            fallback_stem=fallback_star_name,
        )
        if type_raw.strip().lower() == "reference star":
            bucket.is_reference = True

        time_key: tuple[str, int] = (
            ("jd", round(jd_val * 100000))
            if jd_val is not None
            else ("utc", int(round(time_utc.timestamp())))
        )
        if time_key in bucket.seen_time_keys:
            duplicates_skipped += 1
            continue

        bucket.seen_time_keys.add(time_key)
        bucket.points.append(
            DataPoint(
                time_utc=time_utc,
                jd=jd_val,
                mag=mag,
                mag_err=mag_err,
                source_file=file_path.name,
            )
        )
        points_added += 1

    if main_col_map is None:
        warnings.append(f"{file_path.name}: nessuna intestazione fotometrica valida trovata.")
    elif skipped_rows > 0:
        detail = f" (es. {first_skip_reason})" if first_skip_reason else ""
        warnings.append(
            f"{file_path.name}: saltate {skipped_rows} righe non valide/sature{detail}."
        )

    return points_added, duplicates_skipped


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def load_seestar_sub_folder(folder_path: str) -> FolderLoadResult:
    """Scan a ZWO Seestar `_sub` folder (or generic photometry CSV folder) and
    aggregate time-series photometry for target and reference/field stars.
    """
    folder = Path(folder_path)
    warnings: list[str] = []

    if not folder.exists() or not folder.is_dir():
        warnings.append(f"Cartella non trovata o non valida: {folder_path}")
        return FolderLoadResult(
            folder=str(folder),
            csv_files_found=0,
            csv_files_parsed=0,
            stars={},
            warnings=warnings,
        )

    csv_files = _discover_csv_files(folder)
    if not csv_files:
        warnings.append("Nessun file .csv trovato nella cartella selezionata.")
        return FolderLoadResult(
            folder=str(folder),
            csv_files_found=0,
            csv_files_parsed=0,
            stars={},
            warnings=warnings,
        )

    # Read files and process per-frame CSVs before summary CSVs so per-frame
    # measurements (which include reference stars) take precedence on duplicates.
    loaded_files: list[tuple[bool, Path, str]] = []
    for fpath in csv_files:
        try:
            text = _read_text_safe(fpath)
        except OSError as exc:
            warnings.append(f"{fpath.name}: impossibile leggere il file ({exc}).")
            continue
        is_pf = _is_likely_per_frame_file(fpath, text)
        loaded_files.append((is_pf, fpath, text))

    loaded_files.sort(key=lambda item: (0 if item[0] else 1, item[1].name.lower()))

    bucket_index = _BucketIndex()
    csv_files_parsed = 0
    total_duplicates = 0

    for _is_pf, fpath, text in loaded_files:
        added, dups = _parse_single_csv(fpath, text, bucket_index, warnings)
        total_duplicates += dups
        if added > 0:
            csv_files_parsed += 1

    if total_duplicates > 0:
        warnings.append(
            f"Ignorati {total_duplicates} punti duplicati (stessa stella e stesso istante tra file riepilogativi e singoli frame)."
        )

    # Keep only non-empty star series, sort each chronologically
    non_empty = [b for b in bucket_index.buckets if b.points]
    for b in non_empty:
        b.points.sort(key=lambda p: (p.time_utc, p.jd if p.jd is not None else 0.0, p.source_file))

    # Order: target star(s) first (by point count desc), then reference/other stars (by point count desc)
    non_empty.sort(key=lambda b: (0 if b.is_target else 1, -len(b.points), b.star_id.lower()))

    stars: dict[str, StarSeries] = {}
    for b in non_empty:
        key = b.star_id
        if key in stars:
            suffix = 2
            while f"{key} #{suffix}" in stars:
                suffix += 1
            key = f"{key} #{suffix}"
        stars[key] = StarSeries(
            star_id=key,
            is_target=b.is_target,
            points=b.points,
            ra=b.mean_ra,
            dec=b.mean_dec,
            is_reference=b.is_reference,
        )

    return FolderLoadResult(
        folder=str(folder),
        csv_files_found=len(csv_files),
        csv_files_parsed=csv_files_parsed,
        stars=stars,
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# Frame-by-frame differential & local-ensemble recalculation
# ---------------------------------------------------------------------------


def _point_frame_key(p: DataPoint) -> tuple[str, int]:
    if p.jd is not None:
        return ("jd", round(p.jd * 100000))
    return ("utc", int(round(p.time_utc.timestamp())))


def _median(values: Sequence[float]) -> float:
    s = sorted(values)
    n = len(s)
    mid = n // 2
    if n % 2 == 1:
        return s[mid]
    return 0.5 * (s[mid - 1] + s[mid])


def compute_differential_series(target: StarSeries, comp: StarSeries) -> StarSeries:
    """Ricalcola fotogramma per fotogramma la magnitudine di `target` usando
    una singola stella di confronto `comp`:
        m_corr(t) = m_target(t) - (m_comp(t) - median(m_comp))
    """
    comp_by_frame = {_point_frame_key(p): p for p in comp.points}
    matched: list[tuple[DataPoint, DataPoint]] = []
    for tp in target.points:
        cp = comp_by_frame.get(_point_frame_key(tp))
        if cp is not None:
            matched.append((tp, cp))

    if not matched:
        return StarSeries(
            star_id=f"{target.star_id} [diff: {comp.star_id}]",
            is_target=target.is_target,
            points=[],
            ra=target.ra,
            dec=target.dec,
            is_reference=target.is_reference,
        )

    comp_med = _median([cp.mag for _, cp in matched])
    corr_points: list[DataPoint] = []
    for tp, cp in matched:
        corr_mag = tp.mag - (cp.mag - comp_med)
        if tp.mag_err is not None and cp.mag_err is not None:
            corr_err: float | None = math.hypot(tp.mag_err, cp.mag_err)
        else:
            corr_err = tp.mag_err
        corr_points.append(
            DataPoint(
                time_utc=tp.time_utc,
                jd=tp.jd,
                mag=corr_mag,
                mag_err=corr_err,
                source_file=tp.source_file,
            )
        )

    return StarSeries(
        star_id=f"{target.star_id} [diff: {comp.star_id}]",
        is_target=target.is_target,
        points=corr_points,
        ra=target.ra,
        dec=target.dec,
        is_reference=target.is_reference,
    )


def compute_local_ensemble_series(
    target: StarSeries,
    all_stars: dict[str, StarSeries],
    max_stars: int = 8,
    max_dist_arcmin: float = 30.0,
) -> tuple[StarSeries, list[str]]:
    """Ricalcola fotogramma per fotogramma la magnitudine di `target` usando
    l'ensemble locale delle stelle costanti più vicine sul sensore:
        dzp(t) = median_i(m_i(t) - median(m_i))
        m_corr(t) = m_target(t) - dzp(t)
    Restituisce (StarSeries corretta, lista degli ID delle stelle usate).
    """
    if not target.points:
        return target, []

    target_keys = {_point_frame_key(p) for p in target.points}
    min_shared = max(2, int(0.65 * len(target_keys)))

    scored: list[tuple[float, float, str, dict[tuple[str, int], float], float]] = []
    for sid, s in all_stars.items():
        if sid == target.star_id or s.is_target:
            continue
        if len(s.points) < min_shared:
            continue
        fmap = {_point_frame_key(p): p.mag for p in s.points}
        shared_mags = [fmap[k] for k in target_keys if k in fmap]
        if len(shared_mags) < min_shared:
            continue

        med_m = _median(shared_mags)
        # Prefer unsaturated, well-exposed stars (not extreme bright/faint)
        brightness_pen = 0.0 if (7.5 <= med_m <= 13.5) else 15.0
        if target.ra is not None and target.dec is not None and s.ra is not None and s.dec is not None:
            dist_arcmin = _ang_dist_arcsec(target.ra, target.dec, s.ra, s.dec) / 60.0
        else:
            dist_arcmin = 0.0 if s.is_reference else 10.0

        scored.append((dist_arcmin, brightness_pen, sid, fmap, med_m))

    # Prefer stars within max_dist_arcmin; fall back to nearest overall if fewer than 3
    within = [c for c in scored if c[0] <= max_dist_arcmin]
    pool = within if len(within) >= 3 else scored
    pool.sort(key=lambda c: (c[0] + c[1], -len(c[3])))
    chosen = pool[:max_stars]

    if not chosen:
        return target, []

    used_ids = [c[2] for c in chosen]
    corr_points: list[DataPoint] = []
    for tp in target.points:
        tk = _point_frame_key(tp)
        resids = [fmap[tk] - med_m for _d, _bp, _sid, fmap, med_m in chosen if tk in fmap]
        if not resids:
            continue
        dzp = _median(resids)
        corr_points.append(
            DataPoint(
                time_utc=tp.time_utc,
                jd=tp.jd,
                mag=tp.mag - dzp,
                mag_err=tp.mag_err,
                source_file=tp.source_file,
            )
        )

    label = f"{target.star_id} [ensemble locale: {len(used_ids)} stelle]"
    return (
        StarSeries(
            star_id=label,
            is_target=target.is_target,
            points=corr_points,
            ra=target.ra,
            dec=target.dec,
            is_reference=target.is_reference,
        ),
        used_ids,
    )
