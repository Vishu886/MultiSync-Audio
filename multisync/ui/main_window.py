"""Main desktop window, 4-page dashboard, and system tray for MultiSync Audio."""

from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QCloseEvent, QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from multisync import __app_name__, __version__
from multisync.audio_engine import AudioSharingEngine
from multisync.models import AppSettings, AudioDeviceInfo, DeviceTransport, OutputState
from multisync.ui.theme import ThemePalette, build_stylesheet, get_palette
from multisync.ui.widgets import (
    AppLogoWidget,
    AudioVisualizerWidget,
    KpiCard,
    NavButton,
    PeakMeterBar,
    StatusBadge,
    ToggleSwitch,
    VectorIconWidget,
    render_app_icon,
)
from multisync.windows_audio import open_bluetooth_settings


def _device_icon_kind(dev: AudioDeviceInfo) -> str:
    if dev.is_bluetooth:
        return "headphones"
    if dev.is_virtual:
        return "virtual"
    if "Display" in dev.form_factor or "HDMI" in dev.form_factor:
        return "display"
    return "speaker"


class DeviceRowCard(QFrame):
    """Compact interactive device card for Dashboard Connected Devices list."""

    toggled = Signal(str, bool)
    volume_changed = Signal(str, float)
    mute_toggled = Signal(str, bool)
    configure_requested = Signal(str)

    def __init__(self, dev: AudioDeviceInfo, palette: ThemePalette, parent=None) -> None:
        super().__init__(parent)
        self.endpoint_id = dev.endpoint_id
        self.setObjectName("DeviceCard")
        self._palette = palette
        self._updating = False

        row = QHBoxLayout(self)
        row.setContentsMargins(12, 10, 12, 10)
        row.setSpacing(9)

        self.checkbox = QCheckBox()
        self.checkbox.toggled.connect(self._on_check)
        row.addWidget(self.checkbox)

        self.icon_box = QFrame()
        self.icon_box.setFixedSize(34, 34)
        ib_layout = QVBoxLayout(self.icon_box)
        ib_layout.setContentsMargins(0, 0, 0, 0)
        ib_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.dev_icon = VectorIconWidget(_device_icon_kind(dev), size=19, color=QColor(palette.sage))
        ib_layout.addWidget(self.dev_icon)
        row.addWidget(self.icon_box)

        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        self.name_label = QLabel(dev.short_name)
        name_font = self.name_label.font()
        name_font.setWeight(QFont.Weight.DemiBold)
        name_font.setPointSize(10)
        self.name_label.setFont(name_font)
        self.sub_label = QLabel()
        self.sub_label.setObjectName("MutedText")
        info_col.addWidget(self.name_label)
        info_col.addWidget(self.sub_label)
        row.addLayout(info_col, 1)

        self.status_badge = StatusBadge("INACTIVE")
        self.status_badge.setFixedWidth(96)
        row.addWidget(self.status_badge)

        self.battery_badge = StatusBadge("")
        self.battery_badge.setFixedWidth(54)
        sp_bat = self.battery_badge.sizePolicy()
        sp_bat.setRetainSizeWhenHidden(True)
        self.battery_badge.setSizePolicy(sp_bat)
        row.addWidget(self.battery_badge)

        self.mute_btn = QPushButton()
        self.mute_btn.setObjectName("IconCircleBtn")
        self.mute_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mute_btn.setToolTip("Mute / Unmute device")
        self.mute_btn.clicked.connect(self._on_mute_click)
        mute_layout = QVBoxLayout(self.mute_btn)
        mute_layout.setContentsMargins(0, 0, 0, 0)
        mute_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.mute_icon = VectorIconWidget("speaker", size=15, color=QColor(palette.text_primary))
        mute_layout.addWidget(self.mute_icon)
        row.addWidget(self.mute_btn)

        self.vol_slider = QSlider(Qt.Orientation.Horizontal)
        self.vol_slider.setRange(0, 150)
        self.vol_slider.setFixedWidth(74)
        self.vol_slider.valueChanged.connect(self._on_vol_change)
        row.addWidget(self.vol_slider)

        self.vol_label = QLabel("100%")
        self.vol_label.setFixedWidth(36)
        self.vol_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.vol_label)

        self.switch = ToggleSwitch(False, palette=palette)
        self.switch.toggled.connect(self._on_switch)
        row.addWidget(self.switch)

        self.more_btn = QPushButton("Audio Controls")
        self.more_btn.setObjectName("SecondaryBtn")
        self.more_btn.setFixedWidth(114)
        self.more_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more_btn.setToolTip("Open volume, L/R balance & sync delay controls")
        self.more_btn.clicked.connect(lambda: self.configure_requested.emit(self.endpoint_id))
        row.addWidget(self.more_btn)

        self._muted = False

    def _on_check(self, val: bool) -> None:
        if not self._updating:
            self.toggled.emit(self.endpoint_id, val)

    def _on_switch(self, val: bool) -> None:
        if not self._updating:
            self.toggled.emit(self.endpoint_id, val)

    def _on_vol_change(self, val: int) -> None:
        self.vol_label.setText(f"{val}%")
        if not self._updating:
            self.volume_changed.emit(self.endpoint_id, val / 100.0)

    def _on_mute_click(self) -> None:
        if not self._updating:
            self.mute_toggled.emit(self.endpoint_id, not self._muted)

    def update_state(
        self,
        dev: AudioDeviceInfo,
        enabled: bool,
        volume: float,
        muted: bool,
        delay_ms: float,
        state: OutputState,
        palette: ThemePalette,
    ) -> None:
        self._palette = palette
        self._updating = True
        self._muted = muted

        self.name_label.setText(dev.short_name)
        rate_khz = f"{dev.sample_rate / 1000:.1f}".rstrip("0").rstrip(".")
        delay_txt = f" · Delay {int(delay_ms)}ms" if delay_ms >= 1 else ""
        default_txt = " · Default" if dev.is_default else ""
        self.sub_label.setText(f"{dev.transport.value} · {rate_khz} kHz{default_txt}{delay_txt}")

        self.checkbox.setChecked(enabled)
        self.switch.set_palette(palette)
        self.switch.setChecked(enabled, animate=False)

        pct = int(round(volume * 100))
        if not self.vol_slider.isSliderDown():
            self.vol_slider.setValue(pct)
            self.vol_label.setText(f"{pct}%")

        self.icon_box.setStyleSheet(f"background-color: {palette.mist}; border-radius: 10px; border: none;")
        self.dev_icon.set_icon(_device_icon_kind(dev), QColor(palette.sage))
        self.mute_icon.set_icon(
            "muted" if muted else "speaker",
            QColor(palette.text_muted if muted else palette.text_primary),
        )

        is_live = state in (OutputState.ACTIVE, OutputState.PRIMARY_DIRECT)
        self.setProperty("activeStream", "true" if is_live else "false")
        self.style().unpolish(self)
        self.style().polish(self)

        if state == OutputState.ACTIVE:
            self.status_badge.setText("● ACTIVE")
            self.status_badge.set_style(palette.active_bg, palette.active_fg)
        elif state == OutputState.PRIMARY_DIRECT:
            self.status_badge.setText("● PRIMARY")
            self.status_badge.set_style(palette.active_bg, palette.active_fg)
        elif state == OutputState.RECONNECTING:
            self.status_badge.setText("● RECONNECT")
            self.status_badge.set_style(palette.warn_bg, palette.warn_fg)
        elif state in (OutputState.DISCONNECTED, OutputState.ERROR):
            self.status_badge.setText("● OFFLINE")
            self.status_badge.set_style(palette.danger_bg, palette.danger_fg)
        else:
            self.status_badge.setText("● INACTIVE")
            self.status_badge.set_style(palette.inactive_bg, palette.inactive_fg)

        if dev.battery_percent is not None:
            self.battery_badge.setVisible(True)
            self.battery_badge.setText(f"{dev.battery_percent}%")
            if dev.battery_percent <= 20:
                self.battery_badge.set_style(palette.warn_bg, palette.warn_fg)
            else:
                self.battery_badge.set_style(palette.active_bg, palette.active_fg)
        else:
            self.battery_badge.setVisible(False)

        self._updating = False


