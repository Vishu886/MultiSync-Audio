<p align="center">
  <img src="docs/images/logo.png" width="110" alt="MultiSync Audio Logo" />
</p>

<h1 align="center">MultiSync Audio</h1>

<p align="center">
  <strong>Multi-device Bluetooth audio sharing for Windows 10/11</strong><br />
  Stream system audio simultaneously to multiple Bluetooth headphones, earbuds, or speakers with independent volume, balance, and millisecond sync delay controls.
</p>

<p align="center">
  <a href="https://github.com/Vishu886/MultiSync-Audio/releases/latest"><strong>Download Latest Release (.exe / .zip)</strong></a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="#how-to-use">How to Use</a> ·
  <a href="#building-from-source--running-tests">Build from Source</a>
</p>

Built with native Windows CoreAudio / WASAPI loopback capture (`PyAudioWPatch` + `pycaw`) and a responsive PySide6 interface featuring both **Sage Ivory (Light)** and **Sage Obsidian (Dark)** themes.

---

## Screenshots

### Dashboard (Sage Ivory Light & Sage Obsidian Dark)

![MultiSync Audio Dashboard - Light Theme](docs/images/dashboard-light.png)

![MultiSync Audio Dashboard - Dark Theme](docs/images/dashboard-dark.png)

---

## Download & Installation

### Option 1: Download Pre-Built Release (Recommended for Users)

