"""Custom painted components & reusable widgets matching the MultiSync Design System."""

from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import Property, QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from multisync.ui.theme import SAGE_IVORY, ThemePalette


def render_app_icon(size: int = 64, palette: ThemePalette = SAGE_IVORY) -> QIcon:
    """Render the rounded Sage MultiSync waveform icon cleanly into a QIcon."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor("#738A76"))
    grad.setColorAt(1.0, QColor("#4A5D4D"))
    painter.setBrush(grad)
    painter.setPen(Qt.PenStyle.NoPen)
    radius = size * 0.24
    painter.drawRoundedRect(QRectF(0, 0, size, size), radius, radius)

    # 5 vertical waveform bars
    heights = [0.28, 0.56, 0.40, 0.62, 0.30]
    bar_w = max(2.0, size * 0.085)
    gap = size * 0.065
    total_w = len(heights) * bar_w + (len(heights) - 1) * gap
    x0 = (size - total_w) / 2.0
    painter.setBrush(QColor("#F7F5F0"))
    for idx, h_frac in enumerate(heights):
        bh = size * h_frac
        x = x0 + idx * (bar_w + gap)
        y = (size - bh) / 2.0
        painter.drawRoundedRect(QRectF(x, y, bar_w, bh), bar_w / 2.0, bar_w / 2.0)

    painter.end()
    return QIcon(pm)


def draw_vector_icon(painter: QPainter, kind: str, rect: QRectF, color: QColor) -> None:
    """Draw clean minimalist stroke icons matching the design system."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(color, 1.75, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    cx = rect.center().x()
    cy = rect.center().y()
    w = rect.width()
    h = rect.height()

    if kind == "home":
        path = QPainterPath()
        path.moveTo(cx, rect.top() + h * 0.14)
        path.lineTo(rect.right() - w * 0.14, cy - h * 0.02)
        path.lineTo(rect.right() - w * 0.22, cy - h * 0.02)
        path.lineTo(rect.right() - w * 0.22, rect.bottom() - h * 0.14)
        path.lineTo(rect.left() + w * 0.22, rect.bottom() - h * 0.14)
        path.lineTo(rect.left() + w * 0.22, cy - h * 0.02)
        path.lineTo(rect.left() + w * 0.14, cy - h * 0.02)
        path.closeSubpath()
        painter.drawPath(path)
    elif kind == "bluetooth":
        path = QPainterPath()
        path.moveTo(cx - w * 0.18, cy - h * 0.18)
        path.lineTo(cx + w * 0.18, cy + h * 0.18)
        path.lineTo(cx, rect.bottom() - h * 0.12)
        path.lineTo(cx, rect.top() + h * 0.12)
        path.lineTo(cx + w * 0.18, cy - h * 0.18)
        path.lineTo(cx - w * 0.18, cy + h * 0.18)
        painter.drawPath(path)
    elif kind == "headphones":
        arc_rect = QRectF(cx - w * 0.34, cy - h * 0.30, w * 0.68, h * 0.64)
        painter.drawArc(arc_rect, 0 * 16, 180 * 16)
        painter.drawRoundedRect(QRectF(cx - w * 0.36, cy - h * 0.02, w * 0.18, h * 0.34), 3, 3)
        painter.drawRoundedRect(QRectF(cx + w * 0.18, cy - h * 0.02, w * 0.18, h * 0.34), 3, 3)
    elif kind == "speaker":
        path = QPainterPath()
        path.moveTo(cx - w * 0.34, cy - h * 0.12)
        path.lineTo(cx - w * 0.16, cy - h * 0.12)
        path.lineTo(cx + w * 0.06, cy - h * 0.32)
        path.lineTo(cx + w * 0.06, cy + h * 0.32)
        path.lineTo(cx - w * 0.16, cy + h * 0.12)
        path.lineTo(cx - w * 0.34, cy + h * 0.12)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawArc(QRectF(cx + w * 0.08, cy - h * 0.20, w * 0.22, h * 0.40), -55 * 16, 110 * 16)
        painter.drawArc(QRectF(cx + w * 0.14, cy - h * 0.30, w * 0.28, h * 0.60), -55 * 16, 110 * 16)
    elif kind == "muted":
        path = QPainterPath()
        path.moveTo(cx - w * 0.34, cy - h * 0.12)
        path.lineTo(cx - w * 0.16, cy - h * 0.12)
        path.lineTo(cx + w * 0.04, cy - h * 0.30)
        path.lineTo(cx + w * 0.04, cy + h * 0.30)
        path.lineTo(cx - w * 0.16, cy + h * 0.12)
        path.lineTo(cx - w * 0.34, cy + h * 0.12)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawLine(int(cx + w * 0.16), int(cy - h * 0.14), int(cx + w * 0.36), int(cy + h * 0.14))
        painter.drawLine(int(cx + w * 0.36), int(cy - h * 0.14), int(cx + w * 0.16), int(cy + h * 0.14))
    elif kind == "sliders":
        for row, knob_x in ((-0.26, -0.12), (0.0, 0.14), (0.26, -0.16)):
            y = cy + h * row
            kx = cx + w * knob_x
            r_knob = 2.1
            x_left = rect.left() + w * 0.14
            x_right = rect.right() - w * 0.14
            painter.drawLine(QPointF(x_left, y), QPointF(kx - r_knob, y))
            painter.drawLine(QPointF(kx + r_knob, y), QPointF(x_right, y))
            painter.drawEllipse(QRectF(kx - r_knob, y - r_knob, r_knob * 2, r_knob * 2))
    elif kind == "settings":
        painter.drawEllipse(QRectF(cx - w * 0.16, cy - h * 0.16, w * 0.32, h * 0.32))
        painter.drawEllipse(QRectF(cx - w * 0.32, cy - h * 0.32, w * 0.64, h * 0.64))
    elif kind == "waveform":
        bars = [0.24, 0.50, 0.34, 0.58, 0.28]
        step = w * 0.14
        x0 = cx - 2 * step
        for idx, frac in enumerate(bars):
            x = x0 + idx * step
            half = h * frac * 0.5
            painter.drawLine(int(x), int(cy - half), int(x), int(cy + half))
    elif kind == "clock":
        painter.drawEllipse(QRectF(cx - w * 0.34, cy - h * 0.34, w * 0.68, h * 0.68))
        painter.drawLine(int(cx), int(cy), int(cx), int(cy - h * 0.18))
        painter.drawLine(int(cx), int(cy), int(cx + w * 0.14), int(cy + h * 0.10))
    elif kind == "display":
        painter.drawRoundedRect(QRectF(cx - w * 0.36, cy - h * 0.26, w * 0.72, h * 0.44), 3, 3)
        painter.drawLine(int(cx), int(cy + h * 0.18), int(cx), int(cy + h * 0.32))
        painter.drawLine(int(cx - w * 0.18), int(cy + h * 0.32), int(cx + w * 0.18), int(cy + h * 0.32))
    elif kind == "virtual":
        painter.drawRoundedRect(QRectF(cx - w * 0.34, cy - h * 0.26, w * 0.68, h * 0.52), 5, 5)
        painter.drawEllipse(QRectF(cx - w * 0.10, cy - h * 0.10, w * 0.20, h * 0.20))

    painter.restore()


