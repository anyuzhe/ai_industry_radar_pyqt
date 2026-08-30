from __future__ import annotations


COLORS = {
    "bg": "#0B0F17",
    "sidebar": "#0E1420",
    "panel": "#121A27",
    "panel_2": "#172131",
    "border": "#263247",
    "text": "#E9EEF8",
    "muted": "#8D9AAF",
    "accent": "#5B8CFF",
    "accent_hover": "#75A0FF",
    "success": "#38C793",
    "warning": "#F2B84B",
    "danger": "#F06767",
    "purple": "#A982FF",
}


DARK_STYLESHEET = f"""
* {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", Arial;
    font-size: 13px;
    color: {COLORS['text']};
}}
QMainWindow, QWidget#AppRoot {{ background: {COLORS['bg']}; }}
QWidget {{ background: transparent; }}
QFrame#Sidebar {{ background: {COLORS['sidebar']}; border-right: 1px solid {COLORS['border']}; }}
QFrame#Header {{ background: {COLORS['bg']}; border-bottom: 1px solid {COLORS['border']}; }}
QFrame[class="card"], QFrame#Card {{
    background: {COLORS['panel']};
    border: 1px solid {COLORS['border']};
    border-radius: 12px;
}}
QLabel#Title {{ font-size: 22px; font-weight: 700; }}
QLabel#PageTitle {{ font-size: 20px; font-weight: 700; }}
QLabel#SectionTitle {{ font-size: 15px; font-weight: 650; }}
QLabel#Muted {{ color: {COLORS['muted']}; }}
QLabel#MetricValue {{ font-size: 28px; font-weight: 750; }}
QLabel#DemoBadge {{
    color: #FFDCA0; background: #3B2A12; border: 1px solid #6A4A20;
    border-radius: 7px; padding: 3px 8px; font-size: 11px; font-weight: 700;
}}
QPushButton {{
    background: {COLORS['panel_2']}; border: 1px solid {COLORS['border']};
    border-radius: 8px; padding: 8px 13px; font-weight: 600;
}}
QPushButton:hover {{ border-color: {COLORS['accent']}; background: #1A2942; }}
QPushButton:pressed {{ background: #203554; }}
QPushButton:disabled {{ color: #5D687A; background: #111722; border-color: #202938; }}
QPushButton[class="primary"] {{ background: {COLORS['accent']}; border-color: {COLORS['accent']}; color: white; }}
QPushButton[class="primary"]:hover {{ background: {COLORS['accent_hover']}; }}
QPushButton[class="danger"] {{ background: #3B1A20; border-color: #6B2B35; color: #FF9AA6; }}
QPushButton#NavButton {{
    text-align: left; border: none; background: transparent; color: {COLORS['muted']};
    padding: 9px 12px; border-radius: 8px; font-weight: 600;
}}
QPushButton#NavButton:hover {{ color: {COLORS['text']}; background: #151F2E; }}
QPushButton#NavButton:checked {{ color: white; background: #1B3156; border-left: 3px solid {COLORS['accent']}; }}
QLineEdit, QPlainTextEdit, QTextEdit, QTextBrowser, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit {{
    background: #0E1521; border: 1px solid {COLORS['border']}; border-radius: 8px;
    padding: 7px; selection-background-color: {COLORS['accent']};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border-color: {COLORS['accent']};
}}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {COLORS['panel_2']}; selection-background-color: #244579; }}
QTableWidget, QTableView, QTreeWidget, QListWidget {{
    background: {COLORS['panel']}; alternate-background-color: #101824;
    border: 1px solid {COLORS['border']}; border-radius: 9px; gridline-color: #222D3D;
    selection-background-color: #23416E; selection-color: white;
}}
QHeaderView::section {{
    background: #162131; color: #AEB9CB; border: none; border-bottom: 1px solid {COLORS['border']};
    padding: 8px; font-weight: 650;
}}
QTableCornerButton::section {{ background: #162131; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #334157; min-height: 30px; border-radius: 5px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #334157; min-width: 30px; border-radius: 5px; }}
QProgressBar {{
    background: #0E1521; border: 1px solid {COLORS['border']}; border-radius: 6px;
    text-align: center; height: 14px;
}}
QProgressBar::chunk {{ background: {COLORS['accent']}; border-radius: 5px; }}
QTabWidget::pane {{ border: 1px solid {COLORS['border']}; border-radius: 8px; top: -1px; }}
QTabBar::tab {{ background: #111A27; color: {COLORS['muted']}; padding: 9px 16px; border: 1px solid {COLORS['border']}; }}
QTabBar::tab:selected {{ color: white; background: #1B2A40; border-bottom-color: #1B2A40; }}
QToolTip {{ background: #202A3A; color: white; border: 1px solid #3A4A64; padding: 5px; }}
QSplitter::handle {{ background: {COLORS['border']}; }}
QStatusBar {{ background: {COLORS['sidebar']}; border-top: 1px solid {COLORS['border']}; }}
"""
