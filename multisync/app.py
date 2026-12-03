"""Application entry point for MultiSync Audio."""

from __future__ import annotations

import atexit
import sys

from PySide6.QtWidgets import QApplication

from multisync import __app_name__, __version__
from multisync.audio_engine import AudioSharingEngine
from multisync.models import AppSettings
from multisync.ui.main_window import MultiSyncMainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)

    settings = AppSettings.load()
    engine = AudioSharingEngine(settings)
    atexit.register(engine.shutdown)

    window = MultiSyncMainWindow(settings=settings, engine=engine)
    window.show()

    try:
        return app.exec()
    finally:
        engine.shutdown()
        settings.save()


if __name__ == "__main__":
    raise SystemExit(main())
