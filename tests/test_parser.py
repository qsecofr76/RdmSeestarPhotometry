"""Comprehensive unit tests for csv_parser.py."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

# Ensure project root is importable regardless of pytest invocation directory
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from csv_parser import (
    DataPoint,
    FolderLoadResult,
    StarSeries,
    load_seestar_sub_folder,
)

SEESTAR_HEADER = (
    "Name,Type,RA,DEC,Valid Reference Stars,Reference magnitude,Mag(obs),Mag(err),"
    "X Axis,Y Axis,EXP,EXP start,EXP start(JD),EXP start(MJD),"
    "EXP end,EXP end(JD),EXP end(MJD),Is Variable,SNR"
)


def _seestar_row(
    *,
    name: str,
    star_type: str,
    ra: float,
    dec: float,
    ref_mag: str,
    mag: str | float,
    merr: str | float,
    utc_start: str,
    jd_start: float,
    utc_end: str,
    jd_end: float,
    is_var: str = "false",
    snr: float = 80.0,
) -> str:
    mag_s = f"{mag:.4f}" if isinstance(mag, float) else str(mag)
    merr_s = f"{merr:.4f}" if isinstance(merr, float) else str(merr)
    return (
        f"{name},{star_type},{ra:.6f},{dec:.6f},15,{ref_mag},{mag_s},{merr_s},"
        f"926.1,2063.4,20.0s,{utc_start},{jd_start:.6f},{jd_start - 2400000.5:.6f},"
        f"{utc_end},{jd_end:.6f},{jd_end - 2400000.5:.6f},{is_var},{snr:.1f}"
    )


def test_per_frame_seestar_multi_star_aggregation_and_ordering(tmp_path: Path) -> None:
    """Multiple per-frame CSVs with target (one frame unnamed) + reference stars with jitter."""
    # Frame 2 (later timestamp, earlier alphabetically to test chronological sorting)
    f2 = tmp_path / "Magnitude_09h 43m 46s +55° 57′ 14″_033254.csv"
    f2.write_text(
        "\n".join(
            [
                SEESTAR_HEADER,
                # Unnamed target in this frame (within ~2 arcsec of W Ursae Majoris)
                _seestar_row(
                    name="",
                    star_type="Non-reference star",
                    ra=145.9432,
                    dec=55.9541,
                    ref_mag="/",
                    mag=7.620,
                    merr=0.021,
                    utc_start="2026.11.16 03:32:54",
                    jd_start=2461360.647847,
                    utc_end="2026.11.16 03:33:14",
                    jd_end=2461360.648079,
                    is_var="true",
                ),
                # Ref A (present in all 3 frames, slight RA/Dec jitter)
                _seestar_row(
                    name="",
                    star_type="reference star",
                    ra=145.6202,
                    dec=56.1801,
                    ref_mag="8.615",
                    mag=8.590,
                    merr=0.015,
                    utc_start="2026.11.16 03:32:54",
                    jd_start=2461360.647847,
                    utc_end="2026.11.16 03:33:14",
                    jd_end=2461360.648079,
                ),
                # Ref B (present in 2 frames)
                _seestar_row(
                    name="",
                    star_type="reference star",
                    ra=143.9601,
                    dec=54.6902,
                    ref_mag="9.120",
                    mag=9.110,
                    merr=0.018,
                    utc_start="2026.11.16 03:32:54",
                    jd_start=2461360.647847,
                    utc_end="2026.11.16 03:33:14",
                    jd_end=2461360.648079,
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    # Frame 1 (earliest)
    f1 = tmp_path / "Magnitude_09h 43m 46s +55° 57′ 14″_033154.csv"
    f1.write_text(
        "\n".join(
            [
                SEESTAR_HEADER,
                _seestar_row(
                    name="W Ursae Majoris",
                    star_type="Non-reference star",
                    ra=145.9430,
                    dec=55.9540,
                    ref_mag="/",
                    mag=7.580,
                    merr=0.020,
                    utc_start="2026.11.16 03:31:54",
                    jd_start=2461360.647153,
                    utc_end="2026.11.16 03:32:14",
                    jd_end=2461360.647384,
                    is_var="true",
                ),
                _seestar_row(
                    name="",
                    star_type="reference star",
                    ra=145.6200,
                    dec=56.1800,
                    ref_mag="8.615",
                    mag=8.600,
                    merr=0.014,
                    utc_start="2026.11.16 03:31:54",
                    jd_start=2461360.647153,
                    utc_end="2026.11.16 03:32:14",
                    jd_end=2461360.647384,
                ),
                _seestar_row(
                    name="",
                    star_type="reference star",
                    ra=143.9600,
                    dec=54.6900,
                    ref_mag="9.120",
                    mag=9.130,
                    merr=0.019,
                    utc_start="2026.11.16 03:31:54",
                    jd_start=2461360.647153,
                    utc_end="2026.11.16 03:32:14",
                    jd_end=2461360.647384,
                ),
                # Ref C (present in only 1 frame)
                _seestar_row(
                    name="TYC 3812-100",
                    star_type="reference star",
                    ra=145.6700,
                    dec=55.6600,
                    ref_mag="10.200",
                    mag=10.210,
                    merr=0.030,
                    utc_start="2026.11.16 03:31:54",
                    jd_start=2461360.647153,
                    utc_end="2026.11.16 03:32:14",
                    jd_end=2461360.647384,
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    # Frame 3 (latest, only Target + Ref A)
    f3 = tmp_path / "Magnitude_09h 43m 46s +55° 57′ 14″_033354.csv"
    f3.write_text(
        "\n".join(
            [
                SEESTAR_HEADER,
                _seestar_row(
                    name="W Ursae Majoris",
                    star_type="Non-reference star",
                    ra=145.9429,
                    dec=55.9539,
                    ref_mag="/",
                    mag=7.650,
                    merr=0.022,
                    utc_start="2026.11.16 03:33:54",
                    jd_start=2461360.648542,
                    utc_end="2026.11.16 03:34:14",
                    jd_end=2461360.648773,
                    is_var="true",
                ),
                _seestar_row(
                    name="",
                    star_type="reference star",
                    ra=145.6199,
                    dec=56.1799,
                    ref_mag="8.615",
                    mag=8.605,
                    merr=0.015,
                    utc_start="2026.11.16 03:33:54",
                    jd_start=2461360.648542,
                    utc_end="2026.11.16 03:34:14",
                    jd_end=2461360.648773,
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    res = load_seestar_sub_folder(str(tmp_path))
    assert isinstance(res, FolderLoadResult)
    assert res.csv_files_found == 3
    assert res.csv_files_parsed == 3

    star_keys = list(res.stars.keys())
    assert len(star_keys) == 4
    # Target star must be first
    assert star_keys[0] == "W Ursae Majoris"
    target = res.stars["W Ursae Majoris"]
    assert isinstance(target, StarSeries)
    assert target.is_target is True
    assert len(target.points) == 3

    # Points must be sorted chronologically
    assert [p.mag for p in target.points] == [7.580, 7.620, 7.650]
    assert target.points[0].time_utc < target.points[1].time_utc < target.points[2].time_utc

    # Mid-exposure JD check on frame 1
    expected_jd_mid = 0.5 * (2461360.647153 + 2461360.647384)
    assert target.points[0].jd == pytest.approx(expected_jd_mid, abs=1e-6)
    assert target.points[0].time_utc.tzinfo == timezone.utc
    assert target.points[0].time_utc.year == 2026
    assert target.points[0].time_utc.month == 11
    assert target.points[0].time_utc.day == 16

    # Reference stars must follow target, ordered by point count descending: 3, 2, 1
    ref_counts = [len(res.stars[k].points) for k in star_keys[1:]]
    assert ref_counts == [3, 2, 1]
    assert all(res.stars[k].is_target is False for k in star_keys[1:])
    assert star_keys[-1] == "TYC 3812-100"


def test_refdata_section_with_and_without_header(tmp_path: Path) -> None:
    """Seestar CSV with refData: footer block containing reference star rows."""
    csv_file = tmp_path / "Magnitude_SZ_Lyn_20261101-234835.csv"
    csv_file.write_text(
        "\n".join(
            [
                SEESTAR_HEADER,
                _seestar_row(
                    name="SZ Lyncis",
                    star_type="Non-reference star",
                    ra=122.40188,
                    dec=44.47336,
                    ref_mag="/",
                    mag=9.150,
                    merr=0.035,
                    utc_start="2026.11.01 23:48:35",
                    jd_start=2461346.492072,
                    utc_end="2026.11.01 23:48:45",
                    jd_end=2461346.492188,
                    is_var="true",
                ),
                "refData:",
                "Name,RA,DEC,Reference magnitude,Mag(obs),Mag(err)",
                "HD 67890,122.500,44.500,9.500,9.512,0.014",
                ",122.600,44.550,10.100,10.088,0.022",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    res = load_seestar_sub_folder(str(tmp_path))
    assert res.csv_files_parsed == 1
    assert "SZ Lyncis" in res.stars
    assert res.stars["SZ Lyncis"].is_target is True
    assert "HD 67890" in res.stars
    assert res.stars["HD 67890"].is_target is False
    # refData rows without explicit timestamps should inherit frame's JD/UTC
    assert res.stars["HD 67890"].points[0].jd == pytest.approx(
        res.stars["SZ Lyncis"].points[0].jd, abs=1e-6
    )
    assert len(res.stars) == 3


def test_summary_and_per_frame_deduplication(tmp_path: Path) -> None:
    """When both summary CSV and per-frame CSVs exist, duplicate points are deduplicated."""
    # Per-frame CSV for frame 1
    pf = tmp_path / "Magnitude_SZ_Lyn_234835.csv"
    pf.write_text(
        "\n".join(
            [
                SEESTAR_HEADER,
                _seestar_row(
                    name="SZ Lyncis",
                    star_type="Non-reference star",
                    ra=122.40188,
                    dec=44.47336,
                    ref_mag="/",
                    mag=9.150,
                    merr=0.035,
                    utc_start="2026.11.01 23:48:35",
                    jd_start=2461346.492072,
                    utc_end="2026.11.01 23:48:45",
                    jd_end=2461346.492188,
                    is_var="true",
                ),
                _seestar_row(
                    name="",
                    star_type="reference star",
                    ra=122.500,
                    dec=44.500,
                    ref_mag="9.500",
                    mag=9.510,
                    merr=0.015,
                    utc_start="2026.11.01 23:48:35",
                    jd_start=2461346.492072,
                    utc_end="2026.11.01 23:48:45",
                    jd_end=2461346.492188,
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    # Summary CSV containing frame 1 (duplicate) + frame 2 (unique)
    summary = tmp_path / "Magnitude_SZ_Lyn.csv"
    summary.write_text(
        "\n".join(
            [
                SEESTAR_HEADER,
                _seestar_row(
                    name="SZ Lyncis",
                    star_type="Non-reference star",
                    ra=122.40188,
                    dec=44.47336,
                    ref_mag="/",
                    mag=9.150,
                    merr=0.035,
                    utc_start="2026.11.01 23:48:35",
                    jd_start=2461346.492072,
                    utc_end="2026.11.01 23:48:45",
                    jd_end=2461346.492188,
                    is_var="true",
                ),
                _seestar_row(
                    name="SZ Lyncis",
                    star_type="Non-reference star",
                    ra=122.40188,
                    dec=44.47336,
                    ref_mag="/",
                    mag=9.210,
                    merr=0.038,
                    utc_start="2026.11.01 23:49:35",
                    jd_start=2461346.492766,
                    utc_end="2026.11.01 23:49:45",
                    jd_end=2461346.492882,
                    is_var="true",
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    res = load_seestar_sub_folder(str(tmp_path))
    assert res.csv_files_found == 2
    assert len(res.stars["SZ Lyncis"].points) == 2
    # Frame 1 came from per-frame CSV (preferred), frame 2 from summary
    assert res.stars["SZ Lyncis"].points[0].source_file == pf.name
    assert res.stars["SZ Lyncis"].points[1].source_file == summary.name
    assert any("duplicati" in w.lower() for w in res.warnings)


def test_malformed_nan_zero_saturated_rows_skipped_with_warnings(tmp_path: Path) -> None:
    """Invalid magnitudes, NaN, 0, saturated flags, and reversed JD end are skipped gracefully."""
    bad_csv = tmp_path / "Magnitude_test_010000.csv"
    bad_csv.write_text(
        "\n".join(
            [
                "Name,Type,Mag(obs),Mag(err),EXP start(JD),EXP end(JD),Saturated,Flag,Valid",
                "V1,Non-reference star,10.50,0.02,2461346.500000,2461346.500116,false,OK,true",
                "V1,Non-reference star,NaN,0.02,2461346.501000,2461346.501116,false,OK,true",
                "V1,Non-reference star,0,0.02,2461346.502000,2461346.502116,false,OK,true",
                "V1,Non-reference star,99.99,0.02,2461346.503000,2461346.503116,false,OK,true",
                "V1,Non-reference star,10.52,0.02,2461346.504000,2461346.504116,true,OK,true",
                "V1,Non-reference star,10.53,0.02,2461346.505000,2461346.505116,false,SATURATED,true",
                "V1,Non-reference star,10.54,0.02,2461346.506000,2461346.506116,false,OK,false",
                # Reversed JD end < JD start
                "V1,Non-reference star,10.55,0.02,2461346.507000,2461346.506900,false,OK,true",
                # Valid row with missing/zero mag_err -> kept with mag_err=None
                "V1,Non-reference star,10.60,/,2461346.508000,2461346.508116,false,OK,true",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    # Also add an unrelated non-photometry CSV and an empty CSV
    (tmp_path / "random_notes.csv").write_text("ColA,ColB\nfoo,bar\n", encoding="utf-8")
    (tmp_path / "empty.csv").write_text("", encoding="utf-8")

    res = load_seestar_sub_folder(str(tmp_path))
    assert res.csv_files_found == 3
    assert res.csv_files_parsed == 1
    assert "V1" in res.stars
    pts = res.stars["V1"].points
    assert len(pts) == 2
    assert pts[0].mag == pytest.approx(10.50)
    assert pts[0].mag_err == pytest.approx(0.02)
    assert pts[1].mag == pytest.approx(10.60)
    assert pts[1].mag_err is None
    assert len(res.warnings) >= 3


def test_semicolon_bom_shuffled_and_headerless_legacy(tmp_path: Path) -> None:
    """Supports UTF-8 BOM, semicolon delimiter with decimal commas, shuffled headers, and headerless legacy rows."""
    semi = tmp_path / "shuffled_semi.csv"
    semi.write_text(
        "\ufeffMag(obs);EXP start(JD);Name;Type;Mag(err)\n"
        "8,45;2461346,500000;RR Lyr;Non-reference star;0,012\n",
        encoding="utf-8",
    )

    legacy = tmp_path / "legacy_headerless.csv"
    legacy.write_text(
        _seestar_row(
            name="RR Lyr",
            star_type="Non-reference star",
            ra=291.366,
            dec=42.784,
            ref_mag="/",
            mag=8.48,
            merr=0.015,
            utc_start="2026.11.01 23:59:00",
            jd_start=2461346.505000,
            utc_end="2026.11.01 23:59:10",
            jd_end=2461346.505116,
            is_var="true",
        )
        + "\n",
        encoding="utf-8",
    )

    res = load_seestar_sub_folder(str(tmp_path))
    assert res.csv_files_parsed == 2
    pts = res.stars["RR Lyr"].points
    assert len(pts) == 2
    assert pts[0].mag == pytest.approx(8.45)
    assert pts[0].mag_err == pytest.approx(0.012)
    assert pts[1].mag == pytest.approx(8.48)


def test_timestamp_fallbacks_utc_mjd_and_filename(tmp_path: Path) -> None:
    """Tests UTC string, MJD, filename YYYYMMDD-HHMMSS, and filename HHMMSS fallbacks."""
    # ISO UTC only
    (tmp_path / "iso_utc.csv").write_text(
        "star,time,mag,mag_err\n"
        "StarISO,2026-11-01T22:00:00Z,11.10,0.02\n"
        "StarISO,2026-11-01T22:05:00Z,11.20,0.02\n",
        encoding="utf-8",
    )

    # Filename full timestamp fallback (no time column in CSV)
    (tmp_path / "Magnitude_BetaLyr_20261101-230000.csv").write_text(
        "Name,Mag\nBeta Lyr,3.45\n",
        encoding="utf-8",
    )

    # Filename time-only fallback (_HHMMSS)
    (tmp_path / "Magnitude_GammaCas_010530.csv").write_text(
        "Name,Mag\nGamma Cas,2.15\n",
        encoding="utf-8",
    )

    res = load_seestar_sub_folder(str(tmp_path))
    assert res.csv_files_parsed == 3
    assert len(res.stars["StarISO"].points) == 2
    assert res.stars["StarISO"].points[0].time_utc == datetime(2026, 11, 1, 22, 0, 0, tzinfo=timezone.utc)
    assert res.stars["StarISO"].points[0].jd is not None

    assert res.stars["Beta Lyr"].points[0].time_utc == datetime(2026, 11, 1, 23, 0, 0, tzinfo=timezone.utc)
    assert res.stars["Beta Lyr"].points[0].jd is not None

    assert res.stars["Gamma Cas"].points[0].time_utc.hour == 1
    assert res.stars["Gamma Cas"].points[0].time_utc.minute == 5
    assert res.stars["Gamma Cas"].points[0].time_utc.second == 30
    assert res.stars["Gamma Cas"].points[0].jd is None


def test_immediate_subfolder_fallback_and_missing_folder(tmp_path: Path) -> None:
    """If selected folder has no CSVs, falls back to immediate *_sub subfolder."""
    sub = tmp_path / "SZ_Lyn_sub"
    sub.mkdir()
    (sub / "generic.csv").write_text(
        "jd,mag\n2461346.50,9.10\n2461346.51,9.15\n",
        encoding="utf-8",
    )

    res = load_seestar_sub_folder(str(tmp_path))
    assert res.csv_files_found == 1
    assert res.csv_files_parsed == 1
    assert len(res.stars) == 1
    only_star = next(iter(res.stars.values()))
    assert len(only_star.points) == 2

    # Non-existent folder handled gracefully
    missing = load_seestar_sub_folder(str(tmp_path / "does_not_exist"))
    assert missing.csv_files_found == 0
    assert missing.csv_files_parsed == 0
    assert missing.stars == {}
    assert len(missing.warnings) >= 1