class VectorIconWidget(QWidget):
    def __init__(self, kind: str, size: int = 22, color: Optional[QColor] = None, parent=None) -> None:
        super().__init__(parent)
        self._kind = kind
        self._color = color or QColor("#6B7F6E")
        self.setFixedSize(size, size)

    def set_icon(self, kind: str, color: Optional[QColor] = None) -> None:
        self._kind = kind
        if color is not None:
            self._color = color
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        draw_vector_icon(painter, self._kind, QRectF(1, 1, self.width() - 2, self.height() - 2), self._color)
        painter.end()


class AppLogoWidget(QWidget):
    def __init__(self, size: int = 40, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._icon = render_app_icon(size * 2)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        self._icon.paint(painter, 0, 0, self.width(), self.height())
        painter.end()


class NavButton(QPushButton):
    """Sidebar navigation item with custom vector icon and Sage active pill."""

    def __init__(self, title: str, icon_kind: str, palette: ThemePalette, parent=None) -> None:
        super().__init__(title, parent)
        self._icon_kind = icon_kind
        self._palette = palette
        self._active = False
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(42)
        self.setStyleSheet("text-align: left; border: none;")

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def set_active(self, active: bool) -> None:
        self._active = active
        self.setChecked(active)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(2, 2, self.width() - 4, self.height() - 4)

        if self._active:
            painter.setBrush(QColor(self._palette.sage))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(r, 11, 11)
            fg = QColor("#FFFFFF")
        elif self.underMouse():
            painter.setBrush(QColor(self._palette.mist))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(r, 11, 11)
            fg = QColor(self._palette.text_primary)
        else:
            fg = QColor(self._palette.text_secondary)

        icon_rect = QRectF(16, (self.height() - 18) / 2.0, 18, 18)
        draw_vector_icon(painter, self._icon_kind, icon_rect, fg)

        font = painter.font()
        font.setPointSize(10)
        font.setWeight(QFont.Weight.DemiBold if self._active else QFont.Weight.Medium)
        painter.setFont(font)
        painter.setPen(fg)
        text_rect = QRectF(44, 0, self.width() - 52, self.height())
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())
        painter.end()


