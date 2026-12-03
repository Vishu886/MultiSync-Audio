"""Integration tests for MultiSync Audio UI and real Windows audio engine."""

from __future__ import annotations

import os
import time

from PySide6.QtWidgets import QApplication

from multisync.audio_engine import AudioSharingEngine
from multisync.models import AppSettings
from multisync.ui.main_window import MultiSyncMainWindow
from multisync.windows_audio import get_default_output_endpoint_id


def test_mainwindow_and_engine_lifecycle(tmp_path):
    app = QApplication.instance() or QApplication([])
    before_default = get_default_output_endpoint_id()

    settings = AppSettings(minimize_to_tray=False)
    engine = AudioSharingEngine(settings)
    win = MultiSyncMainWindow(settings=settings, engine=engine)
    win.show()

    # Switch through all 4 pages cleanly and render paintEvents
    for idx in range(4):
        win._switch_page(idx)
        app.processEvents()
        assert win.grab().width() > 0

    # Toggle themes cleanly
    win._apply_theme("sage_dark")
    app.processEvents()
    win._apply_theme("sage_ivory")
    app.processEvents()

    # Verify real Windows devices are loaded and muted smoke start/stop works
    devs = engine.get_devices()
    assert len(devs) >= 1
    non_virtual = [d for d in devs if not d.is_virtual]
    if non_virtual:
        for d in non_virtual:
            engine.set_device_enabled(d.endpoint_id, True)
            engine.set_device_muted(d.endpoint_id, True)
        ok, msg = engine.start()
        assert ok, msg
        time.sleep(0.3)
        win._update_dynamic_ui()
        app.processEvents()
        snap = engine.get_snapshot()
        assert snap.running is True
        assert snap.active_count >= 1
        win._stop_sharing()
        app.processEvents()
        assert engine.get_snapshot().running is False

    win._quit_app()
    app.processEvents()
    assert get_default_output_endpoint_id() == before_default
