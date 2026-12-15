"""Тёмная тема Астрала (QSS)."""

BG = "#0b0f14"
BG2 = "#0f141b"
CARD = "#131a23"
CARD_HOVER = "#182230"
BORDER = "#1f2a37"
TEXT = "#e6edf3"
MUTED = "#8b98a9"
ACCENT = "#3b82f6"
CYAN = "#22d3ee"
GREEN = "#22c55e"
RED = "#ef4444"
AMBER = "#f59e0b"

QSS = f"""
* {{
    font-family: "Inter", "Segoe UI", "Noto Sans", "DejaVu Sans", sans-serif;
    font-size: 13px;
    color: {TEXT};
}}
QMainWindow, QDialog {{
    background: {BG};
}}
QWidget#page {{
    background: {BG};
}}
QFrame#card {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
QLabel#h1 {{ font-size: 20px; font-weight: 700; }}
QLabel#h2 {{ font-size: 16px; font-weight: 700; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#small {{ color: {MUTED}; font-size: 12px; }}
QLabel#statusTitle {{ font-size: 22px; font-weight: 700; }}
QLabel#timer {{ font-size: 15px; font-weight: 600; color: {CYAN}; }}
QLabel#pill {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 11px;
    padding: 3px 10px;
    color: {MUTED};
    font-size: 12px;
}}
QLabel#mono {{ font-family: "DejaVu Sans Mono", "JetBrains Mono", monospace; font-size: 12px; }}
QLabel#error {{ color: {RED}; }}
QLabel#ok {{ color: {GREEN}; }}
QLabel#warn {{ color: {AMBER}; }}

QPushButton {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 8px 14px;
    color: {TEXT};
}}
QPushButton:hover {{ background: {CARD_HOVER}; }}
QPushButton:pressed {{ background: #101823; }}
QPushButton:disabled {{ color: #56606e; background: #0f141b; }}
QPushButton#primary {{
    background: {ACCENT};
    border: 1px solid {ACCENT};
    color: white;
    font-weight: 600;
}}
QPushButton#primary:hover {{ background: #2f6fe0; }}
QPushButton#primary:disabled {{ background: #1d2d47; border-color: #1d2d47; color: #6b7c93; }}
QPushButton#danger {{ color: {RED}; }}
QPushButton#danger:hover {{ background: #2a1517; }}
QPushButton#chip {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 17px;
    padding: 6px 14px;
}}
QPushButton#chip:checked {{
    background: #12263f;
    border: 1px solid {ACCENT};
    color: #cfe3ff;
    font-weight: 600;
}}
QPushButton#nav {{
    background: transparent;
    border: none;
    border-bottom: 2px solid transparent;
    border-radius: 0;
    padding: 12px 18px;
    color: {MUTED};
    font-weight: 600;
}}
QPushButton#nav:hover {{ color: {TEXT}; background: {BG2}; }}
QPushButton#nav:checked {{
    color: {TEXT};
    border-bottom: 2px solid {ACCENT};
}}

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QComboBox {{
    background: {BG2};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 7px 10px;
    selection-background-color: {ACCENT};
}}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus {{
    border: 1px solid {ACCENT};
}}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {CARD};
    border: 1px solid {BORDER};
    selection-background-color: #1d3557;
    outline: none;
}}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{
    width: 16px; height: 16px;
    border-radius: 4px;
    border: 1px solid #33445a;
    background: {BG2};
}}
QCheckBox::indicator:checked {{
    background: {ACCENT};
    border: 1px solid {ACCENT};
}}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{
    background: transparent; width: 10px; margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: #223041; border-radius: 4px; min-height: 30px;
}}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; }}
QScrollBar::handle:horizontal {{ background: #223041; border-radius: 4px; min-width: 30px; }}
QMenu {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 4px;
}}
QMenu::item {{ padding: 7px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: #1d3557; }}
QToolTip {{
    background: #1b2533; color: {TEXT}; border: 1px solid {BORDER}; padding: 5px 8px;
}}
QMessageBox {{ background: {CARD}; }}
"""


def startup_stylesheet() -> str:
    return QSS
