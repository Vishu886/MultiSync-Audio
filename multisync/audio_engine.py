"""MultiSync Audio real-time WASAPI loopback capture & multi-device streaming engine."""

from __future__ import annotations

import threading
import time
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np
import pyaudiowpatch as pyaudio

from multisync.dsp import (
    CalibrationGenerator,
    DelayLine,
    ResamplerState,
    RingBuffer,
    apply_gain_and_balance,
    compute_spectrum_bars,
    map_channels,
)
from multisync.models import (
    AppSettings,
    AudioDeviceInfo,
    DeviceProfile,
    EngineSnapshot,
    OutputState,
    OutputTelemetry,
)
from multisync.windows_audio import (
    enumerate_output_devices,
    get_default_output_endpoint_id,
    get_endpoint_volume,
    set_default_output_endpoint_id,
    set_endpoint_mute,
    set_endpoint_volume,
)


def resolve_routing_plan(
    devices: List[AudioDeviceInfo],
    selected_ids: List[str],
    capture_source_mode: str = "auto",
    preferred_source_id: Optional[str] = None,
    current_default_id: Optional[str] = None,
) -> Tuple[str, Optional[AudioDeviceInfo], Optional[str], List[AudioDeviceInfo]]:
    """Determine feedback-safe source device and software-streamed target devices.

    Returns:
        (routing_mode, source_device, direct_primary_id, software_targets)
    """
    by_id = {d.endpoint_id: d for d in devices}
    selected_devices = [by_id[eid] for eid in selected_ids if eid in by_id and by_id[eid].pyaudio_index is not None]

    virtual_hubs = [
        d for d in devices
        if d.is_virtual and d.loopback_index is not None and d.pyaudio_index is not None
    ]
    # Prefer stereo virtual sinks (e.g. Steam Streaming Speakers / VB-Audio) over mono virtual mics
    virtual_hubs.sort(key=lambda d: (d.channels < 2, "microphone" in d.friendly_name.lower(), d.friendly_name.lower()))

    if capture_source_mode == "specific" and preferred_source_id and preferred_source_id in by_id:
        src = by_id[preferred_source_id]
        if src.loopback_index is not None:
            if src.is_virtual:
                targets = [d for d in selected_devices if d.endpoint_id != src.endpoint_id]
                return "Virtual Hub", src, None, targets
            direct_id = src.endpoint_id if src.endpoint_id in selected_ids else None
            targets = [d for d in selected_devices if d.endpoint_id != src.endpoint_id]
            return "Direct Mirror", src, direct_id, targets

    use_virtual = False
    if capture_source_mode == "virtual_hub" and virtual_hubs:
        use_virtual = True
    elif capture_source_mode == "auto" and virtual_hubs:
        # Use Virtual Hub when user selected physical/Bluetooth devices not including the hub itself
        non_virtual_selected = [d for d in selected_devices if not d.is_virtual]
        if non_virtual_selected:
            use_virtual = True

    if use_virtual:
        hub = virtual_hubs[0]
        targets = [d for d in selected_devices if d.endpoint_id != hub.endpoint_id]
        return "Virtual Hub", hub, None, targets

    # Direct Mirror Mode: pick default or first selected device with loopback as master source
    src: Optional[AudioDeviceInfo] = None
    if current_default_id and current_default_id in by_id and by_id[current_default_id].loopback_index is not None:
        if current_default_id in selected_ids or not selected_devices:
            src = by_id[current_default_id]
    if src is None:
        for d in selected_devices:
            if d.loopback_index is not None:
                src = d
                break
    if src is None and current_default_id and current_default_id in by_id:
        src = by_id[current_default_id]
    if src is None:
        for d in devices:
            if d.loopback_index is not None:
                src = d
                break

    if src is None:
        return "Stopped", None, None, []

    direct_id = src.endpoint_id if src.endpoint_id in selected_ids else None
    # CRITICAL: Never send software loopback back to the capture source (prevents feedback loop!)
    targets = [d for d in selected_devices if d.endpoint_id != src.endpoint_id]
    return "Direct Mirror", src, direct_id, targets


