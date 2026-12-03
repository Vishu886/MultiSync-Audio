"""Data models and persistent JSON configuration for MultiSync Audio."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional


class DeviceTransport(str, Enum):
    BLUETOOTH_A2DP = "Bluetooth A2DP"
    BLUETOOTH_HFP = "Bluetooth Hands-Free"
    VIRTUAL = "Virtual Audio"
    WIRED = "Wired / HDMI"


class OutputState(str, Enum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    RECONNECTING = "RECONNECTING"
    DISCONNECTED = "DISCONNECTED"
    ERROR = "ERROR"
    PRIMARY_DIRECT = "PRIMARY"


@dataclass
class AudioDeviceInfo:
    endpoint_id: str
    friendly_name: str
    short_name: str
    transport: DeviceTransport
    form_factor: str
    sample_rate: int
    channels: int
    is_default: bool = False
    is_present: bool = True
    is_virtual: bool = False
    is_bluetooth: bool = False
    is_hands_free: bool = False
    bluetooth_mac: Optional[str] = None
    battery_percent: Optional[int] = None
    pyaudio_index: Optional[int] = None
    loopback_index: Optional[int] = None
    loopback_sample_rate: Optional[int] = None
    loopback_channels: Optional[int] = None
    sibling_endpoint_id: Optional[str] = None


@dataclass
class DeviceProfile:
    endpoint_id: str
    friendly_name: str = ""
    enabled: bool = False
    volume: float = 1.0  # 0.0 to 1.5
    muted: bool = False
    balance: float = 0.0  # -1.0 (L) to +1.0 (R)
    delay_ms: float = 0.0  # 0 to 500 ms


@dataclass
class OutputTelemetry:
    endpoint_id: str
    state: OutputState = OutputState.INACTIVE
    peak_level: float = 0.0
    latency_ms: float = 0.0
    buffer_fill_ms: float = 0.0
    underruns: int = 0
    overruns: int = 0
    error_message: str = ""


@dataclass
class EngineSnapshot:
    running: bool = False
    routing_mode: str = "Stopped"  # "Virtual Hub" | "Direct Mirror" | "Stopped"
    source_name: str = ""
    source_endpoint_id: str = ""
    source_sample_rate: int = 48000
    master_peak: float = 0.0
    spectrum_bars: List[float] = field(default_factory=lambda: [0.0] * 24)
    active_count: int = 0
    selected_count: int = 0
    avg_latency_ms: float = 0.0
    calibrating: bool = False
    device_telemetry: Dict[str, OutputTelemetry] = field(default_factory=dict)
    last_error: str = ""


@dataclass
class AppSettings:
    capture_source_mode: str = "auto"  # "auto" | "virtual_hub" | "default_mirror" | "specific"
    preferred_source_id: Optional[str] = None
    sample_rate_preference: int = 48000
    buffer_ms: int = 20  # 10, 20, 40, 60
    default_delay_ms: float = 0.0
    theme: str = "sage_ivory"  # "sage_ivory" | "sage_dark"
    minimize_to_tray: bool = True
    auto_reconnect: bool = True
    remember_devices: bool = True
    start_sharing_on_launch: bool = False
    show_wired_devices: bool = True
    show_hands_free: bool = False
    master_volume: float = 1.0
    settings_version: int = 2
    device_profiles: Dict[str, DeviceProfile] = field(default_factory=dict)

    @classmethod
    def config_path(cls) -> Path:
        appdata = os.environ.get("APPDATA")
        if appdata:
            base = Path(appdata) / "MultiSyncAudio"
        else:
            base = Path.home() / ".multisync_audio"
        base.mkdir(parents=True, exist_ok=True)
        return base / "settings.json"

    def save(self, path: Optional[Path] = None) -> None:
        target = path or self.config_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(self)
        target.write_text(json.dumps(data, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "AppSettings":
        target = path or cls.config_path()
        if not target.exists():
            return cls()
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except Exception:
            return cls()

        profiles: Dict[str, DeviceProfile] = {}
        for eid, pdata in (raw.get("device_profiles") or {}).items():
            if isinstance(pdata, dict):
                profiles[eid] = DeviceProfile(
                    endpoint_id=pdata.get("endpoint_id", eid),
                    friendly_name=pdata.get("friendly_name", ""),
                    enabled=bool(pdata.get("enabled", False)),
                    volume=float(pdata.get("volume", 1.0)),
                    muted=bool(pdata.get("muted", False)),
                    balance=float(pdata.get("balance", 0.0)),
                    delay_ms=float(pdata.get("delay_ms", 0.0)),
                )

        loaded_ver = int(raw.get("settings_version", 1))
        master_vol = 1.0 if loaded_ver < 2 else float(raw.get("master_volume", 1.0))

        return cls(
            capture_source_mode=str(raw.get("capture_source_mode", "auto")),
            preferred_source_id=raw.get("preferred_source_id"),
            sample_rate_preference=int(raw.get("sample_rate_preference", 48000)),
            buffer_ms=int(raw.get("buffer_ms", 20)),
            default_delay_ms=float(raw.get("default_delay_ms", 0.0)),
            theme=str(raw.get("theme", "sage_ivory")),
            minimize_to_tray=bool(raw.get("minimize_to_tray", True)),
            auto_reconnect=bool(raw.get("auto_reconnect", True)),
            remember_devices=bool(raw.get("remember_devices", True)),
            start_sharing_on_launch=bool(raw.get("start_sharing_on_launch", False)),
            show_wired_devices=bool(raw.get("show_wired_devices", True)),
            show_hands_free=bool(raw.get("show_hands_free", False)),
            master_volume=master_vol,
            settings_version=2,
            device_profiles=profiles,
        )

    def get_or_create_profile(self, device: AudioDeviceInfo) -> DeviceProfile:
        prof = self.device_profiles.get(device.endpoint_id)
        if prof is None:
            prof = DeviceProfile(
                endpoint_id=device.endpoint_id,
                friendly_name=device.friendly_name,
                enabled=False,
                volume=1.0,
                muted=False,
                balance=0.0,
                delay_ms=self.default_delay_ms,
            )
            self.device_profiles[device.endpoint_id] = prof
        else:
            prof.friendly_name = device.friendly_name
        return prof
