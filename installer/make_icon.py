"""Generate multi-resolution Windows .ico asset from the MultiSync Sage icon."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PIL import Image
from PySide6.QtWidgets import QApplication

from multisync.ui.widgets import render_app_icon


def generate_ico(out_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sizes = [16, 24, 32, 48, 64, 128, 256]
    images = []
    icon = render_app_icon(256)
    for s in sizes:
        pm = icon.pixmap(s, s)
        tmp_png = out_path.parent / f"_tmp_{s}.png"
        pm.save(str(tmp_png), "PNG")
        images.append(Image.open(tmp_png).convert("RGBA"))
        tmp_png.unlink(missing_ok=True)
    images[-1].save(str(out_path), format="ICO", sizes=[(s, s) for s in sizes])


if __name__ == "__main__":
    generate_ico(Path(__file__).resolve().parent.parent / "assets" / "multisync.ico")
