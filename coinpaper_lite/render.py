"""Render one static Coinpaper frame with the vendored Qt Quick core."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent
CORE = ROOT / "core"
QML = ROOT / "wallpaper.qml"

_app = None


class RenderError(RuntimeError):
    pass


def _application():
    global _app
    if _app is None:
        gui = sys.modules.get("PySide6.QtGui")
        app_class = getattr(gui, "QGuiApplication", None)
        existing = app_class.instance() if app_class is not None else None
        if existing is None:
            # A static offscreen render must not depend on a running compositor
            # or on the caller's display scaling. Set this only when creating
            # the Qt application so the settings window keeps the desktop platform.
            os.environ["QT_QPA_PLATFORM"] = "offscreen"
            os.environ["QT_SCALE_FACTOR"] = "1"
            os.environ.setdefault("QT_QUICK_BACKEND", "rhi")
            os.environ.setdefault("QSG_RHI_BACKEND", "opengl")
            os.environ.setdefault("QSG_RENDER_LOOP", "basic")
            from PySide6.QtGui import QGuiApplication
            existing = QGuiApplication([])
        _app = existing
    return _app


def render_snapshot(output, *, snapshot, city, scene="Aurora", symbol="BTC",
                    period="24H", width=1920, height=1080,
                    stale_text="STALE DATA", now_ms=None, settle_ms=550):
    """Render a validated quote snapshot to a PNG and return render metrics."""
    output = Path(output)
    output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if now_ms is None:
        now_ms = int(time.time() * 1000)
    _application()
    from PySide6.QtCore import QUrl
    from PySide6.QtQuick import QQuickView
    from PySide6.QtTest import QSignalSpy, QTest

    started = time.monotonic()
    view = QQuickView()
    view.setResizeMode(QQuickView.SizeRootObjectToView)
    view.resize(width, height)
    view.setSource(QUrl.fromLocalFile(str(QML)))
    stage = view.rootObject()
    if stage is None:
        errors = "; ".join(str(error.toString()) for error in view.errors())
        view.deleteLater()
        raise RenderError("cannot load QML: " + (errors or "unknown error"))
    assets = (CORE / "assets.json").read_text()
    rows = json.dumps(snapshot, separators=(",", ":"), allow_nan=False)
    properties = {
        "motion": False,
        "suspended": False,
        "mode": scene,
        "symbol": symbol,
        "period": period,
        "now": int(now_ms),
        "staleText": stale_text,
        "city": city,
        "inputAssets": assets,
        "inputRows": rows,
    }
    for name, value in properties.items():
        if not stage.setProperty(name, value):
            view.deleteLater()
            raise RenderError("cannot set QML property " + name)
    if not stage.property("valid"):
        view.deleteLater()
        raise RenderError("quote snapshot is not valid for the selected pair")
    if stage.property("displayed") != scene or stage.property("displayedSymbol") != symbol:
        view.deleteLater()
        raise RenderError("core did not activate the requested scene")
    view.show()
    QTest.qWait(settle_ms)
    # Offscreen GLX can expose only a 100x100 framebuffer even when the
    # window reports the requested size. Render the scene to its own target.
    capture = stage.grabToImage()
    if not capture or (capture.image().isNull() and not QSignalSpy(capture.ready).wait(5000)):
        view.close()
        view.deleteLater()
        raise RenderError("cannot capture the wallpaper scene")
    image = capture.image()
    if image.isNull() or (image.width(), image.height()) != (width, height):
        size = (image.width(), image.height())
        view.close()
        view.deleteLater()
        raise RenderError(f"unexpected rendered frame size {size}, expected {(width, height)}")
    stale = bool(stage.property("stale"))
    displayed = stage.property("displayed")
    view.close()
    view.deleteLater()
    QTest.qWait(0)
    fd, temporary = tempfile.mkstemp(dir=output.parent, prefix=".frame.", suffix=".png")
    os.close(fd)
    try:
        if not image.save(temporary, "PNG"):
            raise RenderError("cannot save rendered PNG")
        os.chmod(temporary, 0o644)
        os.replace(temporary, output)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    data = output.read_bytes()
    return {
        "path": str(output),
        "width": width,
        "height": height,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "render_ms": round((time.monotonic() - started) * 1000, 1),
        "stale": stale,
        "displayed": displayed,
        "now_ms": int(now_ms),
    }
