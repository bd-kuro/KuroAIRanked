"""Colours, fonts and the Qt style sheet. Same palette as the old web style (web/style.css) so the app keeps its look."""
import os

from PySide6.QtGui import QColor, QFont, QFontDatabase

HERE = os.path.dirname(os.path.abspath(__file__))

C = dict(
    ink="#060508", night="#0c0a11", panel="#120f19", panel2="#1a1624", line="#2a2337", line2="#3a3050",
    text="#ece6f3", mute="#9a90ab", dim="#6c637b",
    red="#e0193e", red2="#ff4264", blood="#7a0d22", violet="#8a5cf6", violet2="#b79bff",
    win="#54d18c", loss="#ff5a76",
)
LEAGUE = dict(bronze="#c07f52", silver="#b3bdca", gold="#e6b84a", platinum="#68d5cd", diamond="#6ea8ff",
              masters="#c98bff", grandmaster="#ff4264", unranked="#6c637b")
RACE = dict(terran="#6ea8ff", zerg="#c98bff", protoss="#e6b84a", random="#9a90ab")
MEDAL = dict(herald="#8a7f6a", guardian="#7fa37a", crusader="#5fa3a8", archon="#6e8fd8", legend="#b48cff",
             ancient="#e0a44a", divine="#ffd36a", immortal="#ff4264", uncalibrated="#6c637b")

DISPLAY = "Dela Gothic One"      # headings, big numbers
BODY = "Zen Kaku Gothic New"     # everything else
_loaded = False


def qc(name_or_hex):
    return QColor(C.get(name_or_hex, name_or_hex))


def load_fonts():
    global _loaded, DISPLAY, BODY
    if _loaded:
        return
    _loaded = True
    fams = set()
    d = os.path.join(HERE, "fonts")
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if f.endswith(".ttf"):
            i = QFontDatabase.addApplicationFont(os.path.join(d, f))
            fams.update(QFontDatabase.applicationFontFamilies(i) if i >= 0 else [])
    DISPLAY = next((f for f in sorted(fams) if f.startswith("Dela")), "Segoe UI")
    zen = sorted(f for f in fams if f.startswith("Zen"))
    BODY = "Zen Kaku Gothic New" if "Zen Kaku Gothic New" in zen else (zen[0] if zen else "Segoe UI")
    # Windows lists each weight of a static font as its own family ("... Medium", "... Black"); elsewhere it is one
    # family with weights. Remember which family to ask for each weight.
    for w, suffix in ((500, " Medium"), (900, " Black"), (300, " Light")):
        if BODY + suffix in zen:
            _WEIGHT_FAMILY[w] = BODY + suffix


_WEIGHT_FAMILY = {}


def font(size=15, weight=500, display=False):
    fam = DISPLAY if display else _WEIGHT_FAMILY.get(weight, BODY)
    f = QFont(fam)
    f.setPixelSize(int(size))
    if not display:
        f.setWeight(QFont.Weight(weight))
    f.setHintingPreference(QFont.PreferNoHinting)
    return f


def app_font():
    """The default font for every widget (set on QApplication; the style sheet sets no fonts so setFont() wins)."""
    return font(15, 500)


