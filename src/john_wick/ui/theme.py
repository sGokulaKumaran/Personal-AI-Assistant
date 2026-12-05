"""The Continental visual palette, typography tokens, and Qt QSS stylesheets."""

from __future__ import annotations

PALETTE = {
    "bg_obsidian": "#0A0B0D",
    "bg_panel": "#121418",
    "bg_elevated": "#181B21",
    "border_gunmetal": "#26282E",
    "gold": "#D4AF37",
    "gold_bright": "#F5C451",
    "gold_dim": "#8E7324",
    "platinum": "#E5E7EB",
    "tungsten": "#9CA3AF",
    "emerald": "#10B981",
    "crimson": "#DC2626",
    "crimson_bright": "#EF4444",
    "crimson_bg": "#240A0D",
}

CONTINENTAL_QSS = """
QWidget {
    color: #E5E7EB;
    font-family: "Segoe UI Variable", "Segoe UI", sans-serif;
    font-size: 13px;
}

QMainWindow, QDialog {
    background-color: #0A0B0D;
}

QTabWidget::pane {
    border: 1px solid #26282E;
    background-color: #121418;
    border-radius: 8px;
    padding: 8px;
}

QTabBar::tab {
    background-color: #0E1014;
    color: #9CA3AF;
    border: 1px solid #26282E;
    border-bottom: none;
    padding: 8px 14px;
    margin-right: 4px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #121418;
    color: #D4AF37;
    border-color: #D4AF37;
}

QGroupBox {
    border: 1px solid #26282E;
    border-radius: 8px;
    margin-top: 14px;
    padding: 14px 12px 12px 12px;
    background-color: #121418;
    font-weight: 600;
    color: #D4AF37;
}

QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: #D4AF37;
}

QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {
    background-color: #0A0B0D;
    border: 1px solid #26282E;
    border-radius: 6px;
    padding: 6px 10px;
    color: #E5E7EB;
    selection-background-color: #D4AF37;
    selection-color: #0A0B0D;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus {
    border: 1px solid #D4AF37;
}

QPushButton {
    background-color: #181B21;
    border: 1px solid #2D3139;
    border-radius: 6px;
    padding: 7px 14px;
    color: #E5E7EB;
    font-weight: 600;
}

QPushButton:hover {
    border-color: #D4AF37;
    color: #F5C451;
}

QPushButton:pressed {
    background-color: #20242C;
}

QPushButton#GoldButton {
    background-color: #231D0B;
    border: 1px solid #D4AF37;
    color: #F5C451;
}

QPushButton#GoldButton:hover {
    background-color: #362C0E;
}

QPushButton#CrimsonButton {
    background-color: #2A0A0E;
    border: 1px solid #DC2626;
    color: #FCA5A5;
}

QPushButton#CrimsonButton:hover {
    background-color: #450E14;
    color: #FFFFFF;
}

QTableWidget {
    background-color: #0A0B0D;
    border: 1px solid #26282E;
    gridline-color: #1F2228;
    border-radius: 6px;
}

QHeaderView::section {
    background-color: #181B21;
    color: #D4AF37;
    border: none;
    border-bottom: 1px solid #26282E;
    padding: 6px 8px;
    font-weight: 600;
}

QCheckBox {
    spacing: 8px;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #3A3F4B;
    background-color: #0A0B0D;
}

QCheckBox::indicator:checked {
    background-color: #D4AF37;
    border-color: #F5C451;
}

QProgressBar {
    background-color: #0A0B0D;
    border: 1px solid #26282E;
    border-radius: 5px;
    text-align: center;
    color: #E5E7EB;
    height: 16px;
}

QProgressBar::chunk {
    background-color: #D4AF37;
    border-radius: 4px;
}
"""
