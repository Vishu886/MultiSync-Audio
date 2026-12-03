"""Real-time DSP utilities: RingBuffer, DelayLine, Cubic Resampler, Spectrum & Calibration."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import numpy as np


class RingBuffer:
    """Thread-safe circular float32 frame buffer with drift protection."""

    def __init__(self, capacity_frames: int, channels: int, target_fill_frames: int) -> None:
        self.capacity = max(int(capacity_frames), 1024)
        self.channels = max(int(channels), 1)
        self.target_fill = max(0, min(int(target_fill_frames), self.capacity // 2))
        self._buf = np.zeros((self.capacity, self.channels), dtype=np.float32)
        self._read_pos = 0
        self._write_pos = 0
        self._size = 0
        self._lock = threading.Lock()
        self.underruns = 0
        self.overruns = 0
        self._primed = False

    def clear(self) -> None:
        with self._lock:
            self._read_pos = 0
            self._write_pos = 0
            self._size = 0
            self._primed = False
            self._buf.fill(0.0)

    def available_frames(self) -> int:
        with self._lock:
            return self._size

    def write(self, frames: np.ndarray) -> None:
        if frames.size == 0:
            return
        n = int(frames.shape[0])
        if n >= self.capacity:
            frames = frames[-self.capacity :]
            n = self.capacity

        with self._lock:
            # If clock drift causes excessive buildup, trim oldest frames back toward target_fill + block
            max_allowed = max(self.capacity - n, self.target_fill + n * 3)
            if self._size > max_allowed:
                drop = self._size - max(self.target_fill, n)
                self._read_pos = (self._read_pos + drop) % self.capacity
                self._size -= drop
                self.overruns += 1

            first = min(n, self.capacity - self._write_pos)
            self._buf[self._write_pos : self._write_pos + first] = frames[:first]
            rem = n - first
            if rem > 0:
                self._buf[:rem] = frames[first:]
            self._write_pos = (self._write_pos + n) % self.capacity
            self._size += n
            if self._size >= self.target_fill:
                self._primed = True

    def read(self, num_frames: int) -> np.ndarray:
        if num_frames <= 0:
            return np.zeros((0, self.channels), dtype=np.float32)

        out = np.zeros((num_frames, self.channels), dtype=np.float32)
        with self._lock:
            if not self._primed and self._size < self.target_fill:
                return out

            if self._size < num_frames:
                take = self._size
                if take > 0:
                    first = min(take, self.capacity - self._read_pos)
                    out[:first] = self._buf[self._read_pos : self._read_pos + first]
                    rem = take - first
                    if rem > 0:
                        out[first:take] = self._buf[:rem]
                    self._read_pos = (self._read_pos + take) % self.capacity
                    self._size = 0
                self._primed = False
                self.underruns += 1
                return out

            first = min(num_frames, self.capacity - self._read_pos)
            out[:first] = self._buf[self._read_pos : self._read_pos + first]
            rem = num_frames - first
            if rem > 0:
                out[first:] = self._buf[:rem]
            self._read_pos = (self._read_pos + num_frames) % self.capacity
            self._size -= num_frames
            return out


class DelayLine:
    """Smooth real-time audio delay line (0 to 500+ ms) without stream restarts."""

    def __init__(self, sample_rate: int, channels: int, max_delay_ms: float = 600.0) -> None:
        self.sample_rate = max(int(sample_rate), 8000)
        self.channels = max(int(channels), 1)
        self.max_frames = int(self.sample_rate * max_delay_ms / 1000.0) + 2048
        self._buf = np.zeros((self.max_frames, self.channels), dtype=np.float32)
        self._write_pos = 0
        self._delay_frames = 0
        self._target_delay_frames = 0
        self._lock = threading.Lock()

    def set_delay_ms(self, delay_ms: float) -> None:
        clamped = max(0.0, min(float(delay_ms), 500.0))
        frames = int(round(clamped * self.sample_rate / 1000.0))
        with self._lock:
            self._target_delay_frames = min(frames, self.max_frames - 1)

    def process(self, frames: np.ndarray) -> np.ndarray:
        n = int(frames.shape[0])
        if n == 0:
            return frames

        with self._lock:
            target = self._target_delay_frames
            current = self._delay_frames

            # Write incoming frames into circular buffer
            first = min(n, self.max_frames - self._write_pos)
            self._buf[self._write_pos : self._write_pos + first] = frames[:first]
            rem = n - first
            if rem > 0:
                self._buf[:rem] = frames[first:]
            new_write_pos = (self._write_pos + n) % self.max_frames

            if current == 0 and target == 0:
                self._write_pos = new_write_pos
                return frames

            # Read delayed block
            read_cur = (new_write_pos - n - current) % self.max_frames
            out = self._read_block(read_cur, n)

            if current != target:
                read_tgt = (new_write_pos - n - target) % self.max_frames
                tgt_block = self._read_block(read_tgt, n)
                fade = np.linspace(0.0, 1.0, n, dtype=np.float32)[:, None]
                out = out * (1.0 - fade) + tgt_block * fade
                self._delay_frames = target

            self._write_pos = new_write_pos
            return out

    def _read_block(self, start: int, n: int) -> np.ndarray:
        out = np.empty((n, self.channels), dtype=np.float32)
        first = min(n, self.max_frames - start)
        out[:first] = self._buf[start : start + first]
        rem = n - first
        if rem > 0:
            out[first:] = self._buf[:rem]
        return out


@dataclass
class ResamplerState:
    """Continuous-phase Catmull-Rom 4-point cubic resampler state."""

    in_rate: int
    out_rate: int
    channels: int
    frac_pos: float = 0.0
    history: np.ndarray = field(init=False)

    def __post_init__(self) -> None:
        self.history = np.zeros((3, max(1, self.channels)), dtype=np.float32)

    def process(self, frames: np.ndarray) -> np.ndarray:
        if frames.shape[0] == 0:
            return frames
        if self.in_rate == self.out_rate:
            if frames.shape[0] >= 3:
                self.history = frames[-3:].copy()
            return frames

        # Prepend 3 overlap frames from previous block for seamless cubic interpolation
        ext = np.vstack((self.history, frames))
        n_in = frames.shape[0]
        step = float(self.in_rate) / float(self.out_rate)

        # Indices relative to ext where index 1 corresponds to frames[0]
        start_pos = 1.0 + self.frac_pos
        max_pos = 1.0 + n_in
        if start_pos >= max_pos:
            self.frac_pos -= n_in
            self.history = ext[-3:].copy()
            return np.zeros((0, self.channels), dtype=np.float32)

        count = int(np.floor((max_pos - start_pos) / step))
        if count <= 0:
            # Check if start_pos itself is valid
            if start_pos < max_pos:
                count = 1
            else:
                self.frac_pos -= n_in
                self.history = ext[-3:].copy()
                return np.zeros((0, self.channels), dtype=np.float32)

        positions = start_pos + np.arange(count, dtype=np.float64) * step
        # Ensure last position doesn't exceed ext bounds (idx+2 < len(ext) => idx <= n_in)
        valid = positions < (1.0 + n_in - 1e-9)
        positions = positions[valid]
        if positions.size == 0:
            self.frac_pos -= n_in
            self.history = ext[-3:].copy()
            return np.zeros((0, self.channels), dtype=np.float32)

        idx = np.floor(positions).astype(np.int64)
        t = (positions - idx).astype(np.float32)[:, None]

        # Clamp safety for Catmull-Rom 4-tap window [idx-1, idx, idx+1, idx+2]
        max_idx = ext.shape[0] - 3
        idx = np.clip(idx, 1, max_idx)

        p0 = ext[idx - 1]
        p1 = ext[idx]
        p2 = ext[idx + 1]
        p3 = ext[idx + 2]

        t2 = t * t
        t3 = t2 * t
        out = 0.5 * (
            (2.0 * p1)
            + (-p0 + p2) * t
            + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
            + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
        )

        next_pos = float(positions[-1]) + step
        self.frac_pos = next_pos - (1.0 + n_in)
        self.history = ext[-3:].copy()
        return out.astype(np.float32, copy=False)


def map_channels(frames: np.ndarray, target_channels: int) -> np.ndarray:
    """Convert audio frame array (N, src_ch) to (N, target_channels)."""
    src_ch = int(frames.shape[1]) if frames.ndim == 2 else 1
    if frames.ndim == 1:
        frames = frames[:, None]
    if src_ch == target_channels:
        return frames
    if target_channels == 1:
        return np.mean(frames, axis=1, keepdims=True, dtype=np.float32)
    if src_ch == 1 and target_channels == 2:
        return np.repeat(frames, 2, axis=1)
    if src_ch >= 2 and target_channels == 2:
        return frames[:, :2]
    if target_channels > src_ch:
        out = np.zeros((frames.shape[0], target_channels), dtype=np.float32)
        out[:, :src_ch] = frames
        return out
    return frames[:, :target_channels]


def apply_gain_and_balance(
    frames: np.ndarray,
    volume: float,
    muted: bool,
    balance: float = 0.0,
) -> np.ndarray:
    """Apply volume (0..1.5), mute, stereo balance (-1..+1), and soft-clip safety."""
    if muted or volume <= 0.0001:
        return np.zeros_like(frames)

    vol = max(0.0, min(float(volume), 1.5))
    bal = max(-1.0, min(float(balance), 1.0))

    if frames.shape[1] >= 2 and abs(bal) > 0.001:
        l_gain = vol * min(1.0, 1.0 - bal)
        r_gain = vol * min(1.0, 1.0 + bal)
        gains = np.ones((1, frames.shape[1]), dtype=np.float32) * vol
        gains[0, 0] = l_gain
        gains[0, 1] = r_gain
        out = frames * gains
    else:
        out = frames * vol

    if vol > 1.0:
        # Soft saturation above 0.9 to prevent harsh digital clipping
        out = np.tanh(out).astype(np.float32, copy=False)
    else:
        np.clip(out, -1.0, 1.0, out=out)
    return out


class CalibrationGenerator:
    """Generates periodic 1000 Hz windowed sync pulses for ear-based delay calibration."""

    def __init__(self, sample_rate: int = 48000, channels: int = 2, interval_ms: int = 800) -> None:
        self.sample_rate = sample_rate
        self.channels = channels
        self.period_frames = max(int(sample_rate * interval_ms / 1000), 1024)
        self.pulse_frames = max(int(sample_rate * 0.03), 128)  # 30ms click
        t = np.arange(self.pulse_frames, dtype=np.float32) / float(sample_rate)
        env = np.hanning(self.pulse_frames).astype(np.float32)
        # Dual-harmonic ping (880Hz + 1760Hz) makes phase/echo offsets super easy to hear
        wave = 0.35 * env * (0.75 * np.sin(2.0 * np.pi * 880.0 * t) + 0.25 * np.sin(2.0 * np.pi * 1760.0 * t))
        self._pulse = np.repeat(wave[:, None], channels, axis=1)
        self._cursor = 0

    def next_block(self, num_frames: int) -> np.ndarray:
        out = np.zeros((num_frames, self.channels), dtype=np.float32)
        for i in range(num_frames):
            pos = (self._cursor + i) % self.period_frames
            if pos < self.pulse_frames:
                out[i] = self._pulse[pos]
        self._cursor = (self._cursor + num_frames) % self.period_frames
        return out


def compute_spectrum_bars(frames: np.ndarray, num_bars: int = 24) -> Tuple[float, List[float]]:
    """Compute peak level (0..1) and smoothed log-spaced spectrum bars (0..1) for UI meters."""
    if frames.size == 0:
        return 0.0, [0.0] * num_bars

    mono = np.mean(frames, axis=1) if frames.ndim == 2 else frames
    peak = float(np.max(np.abs(mono)))
    peak = min(1.0, peak)
    if peak < 1e-5:
        return 0.0, [0.0] * num_bars

    n = min(len(mono), 2048)
    if len(mono) > n:
        # Take window ending at or including the strongest frame so short transients register in FFT
        peak_idx = int(np.argmax(np.abs(mono)))
        start = max(0, min(len(mono) - n, peak_idx - n // 2))
        segment = mono[start : start + n]
    else:
        segment = mono
    windowed = segment * np.hanning(n).astype(np.float32)
    spec = np.abs(np.fft.rfft(windowed))
    if spec.size <= 2:
        return peak, [peak] * num_bars

    # Map bins across speech/music frequencies (skip DC bin 0)
    bins = np.geomspace(1, spec.size - 1, num_bars + 1).astype(int)
    bars: List[float] = []
    for b0, b1 in zip(bins[:-1], bins[1:]):
        hi = max(b1, b0 + 1)
        mag = float(np.mean(spec[b0:hi]))
        # Log scaling normalized for typical WASAPI levels
        val = np.log1p(mag * 1.4) / 3.8
        bars.append(float(max(0.0, min(1.0, val))))
    return peak, bars
