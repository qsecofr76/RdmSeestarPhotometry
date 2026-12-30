"""Esportazione in PDF e funzioni di grafico per RDM Seestar Photometry."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math
from pathlib import Path
import statistics
from typing import TYPE_CHECKING

import matplotlib.dates as mdates
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.ticker import FormatStrFormatter

if TYPE_CHECKING:
    from matplotlib.axes import Axes
    from csv_parser import DataPoint, StarSeries


@dataclass(frozen=True)
class StarStats:
    """Statistiche fotometriche sintetiche di una stella."""

    count: int
    mag_mean: float
    mag_std: float | None
    mag_min: float
    mag_max: float
    mag_amplitude: float
    start_utc: datetime
    end_utc: datetime
    duration_seconds: float
    has_errors: bool


def _to_naive_utc(dt: datetime) -> datetime:
    """Normalizza un datetime in UTC naive per la formattazione coerente su matplotlib."""
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _to_naive_local(dt: datetime) -> datetime:
    """Converte un datetime UTC nell'ora locale del sistema (naive per matplotlib)."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone().replace(tzinfo=None)


def _local_tz_label(dt: datetime) -> str:
    """Restituisce l'abbreviazione o offset UTC del fuso orario locale (es. UTC+1)."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    local_dt = dt.astimezone()
    offset = local_dt.utcoffset()
    if offset is None:
        return "locale"
    total_min = int(offset.total_seconds() // 60)
    sign = "+" if total_min >= 0 else "-"
    hh, mm = divmod(abs(total_min), 60)
    return f"UTC{sign}{hh}" if mm == 0 else f"UTC{sign}{hh}:{mm:02d}"


def _point_to_jd(pt: DataPoint) -> float:
    """Restituisce il Giorno Giuliano del punto, calcolandolo da time_utc se assente."""
    if pt.jd is not None and math.isfinite(pt.jd):
        return pt.jd
    dt_utc = _to_naive_utc(pt.time_utc).replace(tzinfo=timezone.utc)
    return 2440587.5 + dt_utc.timestamp() / 86400.0


def format_duration_it(seconds: float) -> str:
    """Formatta una durata in secondi in modo leggibile in italiano."""
    total_sec = max(0, int(round(seconds)))
    hours, rem = divmod(total_sec, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}h {minutes:02d}m"
    if minutes > 0:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


def compute_star_stats(star: StarSeries) -> StarStats | None:
    """Calcola le statistiche fotometriche principali per una serie temporale."""
    points = star.points
    if not points:
        return None

    mags = [p.mag for p in points]
    times = [_to_naive_utc(p.time_utc) for p in points]
    start_utc = min(times)
    end_utc = max(times)
    duration_seconds = max(0.0, (end_utc - start_utc).total_seconds())

    mag_mean = statistics.fmean(mags)
    mag_std = statistics.stdev(mags) if len(mags) >= 2 else None
    mag_min = min(mags)
    mag_max = max(mags)
    has_errors = any(
        p.mag_err is not None and math.isfinite(p.mag_err) and p.mag_err > 0
        for p in points
    )

    return StarStats(
        count=len(points),
        mag_mean=mag_mean,
        mag_std=mag_std,
        mag_min=mag_min,
        mag_max=mag_max,
        mag_amplitude=mag_max - mag_min,
        start_utc=start_utc,
        end_utc=end_utc,
        duration_seconds=duration_seconds,
        has_errors=has_errors,
    )


def compute_moving_average(
    points: list[DataPoint],
    window_minutes: float,
) -> tuple[list[datetime], list[float], list[float]]:
    """Calcola la media mobile robusta (finestra temporale centrata in minuti)
    con scarto degli outlier > 3 sigma MAD nella finestra.

    Restituisce (times_utc_naive, jds, ma_mags).
    """
    if not points or window_minutes <= 0:
        return [], [], []

    ordered = sorted(points, key=lambda p: _to_naive_utc(p.time_utc))
    times = [_to_naive_utc(p.time_utc) for p in ordered]
    ts = [t.timestamp() for t in times]
    jds = [_point_to_jd(p) for p in ordered]
    mags = [p.mag for p in ordered]

    half_w = 0.5 * window_minutes * 60.0
    n = len(ordered)
    ma_mags: list[float] = []
    left = 0
    right = 0

    for i in range(n):
        ti = ts[i]
        while left < n and ts[left] < ti - half_w:
            left += 1
        while right < n and ts[right] <= ti + half_w:
            right += 1

        win = mags[left:right]
        if len(win) >= 5:
            med = statistics.median(win)
            mad = statistics.median(abs(v - med) for v in win)
            sigma = 1.4826 * mad
            if sigma > 1e-6:
                thresh = max(0.03, 3.0 * sigma)
                clipped = [v for v in win if abs(v - med) <= thresh]
                if clipped:
                    win = clipped
        ma_mags.append(statistics.fmean(win))

    return times, jds, ma_mags


def plot_star_series(
    ax: Axes,
    star: StarSeries,
    show_errors: bool = True,
    use_jd: bool = False,
    title: str | None = None,
    for_pdf: bool = False,
    moving_avg_minutes: float = 0.0,
    zoom_on_trend: bool = False,
    use_local_time: bool = False,
    ingress_utc: datetime | None = None,
    egress_utc: datetime | None = None,
    dark_mode: bool = False,
) -> None:
    """Disegna la curva di luce di una stella su un oggetto Axes di matplotlib."""
    ax.clear()

    bg_color = "#0f172a" if dark_mode else "#ffffff"
    fg_title = "#f8fafc" if dark_mode else "#0f172a"
    fg_axis = "#cbd5e1" if dark_mode else "#334155"
    spine_color = "#334155" if dark_mode else "#94a3b8"
    grid_color = "#1e293b" if dark_mode else "#cbd5e1"
    legend_bg = "#111827" if dark_mode else "#f8fafc"
    legend_edge = "#334155" if dark_mode else "#e2e8f0"
    empty_fg = "#94a3b8" if dark_mode else "#64748b"

    ax.set_facecolor(bg_color)

    points = sorted(star.points, key=lambda p: _to_naive_utc(p.time_utc))
    if not points:
        ax.set_axis_off()
        ax.text(
            0.5,
            0.5,
            "Nessun dato fotometrico disponibile per questa stella.",
            ha="center",
            va="center",
            fontsize=11,
            color=empty_fg,
            transform=ax.transAxes,
        )
        return

    mags = [p.mag for p in points]
    has_valid_errors = any(
        p.mag_err is not None and math.isfinite(p.mag_err) and p.mag_err > 0
        for p in points
    )
    yerr = (
        [
            p.mag_err
            if (p.mag_err is not None and math.isfinite(p.mag_err) and p.mag_err > 0)
            else 0.0
            for p in points
        ]
        if (show_errors and has_valid_errors)
        else None
    )

    if use_jd:
        jds = [_point_to_jd(p) for p in points]
        jd_base = math.floor(min(jds))
        x_vals = [jd - jd_base for jd in jds]
        x_label = f"Giorno Giuliano (JD − {jd_base})"
    elif use_local_time:
        times = [_to_naive_local(p.time_utc) for p in points]
        x_vals = times
        start_t, end_t = times[0], times[-1]
        tz_lbl = _local_tz_label(points[0].time_utc)
        if start_t.date() == end_t.date():
            x_label = f"Ora locale {tz_lbl} ({start_t.strftime('%Y-%m-%d')})"
        else:
            x_label = (
                f"Data e Ora locale {tz_lbl} ({start_t.strftime('%Y-%m-%d')} → "
                f"{end_t.strftime('%Y-%m-%d')})"
            )
    else:
        times = [_to_naive_utc(p.time_utc) for p in points]
        x_vals = times
        start_t, end_t = times[0], times[-1]
        if start_t.date() == end_t.date():
            x_label = f"Ora UTC ({start_t.strftime('%Y-%m-%d')})"
        else:
            x_label = (
                f"Data e Ora UTC ({start_t.strftime('%Y-%m-%d')} → "
                f"{end_t.strftime('%Y-%m-%d')})"
            )

    if dark_mode:
        line_color = "#22d3ee" if star.is_target else "#34d399"
        marker_face = "#38bdf8" if star.is_target else "#2dd4bf"
        marker_edge = "#0f172a"
        err_color = "#64748b"
        ma_color = "#fb7185"
        mean_color = "#64748b"
        in_color = "#fb923c"
        eg_color = "#c084fc"
        span_color = "#fbbf24"
        span_alpha = 0.12
    else:
        line_color = "#1d4ed8" if star.is_target else "#0f766e"
        marker_face = "#2563eb" if star.is_target else "#14b8a6"
        marker_edge = "#ffffff"
        err_color = "#64748b"
        ma_color = "#dc2626"
        mean_color = "#94a3b8"
        in_color = "#ea580c"
        eg_color = "#7c3aed"
        span_color = "#fde68a"
        span_alpha = 0.22
    marker_size = 5.0 if for_pdf else 5.5

    has_ma = moving_avg_minutes > 0 and len(points) >= 3
    raw_alpha = 0.24 if (has_ma and zoom_on_trend) else (0.40 if has_ma else 0.95)
    raw_ms = 3.2 if has_ma else marker_size
    raw_lw = 0.5 if has_ma else 1.1

    if yerr is not None and not (has_ma and zoom_on_trend):
        ax.errorbar(
            x_vals,
            mags,
            yerr=yerr,
            fmt="o-" if not has_ma else "o",
            color=line_color,
            markerfacecolor=marker_face,
            markeredgecolor=marker_edge if not has_ma else "none",
            markeredgewidth=0.6,
            markersize=raw_ms,
            linewidth=raw_lw,
            ecolor=err_color,
            elinewidth=0.8,
            capsize=2.0,
            alpha=raw_alpha,
            label="Magnitudine osservata",
        )
    else:
        ax.plot(
            x_vals,
            mags,
            marker="o",
            linestyle="-" if not has_ma else "None",
            color=line_color,
            markerfacecolor=marker_face,
            markeredgecolor=marker_edge if not has_ma else "none",
            markeredgewidth=0.6,
            markersize=raw_ms,
            linewidth=raw_lw,
            alpha=raw_alpha,
            label="Punti grezzi",
        )

    ma_vals: list[float] = []
    if has_ma:
        ma_times, ma_jds, ma_vals = compute_moving_average(points, moving_avg_minutes)
        if use_jd:
            ma_x = [jd - jd_base for jd in ma_jds]
        elif use_local_time:
            ma_x = [_to_naive_local(t) for t in ma_times]
        else:
            ma_x = ma_times
        delta_mag = max(ma_vals) - min(ma_vals)
        flux_pct = (1.0 - 10.0 ** (-0.4 * delta_mag)) * 100.0
        win_lbl = f"{moving_avg_minutes:g} min"
        ax.plot(
            ma_x,
            ma_vals,
            color=ma_color,
            linewidth=2.4 if for_pdf else 2.6,
            alpha=0.98,
            zorder=5,
            label=f"Media mobile {win_lbl} (Δ={delta_mag:.3f} mag ≈ {flux_pct:.1f}%)",
        )

    # Linea di riferimento della magnitudine media
    mean_mag = statistics.fmean(mags)
    ax.axhline(
        mean_mag,
        color=mean_color,
        linestyle="--",
        linewidth=1.0,
        alpha=0.85,
        label=f"Media ({mean_mag:.3f} mag)",
    )

    # Linee verticali tratteggiate per ingresso / uscita attesi dell'esopianeta
    def _dt_to_plot_x(dt_utc: datetime):
        if use_jd:
            dt_aware = (
                dt_utc.replace(tzinfo=timezone.utc)
                if dt_utc.tzinfo is None
                else dt_utc.astimezone(timezone.utc)
            )
            jd_val = 2440587.5 + dt_aware.timestamp() / 86400.0
            return jd_val - jd_base
        if use_local_time:
            return _to_naive_local(dt_utc)
        return _to_naive_utc(dt_utc)

    def _dt_label(dt_utc: datetime) -> str:
        if use_local_time:
            return _to_naive_local(dt_utc).strftime("%H:%M")
        return _to_naive_utc(dt_utc).strftime("%H:%M UTC")

    x_in = _dt_to_plot_x(ingress_utc) if ingress_utc is not None else None
    x_eg = _dt_to_plot_x(egress_utc) if egress_utc is not None else None

    if x_in is not None and x_eg is not None:
        ax.axvspan(x_in, x_eg, color=span_color, alpha=span_alpha, zorder=0)
    if x_in is not None:
        ax.axvline(
            x_in,
            color=in_color,
            linestyle="--",
            linewidth=1.7,
            alpha=0.92,
            zorder=4,
            label=f"Ingresso atteso ({_dt_label(ingress_utc)})",
        )
    if x_eg is not None:
        ax.axvline(
            x_eg,
            color=eg_color,
            linestyle="--",
            linewidth=1.7,
            alpha=0.92,
            zorder=4,
            label=f"Uscita attesa ({_dt_label(egress_utc)})",
        )

    # Gestione margine Y (normale oppure amplificata sul trend della media mobile)
    if has_ma and zoom_on_trend and ma_vals:
        ma_min = min(ma_vals)
        ma_max = max(ma_vals)
        span = ma_max - ma_min
        pad = max(0.015, span * 0.45)
        ax.set_ylim(ma_min - pad, ma_max + pad)
    else:
        min_mag = min(mags)
        max_mag = max(mags)
        if math.isclose(min_mag, max_mag, abs_tol=1e-6):
            pad = 0.1
            if yerr is not None:
                pad = max(pad, max(yerr) * 2.0)
            ax.set_ylim(min_mag - pad, max_mag + pad)
        else:
            ax.margins(y=0.12)

    # Convenzione astronomica: stelle più luminose (magnitudine minore) in alto
    ax.invert_yaxis()

    # Asse Y secondario a destra: flusso relativo (%) rispetto alla magnitudine media (100%)
    def _mag_to_flux_pct(m):
        return 100.0 * (10.0 ** (-0.4 * (m - mean_mag)))

    def _flux_pct_to_mag(pct):
        import numpy as np

        arr = np.asarray(pct, dtype=float)
        safe = np.maximum(arr, 1e-6)
        return mean_mag - 2.5 * np.log10(safe / 100.0)

    sec_ax = ax.secondary_yaxis("right", functions=(_mag_to_flux_pct, _flux_pct_to_mag))
    sec_ax.set_ylabel("Flusso relativo (%)", fontsize=10, color=fg_axis, labelpad=8)
    sec_ax.yaxis.set_major_formatter(FormatStrFormatter("%.1f%%"))
    sec_ax.tick_params(colors=fg_axis, labelsize=9)
    sec_ax.spines["right"].set_color(spine_color)

    # Formattazione asse X
    if use_jd:
        ax.xaxis.set_major_formatter(FormatStrFormatter("%.4f"))
    else:
        span_hours = (
            (_to_naive_utc(points[-1].time_utc) - _to_naive_utc(points[0].time_utc)).total_seconds()
            / 3600.0
        )
        locator = mdates.AutoDateLocator(minticks=4, maxticks=10)
        if span_hours <= 24.0:
            formatter = mdates.DateFormatter("%H:%M")
        else:
            formatter = mdates.DateFormatter("%d/%m %H:%M")
        ax.xaxis.set_major_locator(locator)
        ax.xaxis.set_major_formatter(formatter)

    # Titolo e assi
    if title is None:
        prefix = "★ Target: " if star.is_target else "Stella: "
        title = f"Curva di luce — {prefix}{star.star_id}"
    ax.set_title(
        title,
        fontsize=12.5 if for_pdf else 12,
        fontweight="bold",
        color=fg_title,
        pad=10,
    )
    ax.set_xlabel(x_label, fontsize=10, color=fg_axis, labelpad=6)
    ax.set_ylabel("Magnitudine (mag)", fontsize=10, color=fg_axis, labelpad=6)

    ax.grid(True, which="major", linestyle=":", linewidth=0.75, color=grid_color, alpha=0.9)
    ax.set_facecolor(bg_color)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("bottom", "left"):
        ax.spines[spine].set_color(spine_color)
    ax.tick_params(colors=fg_axis, labelsize=9)

    leg = ax.legend(
        loc="best",
        frameon=True,
        facecolor=legend_bg,
        edgecolor=legend_edge,
        fontsize=8.5,
    )
    for txt in leg.get_texts():
        txt.set_color(fg_title)


def export_light_curve_pdf(
    star: StarSeries,
    folder_name: str,
    output_path: str | Path,
    show_errors: bool = True,
    use_jd: bool = False,
    moving_avg_minutes: float = 0.0,
    zoom_on_trend: bool = False,
    use_local_time: bool = False,
    ingress_utc: datetime | None = None,
    egress_utc: datetime | None = None,
    custom_name: str | None = None,
) -> Path:
    """Esporta la curva di luce in formato PDF A4 orizzontale ad alta risoluzione."""
    stats = compute_star_stats(star)
    if stats is None:
        raise ValueError("Nessun dato fotometrico disponibile per la stella selezionata.")

    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    display_name = (custom_name or "").strip() or star.star_id

    # A4 landscape (297 x 210 mm -> 11.69 x 8.27 pollici)
    fig = Figure(figsize=(11.69, 8.27), dpi=300, facecolor="#ffffff")

    # Intestazione pagina
    role_badge = "TARGET" if star.is_target else "STELLA DI CAMPO / RIFERIMENTO"
    fig.text(
        0.06,
        0.945,
        f"RDM Seestar Photometry — {display_name}",
        fontsize=16,
        fontweight="bold",
        color="#0f172a",
        va="top",
    )
    fig.text(
        0.94,
        0.942,
        role_badge,
        fontsize=9,
        fontweight="bold",
        color="#1d4ed8" if star.is_target else "#0f766e",
        ha="right",
        va="top",
        bbox=dict(
            boxstyle="round,pad=0.35",
            facecolor="#eff6ff" if star.is_target else "#f0fdfa",
            edgecolor="#bfdbfe" if star.is_target else "#99f6e4",
            linewidth=0.8,
        ),
    )

    period_str = (
        f"{stats.start_utc.strftime('%Y-%m-%d %H:%M:%S')} UTC  →  "
        f"{stats.end_utc.strftime('%Y-%m-%d %H:%M:%S')} UTC"
    )
    fig.text(
        0.06,
        0.902,
        f"Cartella: {folder_name}   |   Osservazione: {period_str}",
        fontsize=9.5,
        color="#475569",
        va="top",
    )

    # Grafico principale al centro (margine destro adeguato per l'asse % secondario)
    ax = fig.add_axes([0.08, 0.24, 0.82, 0.60])
    plot_title = (
        f"Curva di luce — {display_name} ({star.star_id})"
        if (custom_name or "").strip()
        else f"Curva di luce — {star.star_id}"
    )
    plot_star_series(
        ax,
        star,
        show_errors=show_errors,
        use_jd=use_jd,
        title=plot_title,
        for_pdf=True,
        moving_avg_minutes=moving_avg_minutes,
        zoom_on_trend=zoom_on_trend,
        use_local_time=use_local_time,
        ingress_utc=ingress_utc,
        egress_utc=egress_utc,
    )

    # Tabella riassuntiva delle statistiche in basso
    table_ax = fig.add_axes([0.06, 0.075, 0.88, 0.11])
    table_ax.set_axis_off()

    std_text = f"± {stats.mag_std:.4f}" if stats.mag_std is not None else "N/D"
    col_labels = [
        "Punti osservati",
        "Mag media",
        "Dev. standard",
        "Mag min (più luminosa)",
        "Mag max (più debole)",
        "Ampiezza (ΔMag)",
        "Durata",
    ]
    cell_values = [[
        str(stats.count),
        f"{stats.mag_mean:.4f} mag",
        std_text,
        f"{stats.mag_min:.4f} mag",
        f"{stats.mag_max:.4f} mag",
        f"{stats.mag_amplitude:.4f} mag",
        format_duration_it(stats.duration_seconds),
    ]]

    table = table_ax.table(
        cellText=cell_values,
        colLabels=col_labels,
        loc="center",
        cellLoc="center",
        colLoc="center",
    )
    table.auto_set_font_size(False)
    table.set_fontsize(9)
    table.scale(1.0, 1.55)

    for (row, _col), cell in table.get_celld().items():
        cell.set_edgecolor("#cbd5e1")
        cell.set_linewidth(0.7)
        if row == 0:
            cell.set_facecolor("#f1f5f9")
            cell.set_text_props(weight="bold", color="#1e293b")
        else:
            cell.set_facecolor("#ffffff")
            cell.set_text_props(color="#0f172a")

    # Piè di pagina
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    errors_note = (
        "Barre di errore: attive"
        if (show_errors and stats.has_errors)
        else "Barre di errore: non mostrate"
    )
    if use_jd:
        axis_note = "Asse X: Giorno Giuliano (JD)"
    elif use_local_time:
        axis_note = f"Asse X: Ora locale ({_local_tz_label(stats.start_utc)})"
    else:
        axis_note = "Asse X: Ora UTC"
    ma_note = ""
    if moving_avg_minutes > 0:
        zoom_txt = " + zoom Y" if zoom_on_trend else ""
        ma_note = f"  ·  Media mobile: {moving_avg_minutes:g} min{zoom_txt}"
    tr_parts: list[str] = []
    if ingress_utc is not None:
        lbl = _to_naive_local(ingress_utc).strftime("%H:%M") if use_local_time else _to_naive_utc(ingress_utc).strftime("%H:%M UTC")
        tr_parts.append(f"Ingresso {lbl}")
    if egress_utc is not None:
        lbl = _to_naive_local(egress_utc).strftime("%H:%M") if use_local_time else _to_naive_utc(egress_utc).strftime("%H:%M UTC")
        tr_parts.append(f"Uscita {lbl}")
    tr_note = f"  ·  Transito: {' / '.join(tr_parts)}" if tr_parts else ""
    fig.text(
        0.06,
        0.03,
        f"{axis_note}  ·  {errors_note}{ma_note}{tr_note}  ·  Asse Y destro: Flusso % (100% = media)",
        fontsize=8,
        color="#64748b",
        ha="left",
    )
    fig.text(
        0.94,
        0.03,
        f"Generato con RDM Seestar Photometry il {generated_at}",
        fontsize=8,
        color="#64748b",
        ha="right",
    )

    with PdfPages(out_path) as pdf:
        pdf.savefig(fig, dpi=300)
        info = pdf.infodict()
        info["Title"] = f"Curva di luce - {display_name}"
        info["Author"] = "RDM Seestar Photometry"
        info["Subject"] = f"Fotometria Seestar ({folder_name})"
        info["Creator"] = "RDM Seestar Photometry"

    return out_path
