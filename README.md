# MultiSync Audio

Multi-device Bluetooth audio sharing desktop application for Windows 10/11, built with native Windows CoreAudio / WASAPI loopback capture and independent per-device output streams.

## Launch & Install

- **Run Application**: Double-click `MultiSync Audio.exe` in this folder (or open **MultiSync Audio** from the Windows Start Menu / Desktop).
- **Standalone Build**: `dist\MultiSyncAudio\MultiSyncAudio.exe`
- **Reinstall / Update Windows Shortcuts**:
  ```powershell
  powershell -NoProfile -ExecutionPolicy Bypass -File .\installer\install_multisync.ps1
  ```

## Features

- **Simultaneous Multi-Device Streaming**: Stream Windows system audio to 2, 3, or more connected Bluetooth headphones, earbuds, or speakers simultaneously.
- **Unity-Gain Virtual Hub & Direct Mirror Modes**:
  - **Virtual Hub Mode** keeps the internal virtual loopback bus at 100% (preventing double volume attenuation) and gives every output device independent Volume (`0–150%`), Mute, L/R Balance, and Sync Delay (`0–500 ms`).
  - **Direct Mirror Mode** mirrors WASAPI loopback from the primary output to secondary devices while excluding the primary source to prevent feedback loops.
- **Native Windows & Bluetooth Integration**: Reads live Bluetooth battery levels via Windows `CfgMgr32` PnP, distinguishes Stereo A2DP from Mono Hands-Free (`HFP`), restores the previous Windows default playback device on exit, and supports system tray minimize.

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v tests/
```