class MixerDeviceCard(QFrame):
    """Detailed per-device mixer & delay compensation card for Audio Controls page."""

    volume_changed = Signal(str, float)
    mute_toggled = Signal(str, bool)
    balance_changed = Signal(str, float)
    delay_changed = Signal(str, float)

    def __init__(self, dev: AudioDeviceInfo, palette: ThemePalette, parent=None) -> None:
        super().__init__(parent)
        self.endpoint_id = dev.endpoint_id
        self.setObjectName("DeviceCard")
        self._palette = palette
        self._updating = False
        self._muted = False

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Header row
        top = QHBoxLayout()
        self.icon_w = VectorIconWidget(_device_icon_kind(dev), size=20, color=QColor(palette.sage))
        top.addWidget(self.icon_w)
        self.title_lbl = QLabel(dev.short_name)
        f = self.title_lbl.font()
        f.setPointSize(11)
        f.setWeight(QFont.Weight.DemiBold)
        self.title_lbl.setFont(f)
        top.addWidget(self.title_lbl)

        self.mode_lbl = QLabel(dev.transport.value)
        self.mode_lbl.setObjectName("MutedText")
        top.addWidget(self.mode_lbl)
        top.addStretch()

        self.status_badge = StatusBadge("INACTIVE")
        top.addWidget(self.status_badge)
        root.addLayout(top)

        self.peak_bar = PeakMeterBar(palette)
        root.addWidget(self.peak_bar)

        # Volume & Mute row
        vol_row = QHBoxLayout()
        vol_lbl = QLabel("Volume")
        vol_lbl.setFixedWidth(92)
        vol_row.addWidget(vol_lbl)

        self.mute_btn = QPushButton("Mute")
        self.mute_btn.setObjectName("SecondaryBtn")
        self.mute_btn.setFixedWidth(74)
        self.mute_btn.clicked.connect(lambda: self.mute_toggled.emit(self.endpoint_id, not self._muted))
        vol_row.addWidget(self.mute_btn)

        self.vol_slider = QSlider(Qt.Orientation.Horizontal)
        self.vol_slider.setRange(0, 150)
        self.vol_slider.valueChanged.connect(self._on_vol)
        vol_row.addWidget(self.vol_slider, 1)

        self.vol_val_lbl = QLabel("100%")
        self.vol_val_lbl.setFixedWidth(48)
        self.vol_val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        vol_row.addWidget(self.vol_val_lbl)
        root.addLayout(vol_row)

        # Balance row
        bal_row = QHBoxLayout()
        bal_lbl = QLabel("L / R Balance")
        bal_lbl.setFixedWidth(92)
        bal_row.addWidget(bal_lbl)

        self.bal_slider = QSlider(Qt.Orientation.Horizontal)
        self.bal_slider.setRange(-100, 100)
        self.bal_slider.valueChanged.connect(self._on_bal)
        bal_row.addWidget(self.bal_slider, 1)

        self.bal_val_lbl = QLabel("Center")
        self.bal_val_lbl.setFixedWidth(64)
        self.bal_val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        bal_row.addWidget(self.bal_val_lbl)

        center_btn = QPushButton("Center")
        center_btn.setObjectName("SecondaryBtn")
        center_btn.clicked.connect(lambda: self.bal_slider.setValue(0))
        bal_row.addWidget(center_btn)
        root.addLayout(bal_row)

        # Delay Compensation row
        del_row = QHBoxLayout()
        del_lbl = QLabel("Sync Delay")
        del_lbl.setFixedWidth(92)
        del_row.addWidget(del_lbl)

        self.delay_slider = QSlider(Qt.Orientation.Horizontal)
        self.delay_slider.setRange(0, 500)
        self.delay_slider.valueChanged.connect(self._on_delay)
        del_row.addWidget(self.delay_slider, 1)

        self.delay_val_lbl = QLabel("0 ms")
        self.delay_val_lbl.setFixedWidth(54)
        self.delay_val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        del_row.addWidget(self.delay_val_lbl)

        for delta, txt in ((-10, "-10"), (-1, "-1"), (1, "+1"), (10, "+10")):
            b = QPushButton(txt)
            b.setObjectName("SecondaryBtn")
            b.setFixedWidth(44)
            b.clicked.connect(lambda _=False, d=delta: self._nudge_delay(d))
            del_row.addWidget(b)

        reset_d = QPushButton("0 ms")
        reset_d.setObjectName("SecondaryBtn")
        reset_d.clicked.connect(lambda: self.delay_slider.setValue(0))
        del_row.addWidget(reset_d)
        root.addLayout(del_row)

        self.telemetry_lbl = QLabel("Stream Latency: -- ms · Buffer Fill: -- ms · Underruns: 0")
        self.telemetry_lbl.setObjectName("MutedText")
        root.addWidget(self.telemetry_lbl)

    def _nudge_delay(self, delta: int) -> None:
        self.delay_slider.setValue(max(0, min(500, self.delay_slider.value() + delta)))

    def _on_vol(self, v: int) -> None:
        self.vol_val_lbl.setText(f"{v}%")
        if not self._updating:
            self.volume_changed.emit(self.endpoint_id, v / 100.0)

    def _on_bal(self, v: int) -> None:
        if v == 0:
            self.bal_val_lbl.setText("Center")
        elif v < 0:
            self.bal_val_lbl.setText(f"L {-v}%")
        else:
            self.bal_val_lbl.setText(f"R {v}%")
        if not self._updating:
            self.balance_changed.emit(self.endpoint_id, v / 100.0)

    def _on_delay(self, v: int) -> None:
        self.delay_val_lbl.setText(f"{v} ms")
        if not self._updating:
            self.delay_changed.emit(self.endpoint_id, float(v))

    def update_state(
        self,
        dev: AudioDeviceInfo,
        volume: float,
        muted: bool,
        balance: float,
        delay_ms: float,
        peak: float,
        state: OutputState,
        latency_ms: float,
        fill_ms: float,
        underruns: int,
        palette: ThemePalette,
    ) -> None:
        self._palette = palette
        self._updating = True
        self._muted = muted

        self.title_lbl.setText(dev.short_name)
        self.icon_w.set_icon(_device_icon_kind(dev), QColor(palette.sage))
        self.peak_bar.set_palette(palette)
        self.peak_bar.set_level(peak)

        self.mute_btn.setText("Unmute" if muted else "Mute")
        if not self.vol_slider.isSliderDown():
            pct = int(round(volume * 100))
            self.vol_slider.setValue(pct)
            self.vol_val_lbl.setText(f"{pct}%")

        if not self.bal_slider.isSliderDown():
            b = int(round(balance * 100))
            self.bal_slider.setValue(b)
            self.bal_val_lbl.setText("Center" if b == 0 else (f"L {-b}%" if b < 0 else f"R {b}%"))

        if not self.delay_slider.isSliderDown():
            d = int(round(delay_ms))
            self.delay_slider.setValue(d)
            self.delay_val_lbl.setText(f"{d} ms")

        is_primary = state == OutputState.PRIMARY_DIRECT
        self.delay_slider.setEnabled(not is_primary)

        if state == OutputState.ACTIVE:
            self.status_badge.setText("● ACTIVE")
            self.status_badge.set_style(palette.active_bg, palette.active_fg)
            self.telemetry_lbl.setText(
                f"Stream Latency: {latency_ms:.1f} ms · Buffer Fill: {fill_ms:.1f} ms · Underruns: {underruns}"
            )
        elif is_primary:
            self.status_badge.setText("● DIRECT PRIMARY")
            self.status_badge.set_style(palette.active_bg, palette.active_fg)
            self.telemetry_lbl.setText(
                "Direct Windows Output (0 extra buffer delay; delay other outputs to match this device)"
            )
        else:
            self.status_badge.setText(f"● {state.value}")
            self.status_badge.set_style(palette.inactive_bg, palette.inactive_fg)
            self.telemetry_lbl.setText("Standby — Start Audio Sharing to stream to this device")

        self._updating = False