class OutputStreamWorker:
    """Independent per-device WASAPI output stream with its own buffer, resampler, and delay."""

    def __init__(
        self,
        pa: pyaudio.PyAudio,
        device: AudioDeviceInfo,
        profile: DeviceProfile,
        in_rate: int,
        buffer_ms: int,
        owned_pa: Optional[pyaudio.PyAudio] = None,
    ) -> None:
        self.device = device
        self.profile = profile
        self.in_rate = in_rate
        self.out_rate = max(8000, int(device.sample_rate or 48000))
        self.out_channels = max(1, min(2, int(device.channels or 2)))
        self.buffer_ms = max(10, min(100, int(buffer_ms)))

        frames_per_buffer = max(256, int(self.out_rate * self.buffer_ms / 1000.0))
        target_fill = frames_per_buffer * 2
        capacity = max(frames_per_buffer * 16, int(self.out_rate * 0.5))

        self.ring = RingBuffer(capacity_frames=capacity, channels=self.out_channels, target_fill_frames=target_fill)
        self.resampler = ResamplerState(in_rate=self.in_rate, out_rate=self.out_rate, channels=self.out_channels)
        self.delay_line = DelayLine(sample_rate=self.out_rate, channels=self.out_channels, max_delay_ms=600.0)
        self.delay_line.set_delay_ms(profile.delay_ms)

        self._pa = pa
        self._owned_pa = owned_pa
        self._stream: Optional[pyaudio.Stream] = None
        self._lock = threading.Lock()
        self._peak = 0.0
        self._state = OutputState.INACTIVE
        self._error = ""
        self._hardware_latency_ms = float(self.buffer_ms)
        self._frames_per_buffer = frames_per_buffer

    def start(self) -> bool:
        if self.device.pyaudio_index is None:
            self._state = OutputState.ERROR
            self._error = "Missing WASAPI output index"
            return False
        try:
            self._stream = self._pa.open(
                format=pyaudio.paFloat32,
                channels=self.out_channels,
                rate=self.out_rate,
                output=True,
                output_device_index=self.device.pyaudio_index,
                frames_per_buffer=self._frames_per_buffer,
                stream_callback=self._callback,
            )
            self._hardware_latency_ms = float(self._stream.get_output_latency() * 1000.0)
            self._state = OutputState.ACTIVE
            self._error = ""
            return True
        except Exception as exc:
            self._state = OutputState.ERROR
            self._error = str(exc)
            self._stream = None
            return False

    def stop(self) -> None:
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                if stream.is_active():
                    stream.stop_stream()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
        self.ring.clear()
        self._peak = 0.0
        if self._state == OutputState.ACTIVE:
            self._state = OutputState.INACTIVE
        if self._owned_pa is not None:
            try:
                self._owned_pa.terminate()
            except Exception:
                pass
            self._owned_pa = None

    def is_healthy(self) -> bool:
        if self._stream is None:
            return False
        try:
            return bool(self._stream.is_active())
        except Exception:
            return False

    def mark_disconnected(self, msg: str = "Device disconnected") -> None:
        self.stop()
        self._state = OutputState.DISCONNECTED
        self._error = msg

    def set_delay_ms(self, delay_ms: float) -> None:
        self.profile.delay_ms = max(0.0, min(500.0, float(delay_ms)))
        self.delay_line.set_delay_ms(self.profile.delay_ms)

    def push_frames(self, frames: np.ndarray, in_rate: int) -> None:
        if self._state != OutputState.ACTIVE:
            return
        if in_rate != self.resampler.in_rate:
            self.resampler.in_rate = in_rate
        mapped = map_channels(frames, self.out_channels)
        resampled = self.resampler.process(mapped)
        if resampled.shape[0] > 0:
            self.ring.write(resampled)

    def _callback(self, in_data, frame_count, time_info, status):
        try:
            block = self.ring.read(frame_count)
            delayed = self.delay_line.process(block)
            processed = apply_gain_and_balance(
                delayed,
                volume=self.profile.volume,
                muted=self.profile.muted,
                balance=self.profile.balance,
            )
            peak = float(np.max(np.abs(processed))) if processed.size else 0.0
            self._peak = min(1.0, peak)
            return (np.ascontiguousarray(processed, dtype=np.float32).tobytes(), pyaudio.paContinue)
        except Exception as exc:
            self._state = OutputState.ERROR
            self._error = str(exc)
            silence = np.zeros((frame_count, self.out_channels), dtype=np.float32)
            return (silence.tobytes(), pyaudio.paAbort)

    def get_telemetry(self, input_latency_ms: float) -> OutputTelemetry:
        fill_ms = (self.ring.available_frames() / float(self.out_rate)) * 1000.0
        total_lat = input_latency_ms + self._hardware_latency_ms + fill_ms + self.profile.delay_ms
        return OutputTelemetry(
            endpoint_id=self.device.endpoint_id,
            state=self._state,
            peak_level=self._peak,
            latency_ms=round(total_lat, 1),
            buffer_fill_ms=round(fill_ms, 1),
            underruns=self.ring.underruns,
            overruns=self.ring.overruns,
            error_message=self._error,
        )