Download the latest Windows release from the **[Releases page](https://github.com/Vishu886/MultiSync-Audio/releases/latest)**:

- **`MultiSync-Audio-v1.0.0-win64.exe`** — Single-file standalone Windows executable. Just download and double-click to run (no Python or installation required).
- **`MultiSync-Audio-v1.0.0-win64-portable.zip`** — Portable folder build (launches faster with no single-file extraction). Extract anywhere and run `MultiSync Audio.exe` (or run `installer\install_multisync.ps1` to install to `%LOCALAPPDATA%\Programs\MultiSyncAudio` with Start Menu & Desktop shortcuts).

> **Note:** On first launch, Windows SmartScreen may show a warning because the executable is unsigned. Click **More info → Run anyway** if prompted.

### Option 2: Run from Source (Developers)

Requirements: **Windows 10/11** and **Python 3.12+**

```powershell
git clone https://github.com/Vishu886/MultiSync-Audio.git
cd MultiSync-Audio

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m multisync.app
```

---

## How to Use

### 1. Pair & Connect Your Bluetooth Devices
1. Pair and connect two or more Bluetooth headphones, earbuds, or speakers in Windows (**Settings → Bluetooth & devices**, or click **`+ Pair Device`** inside MultiSync Audio).
2. Click **Refresh** if a newly connected device does not appear immediately.

### 2. Select Devices & Start Sharing (Dashboard)
1. On the **Dashboard**, toggle the switch (or checkbox) next to every device you want to stream audio to.
2. Click **Start Sharing** (or flip the **Audio Sharing** switch in the top-right header).
3. Play music, YouTube, movies, or games as usual—Windows audio will stream to all enabled devices at the same time.
4. Use each device card's quick controls to adjust **Volume (`0–150%`)** or **Mute**, and use **Master Audio** to control overall Windows system volume.

> **Auto-Select Shortcut:** If you click **Start Sharing** before enabling any devices, MultiSync Audio automatically enables your connected Stereo Bluetooth (`A2DP`) devices for effortless 1-click startup.

### 3. Align Bluetooth Sync Delay & Stereo Balance (Audio Controls)

Different Bluetooth headphones and codecs (SBC, AAC, aptX, LDAC) introduce slightly different hardware latencies, which can cause an echo when two people listen in the same room.

![Audio Controls & Sync Calibration](docs/images/audio-controls.png)

1. Open **Audio Controls** in the left sidebar (or click **Audio Controls** on any device card).
2. Click **Start Calibration Ping** to play rhythmic sync pings across all active devices.
3. Adjust the **Sync Delay (`0–500 ms`)** slider—or use the fine-tune **`-10` / `-1` / `+1` / `+10`** ms buttons—until the beats align cleanly by ear.
4. Adjust **Volume (`0–150%`)**, **Mute**, and **L / R Balance** per device, and monitor live **Stream Latency**, **Buffer Fill**, and **Underruns** telemetry.

### 4. Inspect Profiles & Battery Levels (Devices)

![Devices Inspector](docs/images/devices.png)

- View every active Windows playback endpoint, transport type (**Bluetooth A2DP**, **Bluetooth Hands-Free**, **Virtual Audio**, **Wired / HDMI**), sample rate, channel count, Bluetooth MAC address, and live **Bluetooth battery percentage** (read via Windows `CfgMgr32` PnP).
- Filter out **Wired / HDMI** or **Hands-Free (HFP)** endpoints using the top checkboxes.
- **Tip:** Always prefer **Stereo Bluetooth A2DP** (`Headphones`) over `Hands-Free (HFP)` for music and video playback.

### 5. Configure Engine, Theme & Tray Behavior (Settings)

![Settings Page](docs/images/settings.png)

- **Routing / Capture Mode:** Choose between `Auto`, `Virtual Hub`, `Direct Mirror`, or `Specific Capture Endpoint`.
- **Audio Buffer Size:** Pick `10 ms` (Ultra Low Latency), `20 ms` (Balanced, Recommended), `40 ms` (High Stability), or `60 ms` (Maximum Stability).
- **Color Theme:** Switch live between **Sage Ivory (Light)** and **Sage Obsidian (Dark)**.
- **Behavior:** Configure minimize-to-system-tray, automatic Bluetooth reconnection when a device comes back online, remembering per-device settings, and auto-start sharing on launch.

---

## How Routing Works (Virtual Hub vs. Direct Mirror)

MultiSync Audio supports two feedback-safe routing architectures:

| Mode | How It Works | Best For |
| :--- | :--- | :--- |
| **Virtual Hub Mode** | Routes Windows default playback to an available virtual audio endpoint (such as VB-Audio Virtual Cable or Steam Streaming Speakers) at **100% unity gain** (preventing double volume attenuation), captures via WASAPI loopback, and streams independently to every selected device. | Full independent Volume, Mute, Balance, and Sync Delay on **all** output devices. |
| **Direct Mirror Mode** | Captures WASAPI loopback directly from your current Windows default playback device and streams it to all other selected devices—automatically excluding the capture source from software playback to prevent feedback loops. | Zero extra drivers required; works out of the box on any Windows 10/11 PC. |

When MultiSync Audio stops sharing or exits, it automatically **restores your previous Windows default playback device**.

---

## Key Features

- **Simultaneous Multi-Device Streaming:** Share system audio to 2, 3, or more Bluetooth/wired devices concurrently with per-stream WASAPI output workers, ring buffers, and cubic phase-continuous resampling.
- **Per-Device DSP Controls:** Independent **Volume (`0–150%`)**, **Mute**, **L/R Stereo Balance**, and **Sync Delay (`0–500 ms`)** per endpoint.
- **Built-in Calibration Ping:** Generate rhythmic alignment pings to synchronize multiple Bluetooth codecs by ear.
- **Live Spectrum & Telemetry:** Real-time 24-band audio spectrum visualizer, per-device peak meters, stream latency, buffer fill, and underrun counters.
- **Native Windows Integration:** Live Bluetooth battery detection via `CfgMgr32`, automatic A2DP vs. HFP classification, auto-reconnect on device return, system tray controls, and persistent JSON settings (`%APPDATA%\MultiSyncAudio\settings.json`).

---

## Building from Source & Running Tests

### Run Automated Tests
```powershell
.\.venv\Scripts\python.exe -m pytest -v tests/
```

### Build the Standalone App & Windows Shortcuts
```powershell
# Build PyInstaller bundle (dist\MultiSyncAudio\MultiSyncAudio.exe)
powershell -NoProfile -ExecutionPolicy Bypass -File .\installer\build_exe.ps1

# Optional: Install to %LOCALAPPDATA%\Programs\MultiSyncAudio with Desktop & Start Menu shortcuts
powershell -NoProfile -ExecutionPolicy Bypass -File .\installer\install_multisync.ps1
```

---

## Project Structure

```text
MultiSync-Audio/
├── assets/
│   └── multisync.ico          # Application icon
├── docs/
│   └── images/                # UI screenshots for documentation
├── installer/
│   ├── build_exe.ps1          # PyInstaller build script
│   ├── install_multisync.ps1  # Windows local installer & uninstaller
│   ├── Launcher.cs            # Lightweight C# launcher wrapper
│   ├── MultiSyncAudio.iss     # Inno Setup installer script
│   └── make_icon.py           # Programmatic icon generator
├── multisync/
│   ├── app.py                 # Application entry point
│   ├── audio_engine.py        # WASAPI loopback capture & multi-stream engine
│   ├── dsp.py                 # Ring buffer, delay line, resampler, DSP & spectrum
│   ├── models.py              # Device models & JSON settings persistence
│   ├── windows_audio.py       # CoreAudio / CfgMgr32 battery & endpoint helpers
│   └── ui/
│       ├── main_window.py     # 4-page dashboard & system tray UI
│       ├── theme.py           # Sage Ivory & Sage Obsidian palettes/stylesheets
│       └── widgets.py         # Custom vector icons, switches, meters & visualizer
├── tests/
│   ├── test_core.py           # DSP, routing & settings unit tests
│   └── test_ui_integration.py # MainWindow & Windows audio engine integration test
└── requirements.txt
```
