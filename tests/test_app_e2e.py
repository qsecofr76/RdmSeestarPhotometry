"""End-to-end headless GUI and PDF export tests for RDM Seestar Photometry."""

from __future__ import annotations

import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

# Force offscreen Qt platform before importing PyQt6
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from PyQt6.QtWidgets import QApplication

from app import MainWindow
from pdf_export import export_light_curve_pdf

SEESTAR_HEADER = (
    "Name,Type,RA,DEC,Valid Reference Stars,Reference magnitude,Mag(obs),Mag(err),"
    "X Axis,Y Axis,EXP,EXP start,EXP start(JD),EXP start(MJD),"
    "EXP end,EXP end(JD),EXP end(MJD),Is Variable,SNR"
)


def _dt_to_jd(dt: datetime) -> float:
    return 2440587.5 + dt.timestamp() / 86400.0


def _seestar_row(
    *,
    name: str,
    star_type: str,
    ra: float,
    dec: float,
    ref_mag: str,
    mag: float,
    merr: float,
    start_dt: datetime,
    end_dt: datetime,
    is_var: str = "false",
    snr: float = 95.0,
) -> str:
    jd_start = _dt_to_jd(start_dt)
    jd_end = _dt_to_jd(end_dt)
    return (
        f"{name},{star_type},{ra:.6f},{dec:.6f},12,{ref_mag},{mag:.4f},{merr:.4f},"
        f"512.0,640.0,20.0s,{start_dt.strftime('%Y.%m.%d %H:%M:%S')},"
        f"{jd_start:.6f},{jd_start - 2400000.5:.6f},"
        f"{end_dt.strftime('%Y.%m.%d %H:%M:%S')},"
        f"{jd_end:.6f},{jd_end - 2400000.5:.6f},{is_var},{snr:.1f}"
    )