class MultiSyncMainWindow(QMainWindow):
    """Primary desktop window for MultiSync Audio."""

    def __init__(self, settings: AppSettings, engine: AudioSharingEngine) -> None:
        super().__init__()
        self.settings = settings
        self.engine = engine
        self._palette = get_palette(settings.theme)
        self._quitting = False
        self._updating_master = False

        self._device_cards: Dict[str, DeviceRowCard] = {}
        self._mixer_cards: Dict[str, MixerDeviceCard] = {}
        self._last_device_signature: tuple = ()

        self.setWindowTitle(f"{__app_name__} v{__version__}")
        self.setMinimumSize(1080, 680)
        self.resize(1180, 750)
        self.setWindowIcon(render_app_icon(64, self._palette))

        self._build_ui()
        self._build_tray()
        self._apply_theme(self.settings.theme)

        self.engine.sync_master_volume_from_windows()
        self._refresh_devices_ui(rescan=True)

        self._ui_timer = QTimer(self)
        self._ui_timer.setInterval(45)  # ~22 fps smooth visualizer + telemetry
        self._ui_timer.timeout.connect(self._on_tick)
        self._ui_timer.start()

        self._device_poll_timer = QTimer(self)
        self._device_poll_timer.setInterval(3000)
        self._device_poll_timer.timeout.connect(self._on_device_poll)
        self._device_poll_timer.start()

        if self.settings.start_sharing_on_launch:
            QTimer.singleShot(350, self._start_sharing)

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("RootWindow")
        self.setCentralWidget(root)

        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---- Left Sidebar ----
        sidebar = QWidget()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(230)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(16, 20, 16, 18)
        sb_layout.setSpacing(10)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(11)
        brand_row.addWidget(AppLogoWidget(40))
        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        app_lbl = QLabel("MultiSync")
        af = app_lbl.font()
        af.setPointSize(13)
        af.setWeight(QFont.Weight.Bold)
        app_lbl.setFont(af)
        sub_lbl = QLabel("Audio Sharing")
        sub_lbl.setObjectName("MutedText")
        brand_text.addWidget(app_lbl)
        brand_text.addWidget(sub_lbl)
        brand_row.addLayout(brand_text)
        brand_row.addStretch()
        sb_layout.addLayout(brand_row)
        sb_layout.addSpacing(14)

        self._nav_buttons: List[NavButton] = []
        nav_specs = [
            ("Dashboard", "home", 0),
            ("Devices", "bluetooth", 1),
            ("Audio Controls", "sliders", 2),
            ("Settings", "settings", 3),
        ]
        for label, icon_kind, idx in nav_specs:
            btn = NavButton(label, icon_kind, self._palette)
            btn.clicked.connect(lambda _=False, page=idx: self._switch_page(page))
            sb_layout.addWidget(btn)
            self._nav_buttons.append(btn)

        sb_layout.addStretch()

        # Bottom Engine Status Card
        self.engine_card = QFrame()
        self.engine_card.setObjectName("EngineCard")
        ec_layout = QVBoxLayout(self.engine_card)
        ec_layout.setContentsMargins(14, 12, 14, 12)
        ec_layout.setSpacing(4)
        ec_top = QHBoxLayout()
        ec_top.setSpacing(8)
        self.engine_dot = QLabel("●")
        self.engine_status_lbl = QLabel("Audio Engine Standby")
        ef = self.engine_status_lbl.font()
        ef.setPointSize(9)
        ef.setWeight(QFont.Weight.DemiBold)
        self.engine_status_lbl.setFont(ef)
        ec_top.addWidget(self.engine_dot)
        ec_top.addWidget(self.engine_status_lbl, 1)
        ec_layout.addLayout(ec_top)
        self.engine_sub_lbl = QLabel("0 / 0 Devices Active")
        self.engine_sub_lbl.setObjectName("MutedText")
        ec_layout.addWidget(self.engine_sub_lbl)
        sb_layout.addWidget(self.engine_card)

        outer.addWidget(sidebar)

        # ---- Main Content Area ----
        main_col = QVBoxLayout()
        main_col.setContentsMargins(26, 22, 26, 20)
        main_col.setSpacing(16)

        # Header
        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.page_title = QLabel("Dashboard")
        self.page_title.setObjectName("PageTitle")
        self.page_subtitle = QLabel("Stream the same system audio to multiple Bluetooth devices")
        self.page_subtitle.setObjectName("PageSubtitle")
        title_col.addWidget(self.page_title)
        title_col.addWidget(self.page_subtitle)
        header.addLayout(title_col, 1)

        self.restart_btn = QPushButton("Restart Engine")
        self.restart_btn.setObjectName("SecondaryBtn")
        self.restart_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.restart_btn.clicked.connect(self._restart_sharing)
        self.restart_btn.setVisible(False)
        header.addWidget(self.restart_btn)

        self.sharing_pill = QFrame()
        self.sharing_pill.setObjectName("Card")
        sp_layout = QHBoxLayout(self.sharing_pill)
        sp_layout.setContentsMargins(14, 8, 12, 8)
        sp_layout.setSpacing(10)
        self.sharing_wave_icon = VectorIconWidget("waveform", size=18, color=QColor(self._palette.sage))
        sp_layout.addWidget(self.sharing_wave_icon)
        self.sharing_lbl = QLabel("Audio Sharing OFF")
        sf = self.sharing_lbl.font()
        sf.setWeight(QFont.Weight.DemiBold)
        self.sharing_lbl.setFont(sf)
        sp_layout.addWidget(self.sharing_lbl)
        self.master_switch = ToggleSwitch(False, self._palette)
        self.master_switch.toggled.connect(self._on_master_switch)
        sp_layout.addWidget(self.master_switch)
        header.addWidget(self.sharing_pill)

        main_col.addLayout(header)

        # Alert / Error banner (hidden unless needed)
        self.banner = QFrame()
        self.banner.setObjectName("SubCard")
        b_layout = QHBoxLayout(self.banner)
        b_layout.setContentsMargins(14, 8, 14, 8)
        self.banner_lbl = QLabel("")
        b_layout.addWidget(self.banner_lbl, 1)
        b_close = QPushButton("Dismiss")
        b_close.setObjectName("SecondaryBtn")
        b_close.clicked.connect(lambda: self.banner.setVisible(False))
        b_layout.addWidget(b_close)
        self.banner.setVisible(False)
        main_col.addWidget(self.banner)

        # Stacked Pages
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_dashboard_page())
        self.stack.addWidget(self._build_devices_page())
        self.stack.addWidget(self._build_audio_controls_page())
        self.stack.addWidget(self._build_settings_page())
        main_col.addWidget(self.stack, 1)

        outer.addLayout(main_col, 1)
        self._switch_page(0)

    def _build_dashboard_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        # 3 KPI Cards
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(14)
        self.kpi_active = KpiCard("headphones", "Active Devices", self._palette)
        self.kpi_rate = KpiCard("waveform", "Sample Rate", self._palette)
        self.kpi_latency = KpiCard("clock", "Avg. Latency", self._palette)
        kpi_row.addWidget(self.kpi_active, 1)
        kpi_row.addWidget(self.kpi_rate, 1)
        kpi_row.addWidget(self.kpi_latency, 1)
        layout.addLayout(kpi_row)

        # Master Audio Card
        master_card = QFrame()
        master_card.setObjectName("Card")
        mc_layout = QHBoxLayout(master_card)
        mc_layout.setContentsMargins(18, 14, 18, 14)
        mc_layout.setSpacing(18)

        left_col = QVBoxLayout()
        left_col.setSpacing(10)
        top_m = QHBoxLayout()
        top_m.setSpacing(12)
        self.master_icon_badge = QFrame()
        self.master_icon_badge.setFixedSize(40, 40)
        mib_l = QVBoxLayout(self.master_icon_badge)
        mib_l.setContentsMargins(0, 0, 0, 0)
        mib_l.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.master_speaker_icon = VectorIconWidget("speaker", size=20, color=QColor(self._palette.sage))
        mib_l.addWidget(self.master_speaker_icon)
        top_m.addWidget(self.master_icon_badge)

        m_text = QVBoxLayout()
        m_text.setSpacing(1)
        m_title = QLabel("Master Audio")
        m_title.setObjectName("SectionTitle")
        self.master_source_lbl = QLabel("System audio output (All sounds)")
        self.master_source_lbl.setObjectName("MutedText")
        m_text.addWidget(m_title)
        m_text.addWidget(self.master_source_lbl)
        top_m.addLayout(m_text, 1)
        left_col.addLayout(top_m)

        slider_row = QHBoxLayout()
        self.master_slider = QSlider(Qt.Orientation.Horizontal)
        self.master_slider.setRange(0, 100)
        self.master_slider.setValue(int(round(self.settings.master_volume * 100)))
        self.master_slider.valueChanged.connect(self._on_master_volume_changed)
        slider_row.addWidget(self.master_slider, 1)
        self.master_vol_lbl = QLabel(f"{self.master_slider.value()}%")
        self.master_vol_lbl.setFixedWidth(44)
        self.master_vol_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        slider_row.addWidget(self.master_vol_lbl)
        left_col.addLayout(slider_row)

        mc_layout.addLayout(left_col, 3)

        self.visualizer = AudioVisualizerWidget(self._palette)
        mc_layout.addWidget(self.visualizer, 2)
        layout.addWidget(master_card)

        # Connected Devices Card
        dev_card = QFrame()
        dev_card.setObjectName("Card")
        dc_layout = QVBoxLayout(dev_card)
        dc_layout.setContentsMargins(18, 14, 18, 14)
        dc_layout.setSpacing(10)

        dc_head = QHBoxLayout()
        self.bt_head_icon = VectorIconWidget("bluetooth", size=18, color=QColor(self._palette.sage))
        dc_head.addWidget(self.bt_head_icon)
        self.connected_title = QLabel("Connected Devices (0)")
        self.connected_title.setObjectName("SectionTitle")
        dc_head.addWidget(self.connected_title)
        dc_head.addStretch()

        pair_btn = QPushButton("+ Pair Device")
        pair_btn.setObjectName("SecondaryBtn")
        pair_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        pair_btn.clicked.connect(open_bluetooth_settings)
        dc_head.addWidget(pair_btn)

        refresh_btn = QPushButton("Refresh")
        refresh_btn.setObjectName("SecondaryBtn")
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.clicked.connect(lambda: self._refresh_devices_ui(rescan=True))
        dc_head.addWidget(refresh_btn)

        self.start_cta_btn = QPushButton("Start Sharing")
        self.start_cta_btn.setObjectName("PrimaryBtn")
        self.start_cta_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_cta_btn.clicked.connect(self._toggle_sharing_clicked)
        dc_head.addWidget(self.start_cta_btn)
        dc_layout.addLayout(dc_head)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.dashboard_dev_container = QWidget()
        self.dashboard_dev_container.setObjectName("TransparentWrap")
        self.dashboard_dev_layout = QVBoxLayout(self.dashboard_dev_container)
        self.dashboard_dev_layout.setContentsMargins(0, 2, 0, 2)
        self.dashboard_dev_layout.setSpacing(8)
        self.dashboard_dev_layout.addStretch()
        scroll.setWidget(self.dashboard_dev_container)
        dc_layout.addWidget(scroll, 1)

        layout.addWidget(dev_card, 1)
        return page

    def _build_devices_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        bar = QFrame()
        bar.setObjectName("Card")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(16, 12, 16, 12)
        bl.setSpacing(14)

        self.chk_show_wired = QCheckBox("Show Wired / HDMI Devices")
        self.chk_show_wired.setChecked(self.settings.show_wired_devices)
        self.chk_show_wired.toggled.connect(self._on_filter_changed)
        bl.addWidget(self.chk_show_wired)

        self.chk_show_hfp = QCheckBox("Show Hands-Free (HFP)")
        self.chk_show_hfp.setChecked(self.settings.show_hands_free)
        self.chk_show_hfp.toggled.connect(self._on_filter_changed)
        bl.addWidget(self.chk_show_hfp)
        bl.addStretch()

        pair_btn = QPushButton("+ Pair Bluetooth")
        pair_btn.setObjectName("SecondaryBtn")
        pair_btn.clicked.connect(open_bluetooth_settings)
        bl.addWidget(pair_btn)

        scan_btn = QPushButton("Rescan Endpoints")
        scan_btn.setObjectName("PrimaryBtn")
        scan_btn.clicked.connect(lambda: self._refresh_devices_ui(rescan=True))
        bl.addWidget(scan_btn)
        layout.addWidget(bar)

        tip = QLabel(
            "Tip: Always prefer Stereo Bluetooth A2DP ('Headphones') over 'Hands-Free' for high-quality stereo music & video streaming."
        )
        tip.setObjectName("MutedText")
        layout.addWidget(tip)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.devices_page_container = QWidget()
        self.devices_page_container.setObjectName("TransparentWrap")
        self.devices_page_layout = QVBoxLayout(self.devices_page_container)
        self.devices_page_layout.setContentsMargins(0, 0, 0, 0)
        self.devices_page_layout.setSpacing(10)
        self.devices_page_layout.addStretch()
        scroll.setWidget(self.devices_page_container)
        layout.addWidget(scroll, 1)
        return page

    def _build_audio_controls_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        sync_card = QFrame()
        sync_card.setObjectName("Card")
        sc_layout = QHBoxLayout(sync_card)
        sc_layout.setContentsMargins(18, 14, 18, 14)
        sc_layout.setSpacing(14)

        sc_text = QVBoxLayout()
        sc_text.setSpacing(3)
        sc_title = QLabel("Synchronization & Calibration")
        sc_title.setObjectName("SectionTitle")
        self.sync_info_lbl = QLabel(
            "Adjust per-device Sync Delay (ms) to align Bluetooth codecs. Use Calibration Ping to match beats by ear."
        )
        self.sync_info_lbl.setObjectName("MutedText")
        self.sync_info_lbl.setWordWrap(True)
        sc_text.addWidget(sc_title)
        sc_text.addWidget(self.sync_info_lbl)
        sc_layout.addLayout(sc_text, 1)

        self.calib_btn = QPushButton("Start Calibration Ping")
        self.calib_btn.setObjectName("PrimaryBtn")
        self.calib_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.calib_btn.clicked.connect(self._toggle_calibration)
        sc_layout.addWidget(self.calib_btn)
        layout.addWidget(sync_card)

        self.mixer_scroll = QScrollArea()
        self.mixer_scroll.setWidgetResizable(True)
        self.mixer_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.mixer_container = QWidget()
        self.mixer_container.setObjectName("TransparentWrap")
        self.mixer_layout = QVBoxLayout(self.mixer_container)
        self.mixer_layout.setContentsMargins(0, 0, 0, 0)
        self.mixer_layout.setSpacing(10)
        self.mixer_layout.addStretch()
        self.mixer_scroll.setWidget(self.mixer_container)
        layout.addWidget(self.mixer_scroll, 1)
        return page

    def _build_settings_page(self) -> QWidget:
        page = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        wrap = QWidget()
        wrap.setObjectName("TransparentWrap")
        layout = QVBoxLayout(wrap)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        # Engine Settings Card
        eng_card = QFrame()
        eng_card.setObjectName("Card")
        el = QVBoxLayout(eng_card)
        el.setContentsMargins(20, 16, 20, 16)
        el.setSpacing(12)
        t1 = QLabel("Audio Engine & Capture Source")
        t1.setObjectName("SectionTitle")
        el.addWidget(t1)

        r1 = QHBoxLayout()
        r1.addWidget(QLabel("Routing / Capture Mode"), 1)
        self.cmb_source_mode = QComboBox()
        self.cmb_source_mode.addItem("Auto (Smart Virtual Hub if available)", "auto")
        self.cmb_source_mode.addItem("Virtual Hub (Independent Volume & Delay on ALL devices)", "virtual_hub")
        self.cmb_source_mode.addItem("Direct Mirror (Zero-Driver Windows Default Mirror)", "default_mirror")
        self.cmb_source_mode.addItem("Specific Capture Endpoint", "specific")
        idx = self.cmb_source_mode.findData(self.settings.capture_source_mode)
        if idx >= 0:
            self.cmb_source_mode.setCurrentIndex(idx)
        r1.addWidget(self.cmb_source_mode, 1)
        el.addLayout(r1)

        r2 = QHBoxLayout()
        r2.addWidget(QLabel("Preferred Capture Endpoint (when Specific)"), 1)
        self.cmb_pref_source = QComboBox()
        r2.addWidget(self.cmb_pref_source, 1)
        el.addLayout(r2)

        r3 = QHBoxLayout()
        r3.addWidget(QLabel("Audio Buffer Size"), 1)
        self.cmb_buffer = QComboBox()
        for ms, desc in (
            (10, "10 ms — Ultra Low Latency"),
            (20, "20 ms — Balanced (Recommended)"),
            (40, "40 ms — High Stability"),
            (60, "60 ms — Maximum Stability"),
        ):
            self.cmb_buffer.addItem(desc, ms)
        bidx = self.cmb_buffer.findData(self.settings.buffer_ms)
        if bidx >= 0:
            self.cmb_buffer.setCurrentIndex(bidx)
        r3.addWidget(self.cmb_buffer, 1)
        el.addLayout(r3)

        r4 = QHBoxLayout()
        r4.addWidget(QLabel("Default New-Device Sync Delay (ms)"), 1)
        self.slider_def_delay = QSlider(Qt.Orientation.Horizontal)
        self.slider_def_delay.setRange(0, 300)
        self.slider_def_delay.setValue(int(self.settings.default_delay_ms))
        self.lbl_def_delay = QLabel(f"{self.slider_def_delay.value()} ms")
        self.lbl_def_delay.setFixedWidth(56)
        self.slider_def_delay.valueChanged.connect(lambda v: self.lbl_def_delay.setText(f"{v} ms"))
        r4.addWidget(self.slider_def_delay, 1)
        r4.addWidget(self.lbl_def_delay)
        el.addLayout(r4)

        layout.addWidget(eng_card)

        # Appearance & App Behavior Card
        app_card = QFrame()
        app_card.setObjectName("Card")
        al = QVBoxLayout(app_card)
        al.setContentsMargins(20, 16, 20, 16)
        al.setSpacing(12)
        t2 = QLabel("Appearance & Startup Behavior")
        t2.setObjectName("SectionTitle")
        al.addWidget(t2)

        rt = QHBoxLayout()
        rt.addWidget(QLabel("Color Theme"), 1)
        self.cmb_theme = QComboBox()
        self.cmb_theme.addItem("Sage Ivory (Design System Light)", "sage_ivory")
        self.cmb_theme.addItem("Sage Obsidian (Dark Mode)", "sage_dark")
        tidx = self.cmb_theme.findData(self.settings.theme)
        if tidx >= 0:
            self.cmb_theme.setCurrentIndex(tidx)
        self.cmb_theme.currentIndexChanged.connect(self._on_theme_combo)
        rt.addWidget(self.cmb_theme, 1)
        al.addLayout(rt)

        self.chk_tray = QCheckBox("Minimize to system tray when closing window")
        self.chk_tray.setChecked(self.settings.minimize_to_tray)
        al.addWidget(self.chk_tray)

        self.chk_reconnect = QCheckBox("Automatically reconnect Bluetooth devices when they come back online")
        self.chk_reconnect.setChecked(self.settings.auto_reconnect)
        al.addWidget(self.chk_reconnect)

        self.chk_remember = QCheckBox("Remember selected devices and per-device settings")
        self.chk_remember.setChecked(self.settings.remember_devices)
        al.addWidget(self.chk_remember)

        self.chk_autostart = QCheckBox("Start audio sharing automatically on launch")
        self.chk_autostart.setChecked(self.settings.start_sharing_on_launch)
        al.addWidget(self.chk_autostart)

        layout.addWidget(app_card)

        # Save row
        save_row = QHBoxLayout()
        save_row.addStretch()
        save_btn = QPushButton("Save Settings")
        save_btn.setObjectName("PrimaryBtn")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._save_settings_from_ui)
        save_row.addWidget(save_btn)
        layout.addLayout(save_row)
        layout.addStretch()

        scroll.setWidget(wrap)
        page_l = QVBoxLayout(page)
        page_l.setContentsMargins(0, 0, 0, 0)
        page_l.addWidget(scroll)
        return page

    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(render_app_icon(64, self._palette), self)
        self.tray.setToolTip(__app_name__)
        menu = QMenu()
        show_act = QAction("Open MultiSync Audio", self)
        show_act.triggered.connect(self._show_from_tray)
        menu.addAction(show_act)

        self.tray_toggle_act = QAction("Start Audio Sharing", self)
        self.tray_toggle_act.triggered.connect(self._toggle_sharing_clicked)
        menu.addAction(self.tray_toggle_act)

        menu.addSeparator()
        quit_act = QAction("Quit", self)
        quit_act.triggered.connect(self._quit_app)
        menu.addAction(quit_act)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._show_from_tray()

    def _show_from_tray(self) -> None:
        self.showNormal()
        self.activateWindow()
        self.raise_()

    def _switch_page(self, idx: int) -> None:
        self.stack.setCurrentIndex(idx)
        for i, btn in enumerate(self._nav_buttons):
            btn.set_active(i == idx)
        titles = [
            ("Dashboard", "Stream the same system audio to multiple Bluetooth devices"),
            ("Devices", "Inspect Windows playback endpoints, Bluetooth profiles & battery levels"),
            ("Audio Controls", "Fine-tune per-device volume, stereo balance & Bluetooth sync delay"),
            ("Settings", "Configure audio engine buffers, routing mode, theme & tray behavior"),
        ]
        self.page_title.setText(titles[idx][0])
        self.page_subtitle.setText(titles[idx][1])

    def _apply_theme(self, theme_name: str) -> None:
        self._palette = get_palette(theme_name)
        self.setStyleSheet(build_stylesheet(self._palette))
        for btn in self._nav_buttons:
            btn.set_palette(self._palette)
        self.kpi_active.apply_palette(self._palette)
        self.kpi_rate.apply_palette(self._palette)
        self.kpi_latency.apply_palette(self._palette)
        self.visualizer.set_palette(self._palette)
        self.master_switch.set_palette(self._palette)
        self.sharing_wave_icon.set_icon("waveform", QColor(self._palette.sage))
        self.bt_head_icon.set_icon("bluetooth", QColor(self._palette.sage))
        self.master_icon_badge.setStyleSheet(
            f"background-color: {self._palette.mist}; border-radius: 12px; border: none;"
        )
        self.master_speaker_icon.set_icon("speaker", QColor(self._palette.sage))
        self._update_dynamic_ui()

    def _on_theme_combo(self) -> None:
        theme = self.cmb_theme.currentData()
        if theme:
            self.settings.theme = theme
            self._apply_theme(theme)
            self.settings.save()

    def _on_filter_changed(self) -> None:
        self.settings.show_wired_devices = self.chk_show_wired.isChecked()
        self.settings.show_hands_free = self.chk_show_hfp.isChecked()
        self.settings.save()
        self._rebuild_device_lists(self.engine.get_devices())

    def _visible_devices(self, devices: List[AudioDeviceInfo]) -> List[AudioDeviceInfo]:
        out: List[AudioDeviceInfo] = []
        for d in devices:
            if d.is_virtual:
                continue
            if d.is_hands_free and not self.settings.show_hands_free:
                continue
            if d.transport == DeviceTransport.WIRED and not self.settings.show_wired_devices:
                continue
            out.append(d)
        return out

    def _refresh_devices_ui(self, rescan: bool = False) -> None:
        devices = self.engine.refresh_devices(reinit_pa=rescan) if rescan else self.engine.get_devices()
        sig = tuple((d.endpoint_id, d.short_name, d.is_default, d.battery_percent) for d in devices)
        if sig != self._last_device_signature or rescan:
            self._last_device_signature = sig
            self._rebuild_device_lists(devices)
            self._populate_source_combo(devices)
        self._update_dynamic_ui()

    def _populate_source_combo(self, devices: List[AudioDeviceInfo]) -> None:
        cur = self.settings.preferred_source_id
        self.cmb_pref_source.blockSignals(True)
        self.cmb_pref_source.clear()
        for d in devices:
            if d.loopback_index is not None:
                self.cmb_pref_source.addItem(f"{d.short_name} ({d.transport.value})", d.endpoint_id)
        if cur:
            idx = self.cmb_pref_source.findData(cur)
            if idx >= 0:
                self.cmb_pref_source.setCurrentIndex(idx)
        self.cmb_pref_source.blockSignals(False)

    def _clear_layout_widgets(self, layout: QVBoxLayout) -> None:
        while layout.count() > 1:
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _rebuild_device_lists(self, devices: List[AudioDeviceInfo]) -> None:
        visible = self._visible_devices(devices)
        self._device_cards.clear()
        self._mixer_cards.clear()

        self._clear_layout_widgets(self.dashboard_dev_layout)
        self._clear_layout_widgets(self.devices_page_layout)
        self._clear_layout_widgets(self.mixer_layout)

        if not visible:
            empty = QLabel("No Bluetooth or audio output devices match your current filter. Connect a Bluetooth audio device or click '+ Pair Device'.")
            empty.setObjectName("MutedText")
            empty.setWordWrap(True)
            self.dashboard_dev_layout.insertWidget(0, empty)
        else:
            for dev in visible:
                card = DeviceRowCard(dev, self._palette)
                card.toggled.connect(self._on_device_toggled)
                card.volume_changed.connect(self._on_device_volume)
                card.mute_toggled.connect(self._on_device_mute)
                card.configure_requested.connect(self._jump_to_device_mixer)
                self.dashboard_dev_layout.insertWidget(self.dashboard_dev_layout.count() - 1, card)
                self._device_cards[dev.endpoint_id] = card

                mcard = MixerDeviceCard(dev, self._palette)
                mcard.volume_changed.connect(self._on_device_volume)
                mcard.mute_toggled.connect(self._on_device_mute)
                mcard.balance_changed.connect(self._on_device_balance)
                mcard.delay_changed.connect(self._on_device_delay)
                self.mixer_layout.insertWidget(self.mixer_layout.count() - 1, mcard)
                self._mixer_cards[dev.endpoint_id] = mcard

        # Devices inspector page shows ALL active endpoints (including virtual hub visibility)
        for dev in devices:
            self.devices_page_layout.insertWidget(
                self.devices_page_layout.count() - 1,
                self._make_inspector_card(dev),
            )

        self.connected_title.setText(f"Connected Devices ({len(visible)})")

    def _make_inspector_card(self, dev: AudioDeviceInfo) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        row = QHBoxLayout(card)
        row.setContentsMargins(14, 12, 14, 12)
        row.setSpacing(10)

        icon_w = VectorIconWidget(_device_icon_kind(dev), size=22, color=QColor(self._palette.sage))
        row.addWidget(icon_w)

        col = QVBoxLayout()
        col.setSpacing(3)
        title = QLabel(f"{dev.short_name} — {dev.friendly_name}")
        tf = title.font()
        tf.setWeight(QFont.Weight.DemiBold)
        title.setFont(tf)
        title.setWordWrap(True)
        mac_str = f" · MAC {dev.bluetooth_mac}" if dev.bluetooth_mac else ""
        bat_str = f" · Battery {dev.battery_percent}%" if dev.battery_percent is not None else ""
        meta = QLabel(
            f"{dev.transport.value} · {dev.form_factor} · {dev.sample_rate} Hz / {dev.channels} ch{mac_str}{bat_str}"
        )
        meta.setObjectName("MutedText")
        meta.setWordWrap(True)
        col.addWidget(title)
        col.addWidget(meta)

        if not dev.is_virtual:
            prof = self.settings.get_or_create_profile(dev)
            state_lbl = "Enabled for Sharing" if prof.enabled else "Standby"
            bal_pct = int(round(prof.balance * 100))
            bal_txt = "Center" if bal_pct == 0 else (f"L {-bal_pct}%" if bal_pct < 0 else f"R {bal_pct}%")
            ctrl_summary = QLabel(
                f"Audio Control: {state_lbl} · Volume {int(round(prof.volume * 100))}% · "
                f"Delay {int(round(prof.delay_ms))} ms · Balance {bal_txt}"
            )
            ctrl_summary.setObjectName("MutedText")
            ctrl_summary.setWordWrap(True)
            col.addWidget(ctrl_summary)

        row.addLayout(col, 1)

        if dev.is_default:
            b = StatusBadge("WINDOWS DEFAULT")
            b.set_style(self._palette.active_bg, self._palette.active_fg)
            row.addWidget(b)
        if dev.is_virtual:
            b = StatusBadge("VIRTUAL HUB")
            b.set_style(self._palette.mist, self._palette.text_primary)
            row.addWidget(b)

        if not dev.is_virtual:
            audio_ctrl_btn = QPushButton("Audio Controls")
            audio_ctrl_btn.setObjectName("PrimaryBtn")
            audio_ctrl_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            audio_ctrl_btn.clicked.connect(lambda _=False, eid=dev.endpoint_id: self._jump_to_device_mixer(eid))
            row.addWidget(audio_ctrl_btn)

        if dev.loopback_index is not None:
            use_src_btn = QPushButton("Set Source")
            use_src_btn.setObjectName("SecondaryBtn")
            use_src_btn.setToolTip("Use this endpoint as the Windows audio capture source")
            use_src_btn.clicked.connect(lambda _=False, eid=dev.endpoint_id: self._set_specific_source(eid))
            row.addWidget(use_src_btn)

        return card

    def _set_specific_source(self, endpoint_id: str) -> None:
        self.settings.capture_source_mode = "specific"
        self.settings.preferred_source_id = endpoint_id
        self.settings.save()
        idx = self.cmb_source_mode.findData("specific")
        if idx >= 0:
            self.cmb_source_mode.setCurrentIndex(idx)
        pidx = self.cmb_pref_source.findData(endpoint_id)
        if pidx >= 0:
            self.cmb_pref_source.setCurrentIndex(pidx)
        if self.engine.get_snapshot().running:
            self._restart_sharing()

    def _jump_to_device_mixer(self, endpoint_id: str) -> None:
        self._switch_page(2)
        mcard = self._mixer_cards.get(endpoint_id)
        if mcard is not None and hasattr(self, "mixer_scroll"):
            self.mixer_scroll.ensureWidgetVisible(mcard)

    def _on_device_toggled(self, endpoint_id: str, enabled: bool) -> None:
        self.engine.set_device_enabled(endpoint_id, enabled)
        if self.settings.remember_devices:
            self.settings.save()
        self._update_dynamic_ui()

    def _on_device_volume(self, endpoint_id: str, vol: float) -> None:
        self.engine.set_device_volume(endpoint_id, vol)
        if self.settings.remember_devices:
            self.settings.save()

    def _on_device_mute(self, endpoint_id: str, muted: bool) -> None:
        self.engine.set_device_muted(endpoint_id, muted)
        if self.settings.remember_devices:
            self.settings.save()
        self._update_dynamic_ui()

    def _on_device_balance(self, endpoint_id: str, bal: float) -> None:
        self.engine.set_device_balance(endpoint_id, bal)
        if self.settings.remember_devices:
            self.settings.save()

    def _on_device_delay(self, endpoint_id: str, delay_ms: float) -> None:
        self.engine.set_device_delay(endpoint_id, delay_ms)
        if self.settings.remember_devices:
            self.settings.save()

    def _on_master_volume_changed(self, value: int) -> None:
        self.master_vol_lbl.setText(f"{value}%")
        if not self._updating_master:
            self.engine.set_master_volume(value / 100.0)
            self.settings.save()

    def _on_master_switch(self, on: bool) -> None:
        if on:
            self._start_sharing()
        else:
            self._stop_sharing()

    def _toggle_sharing_clicked(self) -> None:
        if self.engine.get_snapshot().running:
            self._stop_sharing()
        else:
            self._start_sharing()

    def _start_sharing(self) -> None:
        # Auto-select visible Bluetooth devices if none are enabled yet for effortless 1-click start
        visible = self._visible_devices(self.engine.get_devices())
        if not any(
            self.settings.device_profiles.get(d.endpoint_id) and self.settings.device_profiles[d.endpoint_id].enabled
            for d in visible
        ):
            bt_devs = [d for d in visible if d.is_bluetooth and not d.is_hands_free]
            for d in (bt_devs or visible[:2]):
                self.engine.set_device_enabled(d.endpoint_id, True)

        ok, msg = self.engine.start()
        if not ok:
            self._show_banner(msg, is_error=True)
        else:
            self.banner.setVisible(False)
            self.settings.save()
        self._update_dynamic_ui()

    def _stop_sharing(self) -> None:
        self.engine.stop()
        self.calib_btn.setText("Start Calibration Ping")
        self._update_dynamic_ui()

    def _restart_sharing(self) -> None:
        ok, msg = self.engine.restart()
        if not ok:
            self._show_banner(msg, is_error=True)
        else:
            self.banner.setVisible(False)
        self._update_dynamic_ui()

    def _toggle_calibration(self) -> None:
        snap = self.engine.get_snapshot()
        if not snap.running:
            self._start_sharing()
            snap = self.engine.get_snapshot()
            if not snap.running:
                return
        new_cal = not snap.calibrating
        self.engine.set_calibrating(new_cal)
        self.calib_btn.setText("Stop Calibration Ping" if new_cal else "Start Calibration Ping")

    def _save_settings_from_ui(self) -> None:
        self.settings.capture_source_mode = str(self.cmb_source_mode.currentData() or "auto")
        self.settings.preferred_source_id = self.cmb_pref_source.currentData()
        self.settings.buffer_ms = int(self.cmb_buffer.currentData() or 20)
        self.settings.default_delay_ms = float(self.slider_def_delay.value())
        self.settings.theme = str(self.cmb_theme.currentData() or "sage_ivory")
        self.settings.minimize_to_tray = self.chk_tray.isChecked()
        self.settings.auto_reconnect = self.chk_reconnect.isChecked()
        self.settings.remember_devices = self.chk_remember.isChecked()
        self.settings.start_sharing_on_launch = self.chk_autostart.isChecked()
        self.settings.save()
        self._show_banner("Settings saved.", is_error=False)
        if self.engine.get_snapshot().running:
            self._restart_sharing()

    def _show_banner(self, text: str, is_error: bool = False) -> None:
        bg = self._palette.danger_bg if is_error else self._palette.active_bg
        fg = self._palette.danger_fg if is_error else self._palette.active_fg
        self.banner.setStyleSheet(f"background-color: {bg}; border-radius: 10px; border: none;")
        self.banner_lbl.setStyleSheet(f"color: {fg}; font-weight: 600;")
        self.banner_lbl.setText(text)
        self.banner.setVisible(True)

    def _on_tick(self) -> None:
        self._update_dynamic_ui()

    def _on_device_poll(self) -> None:
        if not self.engine.get_snapshot().running:
            self._refresh_devices_ui(rescan=True)
        else:
            self._refresh_devices_ui(rescan=False)

    def _update_dynamic_ui(self) -> None:
        snap = self.engine.get_snapshot()
        devices = self.engine.get_devices()
        visible = self._visible_devices(devices)
        by_id = {d.endpoint_id: d for d in devices}

        self.master_switch.setChecked(snap.running, animate=False)
        self.sharing_lbl.setText("Audio Sharing ON" if snap.running else "Audio Sharing OFF")
        self.start_cta_btn.setText("Stop Sharing" if snap.running else "Start Sharing")
        self.restart_btn.setVisible(snap.running)
        self.tray_toggle_act.setText("Stop Audio Sharing" if snap.running else "Start Audio Sharing")

        if snap.running:
            self.engine_dot.setStyleSheet(f"color: {self._palette.active_fg};")
            self.engine_status_lbl.setText("Audio Engine Running")
            self.engine_sub_lbl.setText(f"{snap.active_count} / {len(visible)} Devices Active · {snap.routing_mode}")
            self.master_source_lbl.setText(f"Capturing: {snap.source_name} ({snap.routing_mode})")
            self.sync_info_lbl.setText(
                f"Active Mode: {snap.routing_mode} via {snap.source_name}. Note: Bluetooth codecs add hardware latency; adjust Sync Delay (ms) to align devices."
            )
        else:
            self.engine_dot.setStyleSheet(f"color: {self._palette.text_muted};")
            self.engine_status_lbl.setText("Audio Engine Standby")
            self.engine_sub_lbl.setText(f"0 / {len(visible)} Devices Active")
            self.master_source_lbl.setText("System audio output (All sounds)")

        self.kpi_active.set_value(f"{snap.active_count} / {len(visible)}")
        rate_txt = f"{snap.source_sample_rate / 1000:.1f}".rstrip("0").rstrip(".") + " kHz" if snap.running else "48 kHz"
        self.kpi_rate.set_value(rate_txt)
        lat_txt = f"~{int(round(snap.avg_latency_ms))} ms" if snap.running and snap.avg_latency_ms > 0 else "-- ms"
        self.kpi_latency.set_value(lat_txt)

        self.visualizer.set_levels(snap.spectrum_bars, snap.running)

        if snap.last_error and not self.banner.isVisible():
            self._show_banner(snap.last_error, is_error=True)

        for eid, card in list(self._device_cards.items()):
            dev = by_id.get(eid)
            if dev is None:
                continue
            prof = self.settings.get_or_create_profile(dev)
            tel = snap.device_telemetry.get(eid)
            state = tel.state if tel else OutputState.INACTIVE
            card.update_state(
                dev=dev,
                enabled=prof.enabled,
                volume=prof.volume,
                muted=prof.muted,
                delay_ms=prof.delay_ms,
                state=state,
                palette=self._palette,
            )

        for eid, mcard in list(self._mixer_cards.items()):
            dev = by_id.get(eid)
            if dev is None:
                continue
            prof = self.settings.get_or_create_profile(dev)
            tel = snap.device_telemetry.get(eid)
            mcard.update_state(
                dev=dev,
                volume=prof.volume,
                muted=prof.muted,
                balance=prof.balance,
                delay_ms=prof.delay_ms,
                peak=tel.peak_level if tel else 0.0,
                state=tel.state if tel else OutputState.INACTIVE,
                latency_ms=tel.latency_ms if tel else 0.0,
                fill_ms=tel.buffer_fill_ms if tel else 0.0,
                underruns=tel.underruns if tel else 0,
                palette=self._palette,
            )

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._quitting and self.settings.minimize_to_tray and self.tray.isVisible():
            event.ignore()
            self.hide()
            self.tray.showMessage(
                __app_name__,
                "MultiSync Audio is running in the system tray.",
                QSystemTrayIcon.MessageIcon.Information,
                2500,
            )
            return
        self._shutdown_cleanly()
        event.accept()

    def _quit_app(self) -> None:
        self._quitting = True
        self._shutdown_cleanly()
        QApplication.instance().quit()

    def _shutdown_cleanly(self) -> None:
        self._ui_timer.stop()
        self._device_poll_timer.stop()
        self.engine.shutdown()
        self.settings.save()
        if hasattr(self, "tray"):
            self.tray.hide()