class AudioSharingEngine:
    """Headless multi-device WASAPI audio routing engine independent of the UI."""

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self._pa: Optional[pyaudio.PyAudio] = None
        self._lock = threading.RLock()

        self._devices: List[AudioDeviceInfo] = []
        self._workers: Dict[str, OutputStreamWorker] = {}
        self._loopback_stream: Optional[pyaudio.Stream] = None
        self._source_device: Optional[AudioDeviceInfo] = None
        self._direct_primary_id: Optional[str] = None
        self._routing_mode: str = "Stopped"
        self._previous_default_id: Optional[str] = None
        self._switched_default: bool = False

        self._running: bool = False
        self._calibrating: bool = False
        self._calib_gen: Optional[CalibrationGenerator] = None
        self._in_rate: int = 48000
        self._in_channels: int = 2
        self._in_latency_ms: float = 20.0
        self._master_peak: float = 0.0
        self._spectrum: List[float] = [0.0] * 24
        self._last_error: str = ""

        self._monitor_stop = threading.Event()
        self._monitor_thread: Optional[threading.Thread] = None
        self._on_devices_changed: Optional[Callable[[List[AudioDeviceInfo]], None]] = None

    def set_devices_callback(self, cb: Optional[Callable[[List[AudioDeviceInfo]], None]]) -> None:
        self._on_devices_changed = cb

    def _ensure_pa(self) -> pyaudio.PyAudio:
        if self._pa is None:
            self._pa = pyaudio.PyAudio()
        return self._pa

    def refresh_devices(self, reinit_pa: bool = False) -> List[AudioDeviceInfo]:
        with self._lock:
            if reinit_pa and not self._running and self._pa is not None:
                try:
                    self._pa.terminate()
                except Exception:
                    pass
                self._pa = None
            pa = self._ensure_pa()
            self._devices = enumerate_output_devices(pa)
            for dev in self._devices:
                self.settings.get_or_create_profile(dev)
            return list(self._devices)

    def get_devices(self) -> List[AudioDeviceInfo]:
        with self._lock:
            if not self._devices:
                return self.refresh_devices()
            return list(self._devices)

    def start(self) -> Tuple[bool, str]:
        with self._lock:
            if self._running:
                return True, "Already running"

            # Re-initialize PyAudio cleanly on fresh start to pick up hot-plugged devices
            if self._pa is not None:
                try:
                    self._pa.terminate()
                except Exception:
                    pass
                self._pa = None

            pa = self._ensure_pa()
            self._devices = enumerate_output_devices(pa)
            for dev in self._devices:
                self.settings.get_or_create_profile(dev)

            selected_ids = [
                eid for eid, prof in self.settings.device_profiles.items() if prof.enabled
            ]
            current_default = get_default_output_endpoint_id()

            mode, source, direct_id, targets = resolve_routing_plan(
                self._devices,
                selected_ids,
                capture_source_mode=self.settings.capture_source_mode,
                preferred_source_id=self.settings.preferred_source_id,
                current_default_id=current_default,
            )

            if source is None or source.loopback_index is None:
                self._last_error = "No compatible WASAPI loopback audio source found."
                return False, self._last_error

            if not targets and direct_id is None:
                self._last_error = "Select at least one output device to share audio."
                return False, self._last_error

            self._previous_default_id = current_default
            self._switched_default = False
            if source.endpoint_id != current_default:
                if set_default_output_endpoint_id(source.endpoint_id):
                    self._switched_default = True
                    time.sleep(0.12)  # Allow CoreAudio to transition default endpoint

            # In Virtual Hub mode, keep the virtual loopback bus at 100% (1.0) so Windows
            # does not double-attenuate audio before target device hardware volumes apply.
            if mode == "Virtual Hub":
                set_endpoint_volume(source.endpoint_id, 1.0)
            else:
                set_endpoint_volume(source.endpoint_id, self.settings.master_volume)
            set_endpoint_mute(source.endpoint_id, False)

            self._source_device = source
            self._direct_primary_id = direct_id
            self._routing_mode = mode
            self._in_rate = int(source.loopback_sample_rate or source.sample_rate or 48000)
            self._in_channels = max(1, int(source.loopback_channels or source.channels or 2))
            self._calib_gen = CalibrationGenerator(sample_rate=self._in_rate, channels=self._in_channels)
            self._last_error = ""

            # Start independent output workers first so buffers are ready when loopback starts
            self._workers.clear()
            for dev in targets:
                prof = self.settings.get_or_create_profile(dev)
                worker = OutputStreamWorker(
                    pa=pa,
                    device=dev,
                    profile=prof,
                    in_rate=self._in_rate,
                    buffer_ms=self.settings.buffer_ms,
                )
                worker.start()
                self._workers[dev.endpoint_id] = worker

            # Open WASAPI loopback input stream
            in_frames = max(256, int(self._in_rate * self.settings.buffer_ms / 1000.0))
            try:
                self._loopback_stream = pa.open(
                    format=pyaudio.paFloat32,
                    channels=self._in_channels,
                    rate=self._in_rate,
                    input=True,
                    input_device_index=source.loopback_index,
                    frames_per_buffer=in_frames,
                    stream_callback=self._loopback_callback,
                )
                self._in_latency_ms = float(self._loopback_stream.get_input_latency() * 1000.0)
            except Exception as exc:
                self._last_error = f"Failed to open WASAPI loopback on {source.short_name}: {exc}"
                self._cleanup_streams()
                return False, self._last_error

            self._running = True
            self._start_monitor()
            return True, f"Streaming via {mode} ({source.short_name})"

    def stop(self) -> None:
        with self._lock:
            self._running = False
            self._calibrating = False
            self._stop_monitor()
            self._cleanup_streams()
            self._restore_default_endpoint()
            self._routing_mode = "Stopped"
            self._source_device = None
            self._direct_primary_id = None
            self._master_peak = 0.0
            self._spectrum = [0.0] * 24

    def restart(self) -> Tuple[bool, str]:
        self.stop()
        time.sleep(0.15)
        return self.start()

    def shutdown(self) -> None:
        self.stop()
        with self._lock:
            if self._pa is not None:
                try:
                    self._pa.terminate()
                except Exception:
                    pass
                self._pa = None

    def _cleanup_streams(self) -> None:
        lb = self._loopback_stream
        self._loopback_stream = None
        if lb is not None:
            try:
                if lb.is_active():
                    lb.stop_stream()
            except Exception:
                pass
            try:
                lb.close()
            except Exception:
                pass
        for w in list(self._workers.values()):
            w.stop()
        self._workers.clear()

    def _restore_default_endpoint(self) -> None:
        if self._switched_default and self._previous_default_id:
            set_default_output_endpoint_id(self._previous_default_id)
            self._switched_default = False

    def _loopback_callback(self, in_data, frame_count, time_info, status):
        try:
            raw = np.frombuffer(in_data, dtype=np.float32)
            frames = raw.reshape((-1, self._in_channels))
            if self._calibrating and self._calib_gen is not None:
                frames = self._calib_gen.next_block(frames.shape[0])

            peak, bars = compute_spectrum_bars(frames, num_bars=24)
            # Smooth falloff for pleasing meter motion
            self._master_peak = max(peak, self._master_peak * 0.72)
            self._spectrum = [
                max(new_b, old_b * 0.68) for new_b, old_b in zip(bars, self._spectrum)
            ]

            # In Virtual Hub mode, apply software master_volume once here (bus stays at 1.0)
            if self._routing_mode == "Virtual Hub" and self.settings.master_volume < 0.999:
                frames = frames * max(0.0, min(1.0, float(self.settings.master_volume)))

            for worker in list(self._workers.values()):
                worker.push_frames(frames, self._in_rate)

            return (None, pyaudio.paContinue)
        except Exception as exc:
            self._last_error = str(exc)
            return (None, pyaudio.paContinue)

    def _start_monitor(self) -> None:
        self._monitor_stop.clear()
        if self._monitor_thread is not None and self._monitor_thread.is_alive():
            return
        self._monitor_thread = threading.Thread(target=self._monitor_loop, daemon=True, name="MultiSyncMonitor")
        self._monitor_thread.start()

    def _stop_monitor(self) -> None:
        self._monitor_stop.set()
        if self._monitor_thread is not None and self._monitor_thread.is_alive():
            self._monitor_thread.join(timeout=1.5)
        self._monitor_thread = None

    def _monitor_loop(self) -> None:
        while not self._monitor_stop.wait(1.5):
            try:
                with self._lock:
                    if not self._running:
                        break
                    # Check worker health
                    for eid, worker in list(self._workers.items()):
                        if worker._state == OutputState.ACTIVE and not worker.is_healthy():
                            worker.mark_disconnected("Bluetooth or audio stream interrupted")

                    # Enumerate current devices using fresh PyAudio snapshot for hot-plug detection
                    temp_pa = pyaudio.PyAudio()
                    try:
                        fresh = enumerate_output_devices(temp_pa)
                    finally:
                        temp_pa.terminate()

                    self._devices = fresh
                    fresh_by_id = {d.endpoint_id: d for d in fresh}

                    # If source disconnected, attempt graceful restart or stop
                    if self._source_device and self._source_device.endpoint_id not in fresh_by_id:
                        self._last_error = f"Source {self._source_device.short_name} disconnected."
                        self.stop()
                        break

                    # Auto-reconnect enabled workers whose endpoint reappeared
                    if self.settings.auto_reconnect and self._pa is not None:
                        for eid, prof in self.settings.device_profiles.items():
                            if not prof.enabled:
                                continue
                            if self._source_device and eid == self._source_device.endpoint_id:
                                continue
                            existing = self._workers.get(eid)
                            if eid in fresh_by_id and fresh_by_id[eid].pyaudio_index is not None:
                                if existing is None or existing._state in (OutputState.DISCONNECTED, OutputState.ERROR):
                                    # Need fresh PA index mapping on main PA if newly plugged
                                    self._reconnect_worker(eid)

                    if self._on_devices_changed:
                        self._on_devices_changed(list(fresh))
            except Exception:
                pass

    def _reconnect_worker(self, endpoint_id: str) -> None:
        # Refresh main PA device table only if needed (safe while loopback runs? PyAudio caches device list at init!)
        # Note: PortAudio caches device indices on PyAudio() creation. When a BT device reconnects,
        # its new index requires a fresh PyAudio instance — we can safely spin up a dedicated PyAudio for the reconnected worker or restart engine cleanly!
        pa_new = pyaudio.PyAudio()
        fresh = enumerate_output_devices(pa_new)
        dev = next((d for d in fresh if d.endpoint_id == endpoint_id), None)
        if dev is None or dev.pyaudio_index is None:
            pa_new.terminate()
            return
        prof = self.settings.get_or_create_profile(dev)
        old = self._workers.get(endpoint_id)
        if old is not None:
            old.stop()
        worker = OutputStreamWorker(
            pa=pa_new,
            device=dev,
            profile=prof,
            in_rate=self._in_rate,
            buffer_ms=self.settings.buffer_ms,
            owned_pa=pa_new,
        )
        if worker.start():
            self._workers[endpoint_id] = worker
        else:
            pa_new.terminate()

    # ---- Live Controls ----

    def set_device_enabled(self, endpoint_id: str, enabled: bool) -> None:
        with self._lock:
            prof = self.settings.device_profiles.get(endpoint_id)
            if prof is None:
                dev = next((d for d in self._devices if d.endpoint_id == endpoint_id), None)
                if dev is None:
                    return
                prof = self.settings.get_or_create_profile(dev)
            prof.enabled = bool(enabled)

            if not self._running:
                return

            # If toggling the direct primary device in Direct Mirror mode, restart plan cleanly
            if self._source_device and endpoint_id == self._source_device.endpoint_id:
                if enabled:
                    self._direct_primary_id = endpoint_id
                    set_endpoint_mute(endpoint_id, prof.muted)
                else:
                    set_endpoint_mute(endpoint_id, True)
                    self._direct_primary_id = None
                return

            if enabled:
                if endpoint_id in self._workers and self._workers[endpoint_id]._state == OutputState.ACTIVE:
                    return
                dev = next((d for d in self._devices if d.endpoint_id == endpoint_id), None)
                if dev and dev.pyaudio_index is not None and self._pa is not None:
                    w = OutputStreamWorker(
                        pa=self._pa,
                        device=dev,
                        profile=prof,
                        in_rate=self._in_rate,
                        buffer_ms=self.settings.buffer_ms,
                    )
                    w.start()
                    self._workers[endpoint_id] = w
            else:
                w = self._workers.pop(endpoint_id, None)
                if w is not None:
                    w.stop()

    def set_device_volume(self, endpoint_id: str, volume: float) -> None:
        vol = max(0.0, min(1.5, float(volume)))
        with self._lock:
            if endpoint_id in self.settings.device_profiles:
                self.settings.device_profiles[endpoint_id].volume = vol
            if self._running and endpoint_id == self._direct_primary_id:
                set_endpoint_volume(endpoint_id, min(1.0, vol))

    def set_device_muted(self, endpoint_id: str, muted: bool) -> None:
        with self._lock:
            if endpoint_id in self.settings.device_profiles:
                self.settings.device_profiles[endpoint_id].muted = bool(muted)
            if self._running and endpoint_id == self._direct_primary_id:
                set_endpoint_mute(endpoint_id, bool(muted))

    def set_device_balance(self, endpoint_id: str, balance: float) -> None:
        bal = max(-1.0, min(1.0, float(balance)))
        with self._lock:
            if endpoint_id in self.settings.device_profiles:
                self.settings.device_profiles[endpoint_id].balance = bal

    def set_device_delay(self, endpoint_id: str, delay_ms: float) -> None:
        d = max(0.0, min(500.0, float(delay_ms)))
        with self._lock:
            if endpoint_id in self.settings.device_profiles:
                self.settings.device_profiles[endpoint_id].delay_ms = d
            if endpoint_id in self._workers:
                self._workers[endpoint_id].set_delay_ms(d)

    def set_master_volume(self, scalar: float) -> None:
        s = max(0.0, min(1.0, float(scalar)))
        with self._lock:
            self.settings.master_volume = s
            if self._running and self._routing_mode == "Virtual Hub":
                # Virtual Hub endpoint stays at 100% to avoid double attenuation;
                # master_volume scales the shared stream directly in _loopback_callback.
                if self._source_device is not None:
                    set_endpoint_volume(self._source_device.endpoint_id, 1.0)
                return
            target_id = (
                self._source_device.endpoint_id
                if self._source_device is not None
                else get_default_output_endpoint_id()
            )
            if target_id:
                set_endpoint_volume(target_id, s)

    def sync_master_volume_from_windows(self) -> float:
        if self._running and self._routing_mode == "Virtual Hub":
            return self.settings.master_volume
        # Default Master Audio at 100% when using Virtual Hub so playback is never suppressed
        if self.settings.capture_source_mode in ("auto", "virtual_hub"):
            return self.settings.master_volume
        target_id = (
            self._source_device.endpoint_id
            if self._source_device is not None
            else get_default_output_endpoint_id()
        )
        if target_id:
            vol, _ = get_endpoint_volume(target_id)
            self.settings.master_volume = vol
        return self.settings.master_volume

    def set_calibrating(self, enabled: bool) -> None:
        with self._lock:
            self._calibrating = bool(enabled)

    def get_snapshot(self) -> EngineSnapshot:
        with self._lock:
            telemetry: Dict[str, OutputTelemetry] = {}
            latencies: List[float] = []
            active_count = 0

            if self._running and self._direct_primary_id:
                telemetry[self._direct_primary_id] = OutputTelemetry(
                    endpoint_id=self._direct_primary_id,
                    state=OutputState.PRIMARY_DIRECT,
                    peak_level=self._master_peak,
                    latency_ms=round(self._in_latency_ms, 1),
                    buffer_fill_ms=0.0,
                )
                active_count += 1
                latencies.append(self._in_latency_ms)

            for eid, w in self._workers.items():
                t = w.get_telemetry(self._in_latency_ms)
                telemetry[eid] = t
                if t.state == OutputState.ACTIVE:
                    active_count += 1
                    latencies.append(t.latency_ms)

            selected_count = sum(
                1
                for d in self._devices
                if self.settings.device_profiles.get(d.endpoint_id, DeviceProfile(d.endpoint_id)).enabled
            )
            avg_lat = round(sum(latencies) / len(latencies), 1) if latencies else 0.0

            return EngineSnapshot(
                running=self._running,
                routing_mode=self._routing_mode,
                source_name=self._source_device.short_name if self._source_device else "",
                source_endpoint_id=self._source_device.endpoint_id if self._source_device else "",
                source_sample_rate=self._in_rate,
                master_peak=self._master_peak if self._running else 0.0,
                spectrum_bars=list(self._spectrum) if self._running else [0.0] * 24,
                active_count=active_count,
                selected_count=selected_count,
                avg_latency_ms=avg_lat,
                calibrating=self._calibrating,
                device_telemetry=telemetry,
                last_error=self._last_error,
            )