def _create_realistic_seestar_sub_dir(base_dir: Path, n_frames: int = 24) -> Path:
    """Create a realistic Seestar _sub directory with multiple Magnitude_*.csv files."""
    sub_dir = base_dir / "SZ_Lyn_sub"
    sub_dir.mkdir(parents=True, exist_ok=True)

    t0 = datetime(2026, 11, 16, 21, 0, 0, tzinfo=timezone.utc)
    for i in range(n_frames):
        start_dt = t0 + timedelta(minutes=5 * i)
        end_dt = start_dt + timedelta(seconds=20)
        phase = 2.0 * math.pi * (i / 18.0)

        # Target star (SZ Lyncis - pulsating Delta Scuti-like curve)
        target_mag = 9.35 - 0.24 * math.sin(phase) + 0.01 * math.cos(2 * phase)
        target_err = 0.015 + 0.004 * (i % 3)

        # Reference star 1 (stable)
        ref1_mag = 9.82 + 0.008 * math.sin(i * 0.7)
        ref1_err = 0.012

        # Reference star 2 (stable, present in most frames)
        rows = [
            SEESTAR_HEADER,
            _seestar_row(
                name="SZ Lyncis",
                star_type="Non-reference star",
                ra=122.40188,
                dec=44.47336,
                ref_mag="/",
                mag=target_mag,
                merr=target_err,
                start_dt=start_dt,
                end_dt=end_dt,
                is_var="true",
                snr=110.0,
            ),
            _seestar_row(
                name="TYC 2979-112",
                star_type="reference star",
                ra=122.51200,
                dec=44.51000,
                ref_mag="9.820",
                mag=ref1_mag,
                merr=ref1_err,
                start_dt=start_dt,
                end_dt=end_dt,
                snr=90.0,
            ),
        ]
        if i % 4 != 3:
            ref2_mag = 10.45 + 0.010 * math.cos(i * 0.5)
            rows.append(
                _seestar_row(
                    name="",
                    star_type="reference star",
                    ra=122.31000,
                    dec=44.42000,
                    ref_mag="10.450",
                    mag=ref2_mag,
                    merr=0.018,
                    start_dt=start_dt,
                    end_dt=end_dt,
                    snr=72.0,
                )
            )

        csv_path = sub_dir / f"Magnitude_SZ_Lyn_{start_dt.strftime('%H%M%S')}.csv"
        csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    return sub_dir


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_app_e2e_load_switch_plot_and_pdf_export(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Full headless E2E test: load _sub folder, switch stars, verify plot, export PDF."""
    sub_dir = _create_realistic_seestar_sub_dir(tmp_path, n_frames=24)

    window = MainWindow()
    window.show()
    qapp.processEvents()

    result = window.load_folder(sub_dir, show_dialogs=False)
    qapp.processEvents()

    assert result is not None
    assert result.csv_files_found == 24
    assert result.csv_files_parsed == 24
    assert len(result.stars) == 3

    # Combo box must be populated with all stars, target first
    assert window.star_combo.isEnabled()
    assert window.star_combo.count() == 3
    assert "SZ Lyncis" in window.star_combo.itemText(0)
    assert "★ Target:" in window.star_combo.itemText(0)

    current = window.current_star()
    assert current is not None
    assert current.star_id == "SZ Lyncis"
    assert current.is_target is True
    assert len(current.points) == 24

    # Verify inverted Y-axis on matplotlib plot (brighter = lower mag at top)
    ymin, ymax = window.ax.get_ylim()
    assert ymin > ymax, f"Expected inverted Y-axis (ymin > ymax), got ({ymin}, {ymax})"
    assert "SZ Lyncis" in window.ax.get_title()

    # Optional screenshot capture when requested via env var
    screenshot_out = os.environ.get("RDM_E2E_SCREENSHOT_PATH")
    if screenshot_out:
        window.canvas.draw()
        qapp.processEvents()
        out_img = Path(screenshot_out)
        out_img.parent.mkdir(parents=True, exist_ok=True)
        assert window.grab().save(str(out_img)), f"Failed to save screenshot to {out_img}"

    # Switch through every star in the combo box and verify plot updates without error
    for idx in range(window.star_combo.count()):
        window.star_combo.setCurrentIndex(idx)
        qapp.processEvents()
        star = window.current_star()
        assert star is not None
        assert star.star_id in window.ax.get_title()
        y0, y1 = window.ax.get_ylim()
        assert y0 > y1, "Y-axis must remain inverted after switching stars"

    # Toggle JD axis and error bars checkboxes
    window.star_combo.setCurrentIndex(0)
    qapp.processEvents()
    window.jd_axis_checkbox.setChecked(True)
    qapp.processEvents()
    assert "JD" in window.ax.get_xlabel()

    window.error_bars_checkbox.setChecked(False)
    qapp.processEvents()
    window.error_bars_checkbox.setChecked(True)
    window.jd_axis_checkbox.setChecked(False)
    qapp.processEvents()
    assert "UTC" in window.ax.get_xlabel()

    # Export real PDF and validate file header and size
    pdf_path = tmp_path / "SZ_Lyncis_curva_di_luce.pdf"
    exported = export_light_curve_pdf(
        star=window.current_star(),
        folder_name=sub_dir.name,
        output_path=pdf_path,
        show_errors=True,
        use_jd=False,
    )
    assert exported.exists()
    pdf_bytes = exported.read_bytes()
    assert pdf_bytes.startswith(b"%PDF-"), "Exported file does not start with %PDF-"
    assert len(pdf_bytes) > 5 * 1024, f"Expected PDF > 5 KB, got {len(pdf_bytes)} bytes"

    # Also verify JD-mode PDF export
    pdf_jd_path = tmp_path / "SZ_Lyncis_curva_di_luce_jd.pdf"
    exported_jd = export_light_curve_pdf(
        star=window.current_star(),
        folder_name=sub_dir.name,
        output_path=pdf_jd_path,
        show_errors=True,
        use_jd=True,
    )
    assert exported_jd.exists()
    assert exported_jd.read_bytes().startswith(b"%PDF-")
    assert exported_jd.stat().st_size > 5 * 1024

    window.close()
    qapp.processEvents()
