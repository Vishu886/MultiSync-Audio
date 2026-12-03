"""Design system palettes and QSS stylesheets for MultiSync Audio."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ThemePalette:
    name: str
    window_bg: str
    sidebar_bg: str
    card_bg: str
    card_alt_bg: str
    card_border: str
    card_active_border: str
    sage: str
    sage_hover: str
    sage_pressed: str
    moss: str
    mist: str
    ivory: str
    sand: str
    text_primary: str
    text_secondary: str
    text_muted: str
    active_bg: str
    active_fg: str
    warn_bg: str
    warn_fg: str
    inactive_bg: str
    inactive_fg: str
    danger_bg: str
    danger_fg: str


SAGE_IVORY = ThemePalette(
    name="sage_ivory",
    window_bg="#F1ECE4",
    sidebar_bg="#EAE4DA",
    card_bg="#FAF8F4",
    card_alt_bg="#F4EFE8",
    card_border="#E1DBD0",
    card_active_border="#6B7F6E",
    sage="#6B7F6E",
    sage_hover="#5C6E5F",
    sage_pressed="#4D5E50",
    moss="#A7B8A7",
    mist="#D9E1D9",
    ivory="#F4EFE8",
    sand="#C9BDAF",
    text_primary="#222723",
    text_secondary="#5D645E",
    text_muted="#8B918B",
    active_bg="#E2EFE4",
    active_fg="#2E6B3E",
    warn_bg="#F6ECD5",
    warn_fg="#9E6A14",
    inactive_bg="#EAECE9",
    inactive_fg="#6C736D",
    danger_bg="#F6E2E0",
    danger_fg="#A83830",
)

SAGE_DARK = ThemePalette(
    name="sage_dark",
    window_bg="#141815",
    sidebar_bg="#191E1A",
    card_bg="#202622",
    card_alt_bg="#1B201C",
    card_border="#2E3730",
    card_active_border="#7B967F",
    sage="#7B967F",
    sage_hover="#8AA68E",
    sage_pressed="#68826C",
    moss="#546B57",
    mist="#2A362C",
    ivory="#222823",
    sand="#444E46",
    text_primary="#EFF2EF",
    text_secondary="#A9B4AB",
    text_muted="#737E75",
    active_bg="#223A28",
    active_fg="#7CD490",
    warn_bg="#3A301B",
    warn_fg="#E6B255",
    inactive_bg="#282E29",
    inactive_fg="#919A93",
    danger_bg="#3D2222",
    danger_fg="#EB7B73",
)


def get_palette(theme_name: str) -> ThemePalette:
    return SAGE_DARK if theme_name == "sage_dark" else SAGE_IVORY


def build_stylesheet(p: ThemePalette) -> str:
    return f"""
    QMainWindow, QWidget#RootWindow {{
        background-color: {p.window_bg};
        color: {p.text_primary};
        font-family: "Segoe UI", "Inter", sans-serif;
        font-size: 13px;
    }}

    QWidget#TransparentWrap {{
        background: transparent;
    }}

    QWidget#Sidebar {{
        background-color: {p.sidebar_bg};
        border-right: 1px solid {p.card_border};
    }}

    QFrame#Card, QFrame#DeviceCard, QFrame#KpiCard, QFrame#EngineCard {{
        background-color: {p.card_bg};
        border: 1px solid {p.card_border};
        border-radius: 14px;
    }}

    QFrame#DeviceCard[activeStream="true"] {{
        border: 1.5px solid {p.card_active_border};
    }}

    QFrame#SubCard {{
        background-color: {p.card_alt_bg};
        border: 1px solid {p.card_border};
        border-radius: 12px;
    }}

    QLabel {{
        color: {p.text_primary};
        background: transparent;
    }}

    QLabel#PageTitle {{
        font-size: 23px;
        font-weight: 700;
        color: {p.text_primary};
    }}

    QLabel#PageSubtitle {{
        font-size: 13px;
        color: {p.text_secondary};
    }}

    QLabel#SectionTitle {{
        font-size: 15px;
        font-weight: 600;
        color: {p.text_primary};
    }}

    QLabel#KpiValue {{
        font-size: 20px;
        font-weight: 700;
        color: {p.text_primary};
    }}

    QLabel#MutedText {{
        font-size: 12px;
        color: {p.text_secondary};
    }}

    QPushButton#PrimaryBtn {{
        background-color: {p.sage};
        color: #FFFFFF;
        border: none;
        border-radius: 16px;
        padding: 7px 16px;
        font-weight: 600;
        font-size: 12.5px;
    }}
    QPushButton#PrimaryBtn:hover {{
        background-color: {p.sage_hover};
    }}
    QPushButton#PrimaryBtn:pressed {{
        background-color: {p.sage_pressed};
    }}

    QPushButton#SecondaryBtn {{
        background-color: {p.card_bg};
        color: {p.text_primary};
        border: 1px solid {p.card_border};
        border-radius: 15px;
        padding: 6px 14px;
        font-weight: 500;
        font-size: 12.5px;
    }}
    QPushButton#SecondaryBtn:hover {{
        background-color: {p.mist};
        border-color: {p.moss};
    }}

    QPushButton#IconCircleBtn {{
        background-color: {p.card_alt_bg};
        color: {p.text_primary};
        border: 1px solid {p.card_border};
        border-radius: 14px;
        min-width: 28px;
        max-width: 28px;
        min-height: 28px;
        max-height: 28px;
        font-weight: 600;
    }}
    QPushButton#IconCircleBtn:hover {{
        background-color: {p.mist};
    }}

    QSlider::groove:horizontal {{
        background: {p.sand};
        height: 5px;
        border-radius: 2px;
    }}
    QSlider::sub-page:horizontal {{
        background: {p.sage};
        height: 5px;
        border-radius: 2px;
    }}
    QSlider::handle:horizontal {{
        background: #FFFFFF;
        border: 2px solid {p.sage};
        width: 12px;
        height: 12px;
        margin: -5px 0;
        border-radius: 8px;
    }}
    QSlider::handle:horizontal:hover {{
        border-color: {p.sage_hover};
        width: 14px;
        height: 14px;
        margin: -6px 0;
        border-radius: 9px;
    }}

    QComboBox {{
        background-color: {p.card_bg};
        color: {p.text_primary};
        border: 1px solid {p.card_border};
        border-radius: 10px;
        padding: 6px 12px;
        min-height: 24px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {p.card_bg};
        color: {p.text_primary};
        selection-background-color: {p.mist};
        selection-color: {p.text_primary};
        border: 1px solid {p.card_border};
    }}

    QCheckBox {{
        spacing: 8px;
        color: {p.text_primary};
    }}
    QCheckBox::indicator {{
        width: 18px;
        height: 18px;
        border-radius: 5px;
        border: 1.5px solid {p.moss};
        background-color: {p.card_bg};
    }}
    QCheckBox::indicator:checked {{
        background-color: {p.sage};
        border-color: {p.sage};
    }}

    QScrollArea {{
        border: none;
        background: transparent;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {p.sand};
        border-radius: 4px;
        min-height: 24px;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    """