def qss():
    c = C
    ICONS = os.path.join(HERE, "icons").replace("\\", "/")
    return f"""
* {{ color: {c['text']}; }}
QMainWindow, QWidget#root {{ background: {c['ink']}; }}
QToolTip {{ background: {c['panel2']}; color: {c['text']}; border: 1px solid {c['line2']}; padding: 6px 8px; font-size: 13px; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: 0; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {c['line2']}; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: {c['line2']}; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: 0; width: 0; height: 0; }}
QLabel {{ background: transparent; }}
QLabel[muted="true"] {{ color: {c['mute']}; }}
QLabel[dim="true"] {{ color: {c['dim']}; }}
QLabel[small="true"] {{ font-size: 13px; }}
QLabel[win="true"] {{ color: {c['win']}; }}
QLabel[loss="true"] {{ color: {c['loss']}; }}
QLabel a {{ color: {c['violet2']}; }}
QLineEdit, QSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{ background: {c['night']}; border: 1px solid {c['line2']}; padding: 8px 11px;
  selection-background-color: {c['violet']}; border-radius: 0; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{ border-color: {c['violet2']}; }}
QLineEdit[placeholderText] {{ color: {c['text']}; }}
QComboBox::drop-down {{ border: 0; width: 26px; }}
QComboBox::down-arrow {{ image: url("{ICONS}/down.svg"); width: 10px; height: 6px; }}
QComboBox QAbstractItemView {{ background: {c['panel2']}; border: 1px solid {c['line2']}; selection-background-color: {c['line2']}; outline: 0; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: 0; }}
QPushButton {{ background: {c['panel2']}; border: 1px solid {c['line2']}; padding: 8px 17px; font-weight: 700; }}
QPushButton:hover {{ border-color: {c['violet2']}; background: #231d31; }}
QPushButton:disabled {{ color: {c['dim']}; border-color: {c['line']}; }}
QPushButton[kind="red"] {{ background: {c['red']}; border-color: {c['red2']}; color: #fff; }}
QPushButton[kind="red"]:hover {{ background: {c['red2']}; }}
QPushButton[kind="ghost"] {{ background: transparent; }}
QPushButton[kind="link"] {{ background: transparent; border: 0; padding: 0; color: {c['violet2']}; text-align: left; }}
QPushButton[kind="link"]:hover {{ color: {c['text']}; }}
QPushButton[kind="seg"] {{ background: transparent; border: 0; padding: 7px 14px; color: {c['mute']}; }}
QPushButton[kind="seg"]:hover {{ color: {c['text']}; }}
QPushButton[kind="seg"][on="true"] {{ background: {c['panel2']}; color: {c['text']}; border-bottom: 3px solid {c['red2']}; padding-bottom: 4px; }}
QPushButton[kind="tab"] {{ background: transparent; border: 0; border-bottom: 3px solid transparent; padding: 7px 11px; color: {c['mute']}; }}
QPushButton[kind="tab"]:hover {{ color: {c['text']}; }}
QPushButton[kind="tab"][on="true"] {{ color: {c['text']}; border-bottom-color: {c['red2']}; }}
QPushButton[kind="nav"] {{ background: transparent; border: 0; border-left: 4px solid transparent; padding: 8px 18px 8px 22px; text-align: left;
  color: {c['mute']}; font-weight: 700; }}
QPushButton[kind="nav"]:hover {{ color: {c['text']}; background: rgba(255,255,255,6); }}
QPushButton[kind="nav"][on="true"] {{ color: {c['text']}; border-left-color: {c['red2']};
  background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(224,25,62,40), stop:0.7 rgba(0,0,0,0)); }}
QPushButton[kind="navh"] {{ background: transparent; border: 0; padding: 12px 18px 4px 26px; text-align: left; color: {c['mute']};
  font-size: 11px; font-weight: 800; letter-spacing: 1.3px; }}
QPushButton[kind="navh"]:hover {{ color: {c['text']}; }}
QCheckBox {{ spacing: 10px; }}
QCheckBox::indicator {{ width: 14px; height: 14px; background: {c['night']}; border: 1px solid {c['line2']}; }}
QCheckBox::indicator:hover {{ border-color: {c['violet2']}; }}
QCheckBox::indicator:checked {{ background: {c['red']}; border-color: {c['red2']}; image: url("{ICONS}/tick.svg"); }}
QTableWidget {{ background: transparent; border: 0; gridline-color: transparent; outline: 0;
  selection-background-color: transparent; selection-color: {c['text']}; }}
QTableWidget::item {{ border-bottom: 1px solid {c['line']}; padding: 0 10px; }}
QTableWidget::item:hover {{ background: rgba(255,255,255,7); }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: transparent; color: {c['mute']}; font-size: 12px; font-weight: 700; border: 0;
  border-bottom: 1px solid {c['line2']}; padding: 7px 10px; }}
QMenu {{ background: {c['panel2']}; border: 1px solid {c['line2']}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; }}
QMenu::item:selected {{ background: {c['line2']}; }}
QDialog {{ background: {c['night']}; }}
"""
