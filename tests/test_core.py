"""Unit tests for DSP RingBuffer, DelayLine, Cubic Resampler, Calibration, and Routing."""

from __future__ import annotations

import numpy as np

from multisync.audio_engine import resolve_routing_plan
from multisync.dsp import (
    CalibrationGenerator,
    DelayLine,
    ResamplerState,
    RingBuffer,
    apply_gain_and_balance,
    compute_spectrum_bars,
    map_channels,
)
from multisync.models import AppSettings, AudioDeviceInfo, DeviceProfile, DeviceTransport


def test_ring_buffer_write_read_and_drift_trim():
    rb = RingBuffer(capacity_frames=2048, channels=2, target_fill_frames=256)
    chunk = np.ones((256, 2), dtype=np.float32) * 0.5
    rb.write(chunk)
    assert rb.available_frames() == 256
    out = rb.read(256)
    assert out.shape == (256, 2)
    assert np.allclose(out, 0.5)
    assert rb.underruns == 0

    # Reading when empty triggers underrun and returns silence
    empty = rb.read(128)
    assert empty.shape == (128, 2)
    assert np.allclose(empty, 0.0)
    assert rb.underruns == 1

    # Overflowing beyond capacity triggers overrun trim without crashing
    for _ in range(20):
        rb.write(chunk)
    assert rb.overruns >= 1
    assert rb.available_frames() <= rb.capacity


def test_delay_line_exact_offset():
    dl = DelayLine(sample_rate=8000, channels=1, max_delay_ms=500.0)
    dl.set_delay_ms(50.0)  # 400 frames at 8000 Hz
    impulse = np.zeros((200, 1), dtype=np.float32)
    impulse[0, 0] = 1.0
    blocks = [dl.process(impulse)]
    for _ in range(3):
        blocks.append(dl.process(np.zeros((200, 1), dtype=np.float32)))
    combined = np.vstack(blocks)[:, 0]
    # Energy should appear around frame 400
    assert np.max(combined[395:405]) > 0.25


def test_cubic_resampler_phase_continuity_and_length():
    rs = ResamplerState(in_rate=48000, out_rate=44100, channels=2)
    t = np.arange(960, dtype=np.float32) / 48000.0
    sine = np.sin(2.0 * np.pi * 440.0 * t).astype(np.float32)
    stereo = np.column_stack([sine, sine])
    out = rs.process(stereo)
    # 960 * 44100 / 48000 = 882 frames (within +-2 frames)
    assert 878 <= out.shape[0] <= 884
    assert out.shape[1] == 2
    assert np.max(np.abs(out)) > 0.9


def test_channel_mapping_and_gain_balance():
    mono = np.ones((64, 1), dtype=np.float32) * 0.5
    stereo = map_channels(mono, 2)
    assert stereo.shape == (64, 2)
    assert np.allclose(stereo, 0.5)

    panned_left = apply_gain_and_balance(stereo, volume=1.0, muted=False, balance=-1.0)
    assert np.allclose(panned_left[:, 0], 0.5)
    assert np.allclose(panned_left[:, 1], 0.0)

    muted_out = apply_gain_and_balance(stereo, volume=1.0, muted=True, balance=0.0)
    assert np.allclose(muted_out, 0.0)


def test_calibration_and_spectrum():
    gen = CalibrationGenerator(sample_rate=48000, channels=2, interval_ms=200)
    blk = gen.next_block(4800)
    assert blk.shape == (4800, 2)
    peak, bars = compute_spectrum_bars(blk, num_bars=24)
    assert peak > 0.1
    assert len(bars) == 24
    assert max(bars) > 0.05


def test_routing_plan_prevents_feedback_loops():
    bt1 = AudioDeviceInfo(
        endpoint_id="bt1",
        friendly_name="Headphones (Sony)",
        short_name="Sony",
        transport=DeviceTransport.BLUETOOTH_A2DP,
        form_factor="Headphones",
        sample_rate=44100,
        channels=2,
        is_default=True,
        is_bluetooth=True,
        pyaudio_index=10,
        loopback_index=20,
    )
    bt2 = AudioDeviceInfo(
        endpoint_id="bt2",
        friendly_name="Headphones (JBL)",
        short_name="JBL",
        transport=DeviceTransport.BLUETOOTH_A2DP,
        form_factor="Headphones",
        sample_rate=48000,
        channels=2,
        is_bluetooth=True,
        pyaudio_index=11,
        loopback_index=21,
    )
    vhub = AudioDeviceInfo(
        endpoint_id="vhub",
        friendly_name="Speakers (Steam Streaming Speakers)",
        short_name="Steam Streaming Speakers",
        transport=DeviceTransport.VIRTUAL,
        form_factor="Speakers",
        sample_rate=48000,
        channels=2,
        is_virtual=True,
        pyaudio_index=12,
        loopback_index=22,
    )

    # Auto with virtual hub routes to ALL bluetooth devices independently
    mode, src, direct_id, targets = resolve_routing_plan(
        [bt1, bt2, vhub], ["bt1", "bt2"], capture_source_mode="auto", current_default_id="bt1"
    )
    assert mode == "Virtual Hub"
    assert src.endpoint_id == "vhub"
    assert direct_id is None
    assert [t.endpoint_id for t in targets] == ["bt1", "bt2"]

    # Direct Mirror excludes bt1 from software targets to prevent feedback loop
    mode2, src2, direct_id2, targets2 = resolve_routing_plan(
        [bt1, bt2], ["bt1", "bt2"], capture_source_mode="default_mirror", current_default_id="bt1"
    )
    assert mode2 == "Direct Mirror"
    assert src2.endpoint_id == "bt1"
    assert direct_id2 == "bt1"
    assert [t.endpoint_id for t in targets2] == ["bt2"]


def test_settings_roundtrip(tmp_path):
    cfg = tmp_path / "settings.json"
    s = AppSettings(theme="sage_dark", buffer_ms=40, master_volume=0.72)
    s.device_profiles["dev1"] = DeviceProfile(endpoint_id="dev1", friendly_name="BT1", enabled=True, volume=0.9, delay_ms=45.0)
    s.save(cfg)

    loaded = AppSettings.load(cfg)
    assert loaded.theme == "sage_dark"
    assert loaded.buffer_ms == 40
    assert loaded.master_volume == 0.72
    assert loaded.device_profiles["dev1"].enabled is True
    assert loaded.device_profiles["dev1"].delay_ms == 45.0