class ToggleSwitch(QWidget):
    """Animated pill toggle switch matching the design system."""

    toggled = Signal(bool)

    def __init__(self, checked: bool = False, palette: ThemePalette = SAGE_IVORY, parent=None) -> None:
        super().__init__(parent)
        self._checked = checked
        self._palette = palette
        self._pos = 1.0 if checked else 0.0
        self.setFixedSize(44, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._anim = QPropertyAnimation(self, b"thumbPos", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, checked: bool, animate: bool = False) -> None:
        if self._checked == checked:
            return
        self._checked = checked
        target = 1.0 if checked else 0.0
        if animate:
            self._anim.stop()
            self._anim.setStartValue(self._pos)
            self._anim.setEndValue(target)
            self._anim.start()
        else:
            self._pos = target
            self.update()

    def _get_pos(self) -> float:
        return self._pos

    def _set_pos(self, v: float) -> None:
        self._pos = v
        self.update()

    thumbPos = Property(float, _get_pos, _set_pos)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self.setChecked(not self._checked, animate=True)
            self.toggled.emit(self._checked)
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        track_color = QColor(self._palette.sage if self._checked else self._palette.sand)
        if not self.isEnabled():
            track_color.setAlpha(120)
        painter.setBrush(track_color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(QRectF(0, 0, w, h), h / 2.0, h / 2.0)

        margin = 3.0
        d = h - 2 * margin
        x = margin + self._pos * (w - d - 2 * margin)
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QRectF(x, margin, d, d))
        painter.end()


class AudioVisualizerWidget(QWidget):
    """Real-time 24-bar vertical rounded waveform visualizer."""

    def __init__(self, palette: ThemePalette = SAGE_IVORY, parent=None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._bars: List[float] = [0.05] * 24
        self._active = False
        self.setMinimumSize(180, 48)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def set_levels(self, bars: List[float], active: bool) -> None:
        self._active = active
        if len(bars) == 24:
            self._bars = bars
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        n = len(self._bars)
        w = float(self.width())
        h = float(self.height())
        slot = w / max(1, n)
        bar_w = max(3.0, min(6.0, slot * 0.52))
        mid_y = h / 2.0

        for idx, level in enumerate(self._bars):
            val = max(0.08, min(1.0, level)) if self._active else 0.08
            bh = max(4.0, val * (h - 6.0))
            x = idx * slot + (slot - bar_w) / 2.0
            y = mid_y - bh / 2.0

            if self._active:
                color = QColor(self._palette.sage if val > 0.35 else self._palette.moss)
            else:
                color = QColor(self._palette.sand)
                color.setAlpha(130)

            painter.setBrush(color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(QRectF(x, y, bar_w, bh), bar_w / 2.0, bar_w / 2.0)

        painter.end()


class PeakMeterBar(QWidget):
    """Thin live output activity bar for per-device cards."""

    def __init__(self, palette: ThemePalette = SAGE_IVORY, parent=None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._level = 0.0
        self.setFixedHeight(5)
        self.setMinimumWidth(80)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def set_level(self, level: float) -> None:
        self._level = max(0.0, min(1.0, float(level)))
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self._palette.mist))
        painter.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 2.5, 2.5)
        if self._level > 0.01:
            fw = max(4.0, self.width() * self._level)
            painter.setBrush(QColor(self._palette.sage))
            painter.drawRoundedRect(QRectF(0, 0, fw, self.height()), 2.5, 2.5)
        painter.end()


class KpiCard(QFrame):
    """Metric card for Dashboard KPI row (Active Devices, Sample Rate, Avg. Latency)."""

    def __init__(self, icon_kind: str, label: str, palette: ThemePalette, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("KpiCard")
        self._palette = palette
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(14)

        self.badge = QFrame()
        self.badge.setFixedSize(44, 44)
        badge_layout = QVBoxLayout(self.badge)
        badge_layout.setContentsMargins(0, 0, 0, 0)
        badge_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_widget = VectorIconWidget(icon_kind, size=22, color=QColor(palette.sage))
        badge_layout.addWidget(self.icon_widget)

        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        self.value_label = QLabel("--")
        self.value_label.setObjectName("KpiValue")
        self.sub_label = QLabel(label)
        self.sub_label.setObjectName("MutedText")
        text_col.addWidget(self.value_label)
        text_col.addWidget(self.sub_label)

        layout.addWidget(self.badge)
        layout.addLayout(text_col, 1)
        self.apply_palette(palette)

    def apply_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.badge.setStyleSheet(
            f"background-color: {palette.mist}; border-radius: 22px; border: none;"
        )
        self.icon_widget.set_icon(self.icon_widget._kind, QColor(palette.sage))

    def set_value(self, value: str, subtitle: Optional[str] = None) -> None:
        self.value_label.setText(value)
        if subtitle is not None:
            self.sub_label.setText(subtitle)


class StatusBadge(QLabel):
    """Compact rounded status pill (ACTIVE, INACTIVE, DISCONNECTED, BATTERY)."""

    def __init__(self, text: str = "", parent=None) -> None:
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font = self.font()
        font.setPointSize(8)
        font.setWeight(QFont.Weight.Bold)
        self.setFont(font)

    def set_style(self, bg: str, fg: str) -> None:
        self.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border-radius: 10px; padding: 3px 8px;"
        )
