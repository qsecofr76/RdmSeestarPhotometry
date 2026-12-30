"""Interfaccia grafica PyQt6 per RDM Seestar Photometry."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sys

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpacerItem,
    QVBoxLayout,
    QWidget,
)

from csv_parser import (
    FolderLoadResult,
    StarSeries,
    _ang_dist_arcsec,
    compute_differential_series,
    compute_local_ensemble_series,
    load_seestar_sub_folder,
)
from pdf_export import (
    compute_star_stats,
    export_light_curve_pdf,
    format_duration_it,
    plot_star_series,
)

APP_TITLE = "RDM Seestar Photometry"

STYLESHEET = """
QMainWindow {
    background-color: #070b14;
}
QWidget {
    font-family: "Segoe UI", Arial, sans-serif;
    color: #e2e8f0;
    background-color: transparent;
}
QStatusBar {
    background-color: #0b1120;
    color: #94a3b8;
    border-top: 1px solid #1e293b;
}
QToolTip {
    background-color: #0f172a;
    color: #f8fafc;
    border: 1px solid #22d3ee;
    padding: 5px 8px;
    border-radius: 4px;
}
QMessageBox {
    background-color: #0f172a;
    color: #f1f5f9;
}
QMessageBox QLabel {
    color: #f1f5f9;
}
QMessageBox QPushButton {
    background-color: #1e293b;
    color: #f8fafc;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 6px 16px;
    min-width: 72px;
}
QMessageBox QPushButton:hover {
    border-color: #22d3ee;
    background-color: #0f172a;
}
QFrame#TopBar {
    background-color: #0b1120;
    border-bottom: 1px solid #1e293b;
}
QFrame#SidePanel, QFrame#PlotPanel {
    background-color: #0f172a;
    border: 1px solid #1e293b;
    border-radius: 10px;
}
QPushButton#PrimaryButton {
    background-color: #0891b2;
    color: #ffffff;
    border: 1px solid #22d3ee;
    border-radius: 8px;
    padding: 9px 18px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#PrimaryButton:hover {
    background-color: #06b6d4;
    border-color: #67e8f9;
}
QPushButton#PrimaryButton:pressed {
    background-color: #0e7490;
}
QPushButton#SecondaryButton {
    background-color: #1e293b;
    color: #e2e8f0;
    border: 1px solid #38bdf8;
    border-radius: 8px;
    padding: 9px 14px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#SecondaryButton:hover {
    background-color: #0f172a;
    border-color: #67e8f9;
    color: #ffffff;
}
QPushButton#SecondaryButton:pressed {
    background-color: #0b1120;
}
QPushButton#ExportButton {
    background-color: #059669;
    color: #ffffff;
    border: 1px solid #34d399;
    border-radius: 8px;
    padding: 11px 16px;
    font-size: 13.5px;
    font-weight: 600;
}
QPushButton#ExportButton:hover {
    background-color: #10b981;
    border-color: #6ee7b7;
}
QPushButton#ExportButton:pressed {
    background-color: #047857;
}
QPushButton#ExportButton:disabled {
    background-color: #1e293b;
    border-color: #334155;
    color: #64748b;
}
QComboBox {
    background-color: #111827;
    color: #f8fafc;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 7px 10px;
    font-size: 13px;
    min-height: 20px;
}
QComboBox:hover {
    border-color: #22d3ee;
}
QComboBox:focus {
    border-color: #38bdf8;
}
QComboBox:disabled {
    background-color: #0b1120;
    color: #64748b;
    border-color: #1e293b;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background-color: #0b1120;
    color: #f8fafc;
    border: 1px solid #22d3ee;
    selection-background-color: #0e7490;
    selection-color: #ffffff;
    outline: none;
    padding: 4px;
}
QComboBox QAbstractItemView::item {
    min-height: 26px;
    padding: 4px 10px;
    color: #f8fafc;
    background-color: #0b1120;
}
QComboBox QAbstractItemView::item:hover {
    background-color: #1e293b;
    color: #67e8f9;
}
QComboBox QAbstractItemView::item:selected {
    background-color: #0e7490;
    color: #ffffff;
}
QGroupBox {
    font-size: 12.5px;
    font-weight: 600;
    color: #38bdf8;
    border: 1px solid #1e293b;
    border-radius: 8px;
    margin-top: 10px;
    padding-top: 12px;
    background-color: #111827;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 6px;
    color: #38bdf8;
}
QCheckBox {
    font-size: 12.5px;
    spacing: 8px;
    color: #e2e8f0;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #475569;
    background-color: #0b1120;
}
QCheckBox::indicator:hover {
    border-color: #22d3ee;
}
QCheckBox::indicator:checked {
    background-color: #06b6d4;
    border-color: #67e8f9;
}
QCheckBox:disabled {
    color: #64748b;
}
QCheckBox::indicator:disabled {
    background-color: #0f172a;
    border-color: #1e293b;
}
QLabel#FolderSummary {
    font-size: 13px;
    color: #cbd5e1;
}
QLabel#SectionLabel {
    font-size: 13px;
    font-weight: 600;
    color: #38bdf8;
}
QLabel#StatValue {
    font-size: 12.5px;
    font-weight: 600;
    color: #f8fafc;
}
QLabel#StatKey {
    font-size: 12px;
    color: #94a3b8;
}
QLineEdit {
    background-color: #0b1120;
    color: #f8fafc;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 5px 8px;
    font-size: 12.5px;
}
QLineEdit:focus {
    border-color: #22d3ee;
}
QLineEdit:disabled {
    background-color: #0f172a;
    color: #64748b;
    border-color: #1e293b;
}
QScrollBar:vertical {
    background: #0b1120;
    width: 8px;
    border-radius: 4px;
}
QScrollBar::handle:vertical {
    background: #334155;
    border-radius: 4px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: #22d3ee;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QToolBar {
    background-color: #111827;
    border: 1px solid #1e293b;
    border-radius: 6px;
    spacing: 4px;
    padding: 2px 4px;
}
QToolBar QToolButton {
    background-color: #e2e8f0;
    border: 1px solid #334155;
    border-radius: 4px;
    padding: 3px;
}
QToolBar QToolButton:hover {
    background-color: #67e8f9;
    border-color: #22d3ee;
}
QToolBar QToolButton:checked {
    background-color: #22d3ee;
}
"""


def parse_transit_time_input(
    text: str,
    ref_start_utc: datetime,
    ref_end_utc: datetime,
    as_local: bool,
) -> datetime | None:
    """Converte un orario inserito dall'utente (HH:MM, HH.MM, HH:MM:SS) in UTC
    scegliendo il giorno più vicino alla finestra di osservazione (gestisce la mezzanotte)."""
    raw = text.strip()
    if not raw:
        return None
    m = re.match(r"^(\d{1,2})[:.](\d{2})(?:[:.](\d{2}))?$", raw)
    if not m:
        return None
    hh, mm = int(m.group(1)), int(m.group(2))
    ss = int(m.group(3)) if m.group(3) else 0
    if not (0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59):
        return None

    s_utc = ref_start_utc.replace(tzinfo=timezone.utc) if ref_start_utc.tzinfo is None else ref_start_utc.astimezone(timezone.utc)
    e_utc = ref_end_utc.replace(tzinfo=timezone.utc) if ref_end_utc.tzinfo is None else ref_end_utc.astimezone(timezone.utc)
    mid_utc = s_utc + (e_utc - s_utc) / 2

    if as_local:
        local_tz = mid_utc.astimezone().tzinfo
        base_date = mid_utc.astimezone().date()
        candidates = [
            datetime(d.year, d.month, d.day, hh, mm, ss, tzinfo=local_tz).astimezone(timezone.utc)
            for d in (base_date - timedelta(days=1), base_date, base_date + timedelta(days=1))
        ]
    else:
        base_date = mid_utc.date()
        candidates = [
            datetime(d.year, d.month, d.day, hh, mm, ss, tzinfo=timezone.utc)
            for d in (base_date - timedelta(days=1), base_date, base_date + timedelta(days=1))
        ]

    return min(candidates, key=lambda dt: abs((dt - mid_utc).total_seconds()))


def sanitize_filename(name: str) -> str:
    """Rende una stringa sicura come nome file su Windows/Linux/macOS."""
    cleaned = re.sub(r'[<>:"/\\|?*\s]+', "_", name.strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_.")
    return cleaned or "stella"


class MainWindow(QMainWindow):
    """Finestra principale di RDM Seestar Photometry."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.resize(1240, 800)
        self.setMinimumSize(940, 620)

        self._load_result: FolderLoadResult | None = None
        self._last_dir: str = str(Path.home())
        self._user_show_errors: bool = True
        self._comp_mode: str = "__RAW__"
        self._cached_display_star: StarSeries | None = None
        self._ensemble_info: str = ""

        self._build_ui()
        self.setStyleSheet(STYLESHEET)
        self._draw_empty_plot()

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # --- Barra superiore ---
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(16, 12, 16, 12)
        top_layout.setSpacing(14)

        self.open_folder_button = QPushButton("Apri cartella Seestar (_sub)...")
        self.open_folder_button.setObjectName("PrimaryButton")
        self.open_folder_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_folder_button.clicked.connect(self._on_open_folder_clicked)
        top_layout.addWidget(self.open_folder_button)

        self.load_session_button = QPushButton("Carica salvataggio (.json)...")
        self.load_session_button.setObjectName("SecondaryButton")
        self.load_session_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.load_session_button.clicked.connect(self._on_load_session_clicked)
        top_layout.addWidget(self.load_session_button)

        self.folder_summary_label = QLabel(
            "Nessuna cartella selezionata — clicca su «Apri cartella Seestar (_sub)...» per iniziare."
        )
        self.folder_summary_label.setObjectName("FolderSummary")
        self.folder_summary_label.setWordWrap(True)
        self.folder_summary_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        top_layout.addWidget(self.folder_summary_label, stretch=1)

        root_layout.addWidget(top_bar)

        # --- Corpo principale (pannello sinistro + grafico a destra) ---
        body_container = QWidget()
        body_layout = QHBoxLayout(body_container)
        body_layout.setContentsMargins(14, 14, 14, 14)
        body_layout.setSpacing(14)

        # Pannello sinistro: area scorrevole per i controlli + pulsante PDF fisso in basso
        side_panel = QFrame()
        side_panel.setObjectName("SidePanel")
        side_panel.setFixedWidth(365)
        side_outer_layout = QVBoxLayout(side_panel)
        side_outer_layout.setContentsMargins(10, 12, 10, 12)
        side_outer_layout.setSpacing(10)

        side_scroll = QScrollArea()
        side_scroll.setWidgetResizable(True)
        side_scroll.setFrameShape(QFrame.Shape.NoFrame)
        side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        side_scroll.setStyleSheet("QScrollArea { background: transparent; }")

        side_content = QWidget()
        side_content.setStyleSheet("background: transparent;")
        side_layout = QVBoxLayout(side_content)
        side_layout.setContentsMargins(4, 2, 6, 4)
        side_layout.setSpacing(10)

        obj_label = QLabel("Nome oggetto / esopianeta:")
        obj_label.setObjectName("SectionLabel")
        side_layout.addWidget(obj_label)

        self.object_name_edit = QLineEdit()
        self.object_name_edit.setPlaceholderText("es. WASP-11 b")
        self.object_name_edit.setEnabled(False)
        self.object_name_edit.textChanged.connect(self._on_options_changed)
        side_layout.addWidget(self.object_name_edit)

        star_label = QLabel("Seleziona stella:")
        star_label.setObjectName("SectionLabel")
        side_layout.addWidget(star_label)

        self.star_combo = QComboBox()
        self.star_combo.setEnabled(False)
        self.star_combo.setPlaceholderText("Nessuna stella caricata")
        self.star_combo.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self.star_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.star_combo.view().setMinimumWidth(480)
        self.star_combo.currentIndexChanged.connect(self._on_star_changed)
        side_layout.addWidget(self.star_combo)

        comp_label = QLabel("Ricalcolo / Confronto:")
        comp_label.setObjectName("SectionLabel")
        side_layout.addWidget(comp_label)

        self.comp_combo = QComboBox()
        self.comp_combo.setEnabled(False)
        self.comp_combo.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self.comp_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.comp_combo.view().setMinimumWidth(480)
        self.comp_combo.addItem("Nessuno (grezza Seestar)", userData="__RAW__")
        self.comp_combo.currentIndexChanged.connect(self._on_comp_changed)
        side_layout.addWidget(self.comp_combo)

        self.comp_info_label = QLabel("")
        self.comp_info_label.setObjectName("StatKey")
        self.comp_info_label.setWordWrap(True)
        self.comp_info_label.setVisible(False)
        side_layout.addWidget(self.comp_info_label)

        # Box statistiche
        stats_group = QGroupBox("Statistiche stella")
        stats_form = QFormLayout(stats_group)
        stats_form.setContentsMargins(10, 10, 10, 10)
        stats_form.setSpacing(5)
        stats_form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        self._stat_labels: dict[str, QLabel] = {}
        stat_rows = [
            ("count", "Punti osservati:"),
            ("mag_mean", "Mag media:"),
            ("mag_std", "Dev. standard:"),
            ("mag_min", "Mag min (più luminosa):"),
            ("mag_max", "Mag max (più debole):"),
            ("duration", "Durata osservazione:"),
        ]
        for key, label_text in stat_rows:
            k_lbl = QLabel(label_text)
            k_lbl.setObjectName("StatKey")
            v_lbl = QLabel("—")
            v_lbl.setObjectName("StatValue")
            v_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            stats_form.addRow(k_lbl, v_lbl)
            self._stat_labels[key] = v_lbl

        side_layout.addWidget(stats_group)

        # Box opzioni grafico
        options_group = QGroupBox("Opzioni grafico")
        options_layout = QVBoxLayout(options_group)
        options_layout.setContentsMargins(10, 10, 10, 10)
        options_layout.setSpacing(7)

        self.error_bars_checkbox = QCheckBox("Mostra barre di errore")
        self.error_bars_checkbox.setChecked(True)
        self.error_bars_checkbox.setEnabled(False)
        self.error_bars_checkbox.toggled.connect(self._on_error_bars_toggled)
        options_layout.addWidget(self.error_bars_checkbox)

        self.local_time_checkbox = QCheckBox("Mostra ora locale (fuso del PC)")
        self.local_time_checkbox.setChecked(False)
        self.local_time_checkbox.setEnabled(False)
        self.local_time_checkbox.toggled.connect(self._on_options_changed)
        options_layout.addWidget(self.local_time_checkbox)

        self.jd_axis_checkbox = QCheckBox("Asse X in Giorno Giuliano (JD)")
        self.jd_axis_checkbox.setChecked(False)
        self.jd_axis_checkbox.setEnabled(False)
        self.jd_axis_checkbox.toggled.connect(self._on_jd_toggled)
        options_layout.addWidget(self.jd_axis_checkbox)

        self.moving_avg_checkbox = QCheckBox("Mostra media mobile (trend)")
        self.moving_avg_checkbox.setChecked(False)
        self.moving_avg_checkbox.setEnabled(False)
        self.moving_avg_checkbox.toggled.connect(self._on_moving_avg_toggled)
        options_layout.addWidget(self.moving_avg_checkbox)

        ma_row = QHBoxLayout()
        ma_row.setContentsMargins(20, 0, 0, 0)
        ma_row.setSpacing(8)
        ma_lbl = QLabel("Finestra:")
        ma_lbl.setObjectName("StatKey")
        ma_row.addWidget(ma_lbl)
        self.ma_window_combo = QComboBox()
        for mins in (5, 10, 15, 20, 30, 45):
            self.ma_window_combo.addItem(f"{mins} min", userData=float(mins))
        self.ma_window_combo.setCurrentIndex(2)  # 15 min default
        self.ma_window_combo.setEnabled(False)
        self.ma_window_combo.currentIndexChanged.connect(self._on_options_changed)
        ma_row.addWidget(self.ma_window_combo, stretch=1)
        options_layout.addLayout(ma_row)

        self.zoom_trend_checkbox = QCheckBox("Amplifica asse Y (zoom sul trend)")
        self.zoom_trend_checkbox.setChecked(False)
        self.zoom_trend_checkbox.setEnabled(False)
        self.zoom_trend_checkbox.toggled.connect(self._on_options_changed)
        options_layout.addWidget(self.zoom_trend_checkbox)

        side_layout.addWidget(options_group)

        # Box orari attesi ingresso/uscita esopianeta
        self.transit_group = QGroupBox("Transito atteso (HH:MM UTC)")
        transit_layout = QFormLayout(self.transit_group)
        transit_layout.setContentsMargins(12, 10, 12, 10)
        transit_layout.setSpacing(6)

        self.ingress_edit = QLineEdit()
        self.ingress_edit.setPlaceholderText("es. 18:15")
        self.ingress_edit.setEnabled(False)
        self.ingress_edit.textChanged.connect(self._on_options_changed)
        in_lbl = QLabel("Ingresso:")
        in_lbl.setObjectName("StatKey")
        transit_layout.addRow(in_lbl, self.ingress_edit)

        self.egress_edit = QLineEdit()
        self.egress_edit.setPlaceholderText("es. 20:45")
        self.egress_edit.setEnabled(False)
        self.egress_edit.textChanged.connect(self._on_options_changed)
        eg_lbl = QLabel("Uscita:")
        eg_lbl.setObjectName("StatKey")
        transit_layout.addRow(eg_lbl, self.egress_edit)

        side_layout.addWidget(self.transit_group)

        side_layout.addSpacerItem(
            QSpacerItem(10, 10, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)
        )
        side_scroll.setWidget(side_content)
        side_outer_layout.addWidget(side_scroll, stretch=1)

        self.export_pdf_button = QPushButton("Esporta PDF...")
        self.export_pdf_button.setObjectName("ExportButton")
        self.export_pdf_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_pdf_button.setEnabled(False)
        self.export_pdf_button.clicked.connect(self.export_pdf)
        side_outer_layout.addWidget(self.export_pdf_button)

        body_layout.addWidget(side_panel)

        # Pannello destro: toolbar matplotlib + grafico
        plot_panel = QFrame()
        plot_panel.setObjectName("PlotPanel")
        plot_layout = QVBoxLayout(plot_panel)
        plot_layout.setContentsMargins(12, 10, 12, 12)
        plot_layout.setSpacing(6)

        self.figure = Figure(figsize=(8.0, 5.4), dpi=100, facecolor="#0f172a")
        self.ax = self.figure.add_subplot(111)
        self.ax.set_facecolor("#0f172a")
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.canvas.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )

        self.toolbar = NavigationToolbar2QT(self.canvas, self)
        plot_layout.addWidget(self.toolbar)
        plot_layout.addWidget(self.canvas, stretch=1)

        body_layout.addWidget(plot_panel, stretch=1)
        root_layout.addWidget(body_container, stretch=1)

        self.statusBar().showMessage("Pronto.")

    def _draw_empty_plot(self, message: str | None = None) -> None:
        self.ax.clear()
        self.ax.set_axis_off()
        text = (
            message
            or "Apri una cartella Seestar (_sub)\nper visualizzare la curva di luce."
        )
        self.ax.text(
            0.5,
            0.5,
            text,
            ha="center",
            va="center",
            fontsize=12.5,
            color="#94a3b8",
            transform=self.ax.transAxes,
        )
        self.figure.subplots_adjust(left=0.05, right=0.95, top=0.95, bottom=0.05)
        self.canvas.draw_idle()

    def _clear_stats(self) -> None:
        for lbl in self._stat_labels.values():
            lbl.setText("—")

    def _reset_ui_empty(self, plot_message: str | None = None) -> None:
        self._load_result = None
        self._cached_display_star = None
        self._ensemble_info = ""
        self.star_combo.blockSignals(True)
        self.star_combo.clear()
        self.star_combo.setEnabled(False)
        self.star_combo.blockSignals(False)

        self.comp_combo.blockSignals(True)
        self.comp_combo.clear()
        self.comp_combo.addItem("Nessuno (grezza Seestar)", userData="__RAW__")
        self.comp_combo.setEnabled(False)
        self.comp_combo.blockSignals(False)
        self.comp_info_label.setVisible(False)

        self.error_bars_checkbox.setEnabled(False)
        self.local_time_checkbox.setEnabled(False)
        self.jd_axis_checkbox.setEnabled(False)
        self.moving_avg_checkbox.setEnabled(False)
        self.ma_window_combo.setEnabled(False)
        self.zoom_trend_checkbox.setEnabled(False)
        self.ingress_edit.setEnabled(False)
        self.egress_edit.setEnabled(False)
        self.object_name_edit.setEnabled(False)
        self.export_pdf_button.setEnabled(False)
        self._clear_stats()
        self._draw_empty_plot(plot_message)

    def _on_open_folder_clicked(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            "Seleziona cartella Seestar (_sub)",
            self._last_dir,
            QFileDialog.Option.ShowDirsOnly,
        )
        if not folder:
            return
        self.load_folder(folder, show_dialogs=True)

    def load_folder(
        self, folder_path: str | Path, show_dialogs: bool = True
    ) -> FolderLoadResult | None:
        """Carica una cartella Seestar (_sub) e aggiorna l'interfaccia."""
        folder_str = str(Path(folder_path))
        if not Path(folder_str).is_dir():
            if show_dialogs:
                QMessageBox.warning(
                    self,
                    "Cartella non valida",
                    f"La cartella selezionata non esiste:\n{folder_str}",
                )
            return None

        self._last_dir = folder_str
        self.statusBar().showMessage("Lettura file CSV in corso...")
        QApplication.processEvents()

        try:
            result = load_seestar_sub_folder(folder_str)
        except Exception as exc:  # noqa: BLE001
            self._reset_ui_empty("Errore durante la lettura della cartella.")
            self.statusBar().showMessage("Errore nella lettura dei CSV.")
            if show_dialogs:
                QMessageBox.critical(
                    self,
                    "Errore di lettura",
                    f"Impossibile leggere i file fotometrici nella cartella:\n{exc}",
                )
            return None

        if result.csv_files_found == 0 or not result.stars:
            self._reset_ui_empty(
                "Nessun dato fotometrico valido trovato\nnella cartella selezionata."
            )
            folder_name = Path(folder_str).name or folder_str
            self.folder_summary_label.setText(
                f"Cartella: {folder_name}  ·  Nessun CSV fotometrico valido trovato"
            )
            self.statusBar().showMessage("Nessun file CSV valido trovato.")

            if show_dialogs:
                if result.csv_files_found == 0:
                    detail = (
                        "Nella cartella selezionata non è stato trovato alcun file .csv.\n\n"
                        "Suggerimento: seleziona la cartella *_sub creata da Seestar "
                        "che contiene i file Magnitude_*.csv."
                    )
                else:
                    warn_preview = "\n".join(result.warnings[:5])
                    detail = (
                        f"Sono stati trovati {result.csv_files_found} file CSV, "
                        "ma non è stato possibile estrarre alcuna curva di luce valida."
                    )
                    if warn_preview:
                        detail += f"\n\nDettagli:\n{warn_preview}"
                QMessageBox.warning(self, "Nessun dato trovato", detail)
            return result

        self._load_result = result
        folder_name = Path(result.folder).name or result.folder
        n_files = result.csv_files_parsed
        n_stars = len(result.stars)
        files_word = "file CSV letto" if n_files == 1 else "file CSV letti"
        stars_word = "stella trovata" if n_stars == 1 else "stelle trovate"
        self.folder_summary_label.setText(
            f"<b>{folder_name}</b>  —  {n_files} {files_word} · {n_stars} {stars_word}"
        )
        self.folder_summary_label.setToolTip(result.folder)

        self.star_combo.blockSignals(True)
        self.star_combo.clear()
        for star_id, series in result.stars.items():
            n_pts = len(series.points)
            pts_word = "punto" if n_pts == 1 else "punti"
            if series.is_target:
                display = f"★ Target: {series.star_id} ({n_pts} {pts_word})"
            else:
                display = f"{series.star_id} ({n_pts} {pts_word})"
            self.star_combo.addItem(display, userData=star_id)
        self.star_combo.setEnabled(True)
        self.star_combo.setCurrentIndex(0)
        self.star_combo.blockSignals(False)

        self.jd_axis_checkbox.setEnabled(True)
        self.local_time_checkbox.setEnabled(not self.jd_axis_checkbox.isChecked())
        self.moving_avg_checkbox.setEnabled(True)
        ma_on = self.moving_avg_checkbox.isChecked()
        self.ma_window_combo.setEnabled(ma_on)
        self.zoom_trend_checkbox.setEnabled(ma_on)
        self.ingress_edit.setEnabled(True)
        self.egress_edit.setEnabled(True)
        self.object_name_edit.setEnabled(True)
        self.export_pdf_button.setEnabled(True)

        self._on_star_changed(0)

        if result.warnings:
            self.statusBar().showMessage(
                f"Caricati {n_files} CSV ({len(result.warnings)} avvisi ignorati)."
            )
        else:
            self.statusBar().showMessage(
                f"Caricati {n_files} CSV · {n_stars} {stars_word}."
            )
        return result

    def current_star(self) -> StarSeries | None:
        """Restituisce la StarSeries attualmente selezionata nella combo box."""
        if self._load_result is None or self.star_combo.currentIndex() < 0:
            return None
        star_id = self.star_combo.currentData(Qt.ItemDataRole.UserRole)
        if not star_id:
            return None
        return self._load_result.stars.get(star_id)

    def select_star(self, star_id: str) -> bool:
        """Seleziona una stella per ID nella combo box."""
        for idx in range(self.star_combo.count()):
            if self.star_combo.itemData(idx, Qt.ItemDataRole.UserRole) == star_id:
                self.star_combo.setCurrentIndex(idx)
                return True
        return False

    def displayed_star(self) -> StarSeries | None:
        """Restituisce la StarSeries effettivamente visualizzata (grezza o ricalcolata)."""
        if self._cached_display_star is not None:
            return self._cached_display_star
        return self.current_star()

    def _populate_comp_combo(self, star: StarSeries) -> None:
        self.comp_combo.blockSignals(True)
        self.comp_combo.clear()
        self.comp_combo.addItem("Nessuno (grezza Seestar)", userData="__RAW__")

        if self._load_result is not None and len(self._load_result.stars) > 1:
            self.comp_combo.addItem(
                "★ Ensemble locale automatico (frame-by-frame)",
                userData="__ENSEMBLE__",
            )
            candidates: list[tuple[float, int, str, StarSeries]] = []
            for sid, other in self._load_result.stars.items():
                if sid == star.star_id:
                    continue
                if (
                    star.ra is not None
                    and star.dec is not None
                    and other.ra is not None
                    and other.dec is not None
                ):
                    dist_am = _ang_dist_arcsec(star.ra, star.dec, other.ra, other.dec) / 60.0
                else:
                    dist_am = 9999.0
                # Prefer stars with >= 50% of target's points
                low_cov = 0 if len(other.points) >= max(2, len(star.points) // 2) else 1
                candidates.append((dist_am + low_cov * 1000.0, -len(other.points), sid, other))
            candidates.sort(key=lambda x: (x[0], x[1]))

            for _score, _neg_n, sid, other in candidates[:60]:
                n_pts = len(other.points)
                if (
                    star.ra is not None
                    and star.dec is not None
                    and other.ra is not None
                    and other.dec is not None
                ):
                    dist_am = _ang_dist_arcsec(star.ra, star.dec, other.ra, other.dec) / 60.0
                    label = f"{sid} ({dist_am:.1f}' · {n_pts} pt)"
                else:
                    label = f"{sid} ({n_pts} pt)"
                self.comp_combo.addItem(label, userData=sid)
            self.comp_combo.setEnabled(True)
        else:
            self.comp_combo.setEnabled(False)

        # Preserve __RAW__ or __ENSEMBLE__ selection across star switches
        target_mode = self._comp_mode if self._comp_mode in ("__RAW__", "__ENSEMBLE__") else "__RAW__"
        idx = self.comp_combo.findData(target_mode)
        self.comp_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.comp_combo.blockSignals(False)

    def _compute_displayed_star(self) -> StarSeries | None:
        raw_star = self.current_star()
        self._ensemble_info = ""
        if raw_star is None:
            self._cached_display_star = None
            self.comp_info_label.setVisible(False)
            return None

        mode = self.comp_combo.currentData(Qt.ItemDataRole.UserRole) or "__RAW__"
        self._comp_mode = mode

        if mode == "__RAW__" or self._load_result is None:
            self._cached_display_star = raw_star
            self.comp_info_label.setVisible(False)
            return raw_star

        if mode == "__ENSEMBLE__":
            corr, used_ids = compute_local_ensemble_series(raw_star, self._load_result.stars)
            self._cached_display_star = corr
            if used_ids:
                self._ensemble_info = f"Ricalcolo frame-by-frame su {len(used_ids)} stelle vicine."
                self.comp_info_label.setText(self._ensemble_info)
                self.comp_info_label.setVisible(True)
            else:
                self.comp_info_label.setText("Stelle vicine insufficienti: mostro curva grezza.")
                self.comp_info_label.setVisible(True)
            return corr

        comp = self._load_result.stars.get(mode)
        if comp is None:
            self._cached_display_star = raw_star
            self.comp_info_label.setVisible(False)
            return raw_star

        corr = compute_differential_series(raw_star, comp)
        self._cached_display_star = corr
        self.comp_info_label.setText(f"Differenziale rispetto a: {comp.star_id}")
        self.comp_info_label.setVisible(True)
        return corr

    def _on_star_changed(self, _index: int) -> None:
        self.star_combo.setToolTip(self.star_combo.currentText())
        star = self.current_star()
        if star is None:
            self._cached_display_star = None
            self._clear_stats()
            self._draw_empty_plot()
            return

        self._populate_comp_combo(star)
        self._refresh_displayed_star()

    def _on_comp_changed(self, _index: int) -> None:
        self.comp_combo.setToolTip(self.comp_combo.currentText())
        self._refresh_displayed_star()

    def _refresh_displayed_star(self) -> None:
        star = self._compute_displayed_star()
        if star is None:
            self._clear_stats()
            self._draw_empty_plot()
            return

        stats = compute_star_stats(star)
        if stats is None:
            self._clear_stats()
            self.error_bars_checkbox.setEnabled(False)
            self._draw_empty_plot("Nessun punto valido in comune per questa combinazione.")
            return

        # Aggiorna box statistiche
        self._stat_labels["count"].setText(str(stats.count))
        self._stat_labels["mag_mean"].setText(f"{stats.mag_mean:.3f} mag")
        self._stat_labels["mag_std"].setText(
            f"± {stats.mag_std:.3f} mag" if stats.mag_std is not None else "N/D"
        )
        self._stat_labels["mag_min"].setText(f"{stats.mag_min:.3f} mag")
        self._stat_labels["mag_max"].setText(f"{stats.mag_max:.3f} mag")
        self._stat_labels["duration"].setText(format_duration_it(stats.duration_seconds))

        # Checkbox barre di errore: attiva di default se la stella ha errori
        self.error_bars_checkbox.blockSignals(True)
        if stats.has_errors:
            self.error_bars_checkbox.setEnabled(True)
            self.error_bars_checkbox.setChecked(self._user_show_errors)
            self.error_bars_checkbox.setToolTip("")
        else:
            self.error_bars_checkbox.setChecked(False)
            self.error_bars_checkbox.setEnabled(False)
            self.error_bars_checkbox.setToolTip(
                "Nessuna barra di errore disponibile nei CSV per questa stella."
            )
        self.error_bars_checkbox.blockSignals(False)

        self.update_plot()

    def _on_error_bars_toggled(self, checked: bool) -> None:
        if self.error_bars_checkbox.isEnabled():
            self._user_show_errors = checked
        self.update_plot()

    def _on_jd_toggled(self, checked: bool) -> None:
        self.local_time_checkbox.setEnabled(not checked)
        self._update_transit_group_title()
        self.update_plot()

    def _update_transit_group_title(self) -> None:
        as_local = (
            not self.jd_axis_checkbox.isChecked()
            and self.local_time_checkbox.isEnabled()
            and self.local_time_checkbox.isChecked()
        )
        self.transit_group.setTitle(
            "Transito atteso (HH:MM locale)" if as_local else "Transito atteso (HH:MM UTC)"
        )

    def _current_transit_markers(
        self, star: StarSeries, as_local: bool
    ) -> tuple[datetime | None, datetime | None]:
        if not star.points:
            return None, None
        times = [p.time_utc for p in star.points]
        t_start, t_end = min(times), max(times)
        ingress = parse_transit_time_input(self.ingress_edit.text(), t_start, t_end, as_local)
        egress = parse_transit_time_input(self.egress_edit.text(), t_start, t_end, as_local)
        return ingress, egress

    def _on_moving_avg_toggled(self, checked: bool) -> None:
        self.ma_window_combo.setEnabled(checked)
        self.zoom_trend_checkbox.setEnabled(checked)
        self.update_plot()

    def _current_moving_avg_params(self) -> tuple[float, bool]:
        if self.moving_avg_checkbox.isEnabled() and self.moving_avg_checkbox.isChecked():
            mins = float(self.ma_window_combo.currentData(Qt.ItemDataRole.UserRole) or 15.0)
            zoom = self.zoom_trend_checkbox.isEnabled() and self.zoom_trend_checkbox.isChecked()
            return mins, zoom
        return 0.0, False

    def _on_options_changed(self) -> None:
        self._update_transit_group_title()
        self.update_plot()

    def update_plot(self) -> None:
        """Ridisegna il grafico matplotlib per la stella attualmente selezionata."""
        star = self.displayed_star()
        if star is None or not star.points:
            self._draw_empty_plot()
            return

        show_errors = (
            self.error_bars_checkbox.isEnabled() and self.error_bars_checkbox.isChecked()
        )
        use_jd = self.jd_axis_checkbox.isChecked()
        use_local_time = (
            not use_jd
            and self.local_time_checkbox.isEnabled()
            and self.local_time_checkbox.isChecked()
        )
        ma_mins, zoom_trend = self._current_moving_avg_params()
        ingress_utc, egress_utc = self._current_transit_markers(star, use_local_time)
        custom_name = self.object_name_edit.text().strip()
        plot_title = (
            f"Curva di luce — {custom_name} ({star.star_id})"
            if custom_name
            else None
        )

        plot_star_series(
            self.ax,
            star,
            show_errors=show_errors,
            use_jd=use_jd,
            title=plot_title,
            for_pdf=False,
            moving_avg_minutes=ma_mins,
            zoom_on_trend=zoom_trend,
            use_local_time=use_local_time,
            ingress_utc=ingress_utc,
            egress_utc=egress_utc,
            dark_mode=True,
        )
        self.figure.tight_layout(pad=1.6)
        self.canvas.draw_idle()

    def build_session_dict(self, pdf_path: Path | None = None) -> dict:
        """Costruisce il dizionario JSON con tutti i parametri correnti della sessione."""
        raw_star = self.current_star()
        ma_mins = float(self.ma_window_combo.currentData(Qt.ItemDataRole.UserRole) or 15.0)
        return {
            "app": APP_TITLE,
            "version": 1,
            "saved_at": datetime.now().isoformat(timespec="seconds"),
            "object_name": self.object_name_edit.text().strip(),
            "folder": self._load_result.folder if self._load_result else "",
            "star_id": raw_star.star_id if raw_star else "",
            "comp_mode": self.comp_combo.currentData(Qt.ItemDataRole.UserRole) or "__RAW__",
            "show_errors": bool(self._user_show_errors),
            "use_local_time": bool(self.local_time_checkbox.isChecked()),
            "use_jd": bool(self.jd_axis_checkbox.isChecked()),
            "moving_avg_enabled": bool(self.moving_avg_checkbox.isChecked()),
            "moving_avg_minutes": ma_mins,
            "zoom_on_trend": bool(self.zoom_trend_checkbox.isChecked()),
            "ingress": self.ingress_edit.text().strip(),
            "egress": self.egress_edit.text().strip(),
            "pdf_path": str(pdf_path) if pdf_path else "",
        }

    def save_session_json(
        self, json_path: str | Path, pdf_path: Path | None = None
    ) -> Path:
        """Salva i parametri correnti in un file JSON."""
        out = Path(json_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = self.build_session_dict(pdf_path=pdf_path)
        out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return out

    def _on_load_session_clicked(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Carica salvataggio sessione (.json)",
            self._last_dir,
            "Sessioni RDM (*.json)",
        )
        if not selected:
            return
        self.load_session_json(selected, show_dialogs=True)

    def load_session_json(
        self, json_path: str | Path, show_dialogs: bool = True
    ) -> bool:
        """Ripristina cartella, stella e tutte le opzioni da un file JSON salvato."""
        path = Path(json_path)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            if show_dialogs:
                QMessageBox.critical(
                    self,
                    "Errore caricamento salvataggio",
                    f"Impossibile leggere il file JSON:\n{exc}",
                )
            return False

        folder = str(data.get("folder") or "").strip()
        if not folder or not Path(folder).is_dir():
            if show_dialogs:
                QMessageBox.warning(
                    self,
                    "Cartella non trovata",
                    f"La cartella salvata nel JSON non esiste più:\n{folder}",
                )
            return False

        res = self.load_folder(folder, show_dialogs=show_dialogs)
        if res is None or not res.stars:
            return False

        # Ripristina nome oggetto
        self.object_name_edit.blockSignals(True)
        self.object_name_edit.setText(str(data.get("object_name") or ""))
        self.object_name_edit.blockSignals(False)

        # Ripristina stella selezionata
        saved_star_id = str(data.get("star_id") or "")
        if saved_star_id:
            self.select_star(saved_star_id)

        # Ripristina modalità confronto / ensemble
        saved_comp = str(data.get("comp_mode") or "__RAW__")
        comp_idx = self.comp_combo.findData(saved_comp)
        if comp_idx >= 0:
            self.comp_combo.setCurrentIndex(comp_idx)

        # Ripristina opzioni grafico e transito
        self._user_show_errors = bool(data.get("show_errors", True))
        self.error_bars_checkbox.blockSignals(True)
        if self.error_bars_checkbox.isEnabled():
            self.error_bars_checkbox.setChecked(self._user_show_errors)
        self.error_bars_checkbox.blockSignals(False)

        use_jd = bool(data.get("use_jd", False))
        use_local = bool(data.get("use_local_time", False))
        self.jd_axis_checkbox.blockSignals(True)
        self.jd_axis_checkbox.setChecked(use_jd)
        self.jd_axis_checkbox.blockSignals(False)
        self.local_time_checkbox.blockSignals(True)
        self.local_time_checkbox.setChecked(use_local)
        self.local_time_checkbox.setEnabled(not use_jd)
        self.local_time_checkbox.blockSignals(False)

        ma_on = bool(data.get("moving_avg_enabled", False))
        ma_mins = float(data.get("moving_avg_minutes", 15.0))
        zoom_on = bool(data.get("zoom_on_trend", False))
        self.moving_avg_checkbox.blockSignals(True)
        self.moving_avg_checkbox.setChecked(ma_on)
        self.moving_avg_checkbox.blockSignals(False)
        self.ma_window_combo.setEnabled(ma_on)
        self.zoom_trend_checkbox.setEnabled(ma_on)
        ma_idx = self.ma_window_combo.findData(ma_mins)
        if ma_idx >= 0:
            self.ma_window_combo.blockSignals(True)
            self.ma_window_combo.setCurrentIndex(ma_idx)
            self.ma_window_combo.blockSignals(False)
        self.zoom_trend_checkbox.blockSignals(True)
        self.zoom_trend_checkbox.setChecked(zoom_on)
        self.zoom_trend_checkbox.blockSignals(False)

        self.ingress_edit.blockSignals(True)
        self.ingress_edit.setText(str(data.get("ingress") or ""))
        self.ingress_edit.blockSignals(False)
        self.egress_edit.blockSignals(True)
        self.egress_edit.setText(str(data.get("egress") or ""))
        self.egress_edit.blockSignals(False)

        self._update_transit_group_title()
        self.update_plot()
        self.statusBar().showMessage(f"Salvataggio caricato: {path.name}")
        return True

    def export_pdf(self) -> Path | None:
        """Apre il dialogo di salvataggio ed esporta la curva di luce in PDF + JSON."""
        star = self.displayed_star()
        if star is None or not star.points or self._load_result is None:
            return None

        custom_name = self.object_name_edit.text().strip()
        base_name = sanitize_filename(custom_name or star.star_id)
        default_name = f"{base_name}_curva_di_luce.pdf"
        default_path = str(Path(self._load_result.folder) / default_name)

        selected_path, _ = QFileDialog.getSaveFileName(
            self,
            "Esporta curva di luce in PDF",
            default_path,
            "Documenti PDF (*.pdf)",
        )
        if not selected_path:
            return None

        if not selected_path.lower().endswith(".pdf"):
            selected_path += ".pdf"

        folder_name = Path(self._load_result.folder).name or self._load_result.folder
        show_errors = (
            self.error_bars_checkbox.isEnabled() and self.error_bars_checkbox.isChecked()
        )
        use_jd = self.jd_axis_checkbox.isChecked()
        use_local_time = (
            not use_jd
            and self.local_time_checkbox.isEnabled()
            and self.local_time_checkbox.isChecked()
        )
        ma_mins, zoom_trend = self._current_moving_avg_params()
        ingress_utc, egress_utc = self._current_transit_markers(star, use_local_time)

        try:
            saved = export_light_curve_pdf(
                star=star,
                folder_name=folder_name,
                output_path=selected_path,
                show_errors=show_errors,
                use_jd=use_jd,
                moving_avg_minutes=ma_mins,
                zoom_on_trend=zoom_trend,
                use_local_time=use_local_time,
                ingress_utc=ingress_utc,
                egress_utc=egress_utc,
                custom_name=custom_name or None,
            )
            json_saved = self.save_session_json(saved.with_suffix(".json"), pdf_path=saved)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(
                self,
                "Errore esportazione PDF",
                f"Impossibile salvare il file PDF:\n{exc}",
            )
            self.statusBar().showMessage("Errore durante l'esportazione PDF.")
            return None

        self.statusBar().showMessage(f"Esportati PDF e sessione JSON: {saved.name}")
        QMessageBox.information(
            self,
            "Esportazione completata",
            f"La curva di luce di «{custom_name or star.star_id}» è stata salvata in:\n{saved}\n\n"
            f"Parametri sessione salvati in:\n{json_saved}",
        )
        return saved


def main(argv: list[str] | None = None) -> int:
    """Punto di ingresso dell'applicazione desktop."""
    args = sys.argv[1:] if argv is None else argv
    app = QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    app.setFont(QFont("Segoe UI", 10))

    window = MainWindow()
    window.show()

    if args:
        initial_folder = args[0]
        window.load_folder(initial_folder, show_dialogs=True)

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
