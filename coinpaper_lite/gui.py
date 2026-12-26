"""Qt settings window for Coinpaper Lite (manual changes, no autorotation)."""
import os
import sys

from . import settings as settings_core
from .config import (ASSETS, ConfigError, DESKTOPS, LANGUAGES, PERIODS, Paths,
                     SCENES, language, load)
from .service import CLOCK_SKEW_HINTS

TEXTS = {
    "en": {
        "title": "Coinpaper Lite Settings",
        "scene": "Scene:",
        "symbol": "Asset:",
        "period": "Period:",
        "city": "City:",
        "width": "Width:",
        "height": "Height:",
        "interval": "Update interval:",
        "desktop": "Desktop:",
        "language": "Language:",
        "language_auto": "System (auto)",
        "language_ru": "Русский",
        "language_en": "English",
        "desktop_auto": "Auto-detect",
        "px": " px",
        "min": " min",
        "save": "Save and apply",
        "close": "Close",
        "ready": "Changes are applied manually; there is no automatic scene rotation.",
        "saving": "Saving settings and rendering the wallpaper…",
        "applied": "Applied: {scene} {symbol}/{period}, {width}×{height}, render {render_ms} ms.",
        "applied_no_apply": "Settings saved.",
        "apply_failed": "Settings saved, but applying the wallpaper failed: {error}",
        "apply_failed_generic": "Settings saved, but applying the wallpaper failed.",
        "apply_skipped": "Settings saved. Wallpaper refresh was skipped because another cycle is running; it will use the new settings on the next run.",
        "clock_skew": CLOCK_SKEW_HINTS["en"],
        "systemd_warning": "Timer update warning: {error}",
        "save_error_title": "Coinpaper Lite",
        "save_error": "Cannot save settings: {error}",
        "city_not_found": "City not found in the offline index: {city}",
        "config_error_title": "Coinpaper Lite",
        "config_error": "Cannot open settings: {error}\nRun coinpaper-lite init or ./install.sh first.",
    },
    "ru": {
        "title": "Настройки Coinpaper Lite",
        "scene": "Сцена:",
        "symbol": "Актив:",
        "period": "Диапазон:",
        "city": "Город:",
        "width": "Ширина:",
        "height": "Высота:",
        "interval": "Интервал обновления:",
        "desktop": "Рабочий стол:",
        "language": "Язык:",
        "language_auto": "Системный (авто)",
        "language_ru": "Русский",
        "language_en": "English",
        "desktop_auto": "Определить автоматически",
        "px": " px",
        "min": " мин",
        "save": "Сохранить и применить",
        "close": "Закрыть",
        "ready": "Изменения применяются вручную; авторотации сцен нет.",
        "saving": "Сохраняю настройки и обновляю обои…",
        "applied": "Применено: {scene} {symbol}/{period}, {width}×{height}, рендер {render_ms} мс.",
        "applied_no_apply": "Настройки сохранены.",
        "apply_failed": "Настройки сохранены, но применить обои не удалось: {error}",
        "apply_failed_generic": "Настройки сохранены, но применить обои не удалось.",
        "apply_skipped": "Настройки сохранены. Обновление обоев пропущено: уже идёт другой цикл; новые настройки применятся при следующем запуске таймера.",
        "clock_skew": CLOCK_SKEW_HINTS["ru"],
        "systemd_warning": "Предупреждение обновления таймера: {error}",
        "save_error_title": "Coinpaper Lite",
        "save_error": "Не удалось сохранить настройки: {error}",
        "city_not_found": "Город не найден в локальном справочнике: {city}",
        "config_error_title": "Coinpaper Lite",
        "config_error": "Не удалось открыть настройки: {error}\nСначала выполните coinpaper-lite init или ./install.sh.",
    },
}

DESKTOP_NAMES = {
    "gnome": "GNOME",
    "cinnamon": "Cinnamon",
    "mate": "MATE",
    "xfce": "XFCE",
    "lxqt": "LXQt",
}

_WORKER_CLASS = None


def _worker_class():
    global _WORKER_CLASS
    if _WORKER_CLASS is None:
        from PySide6.QtCore import QThread, Signal

        class SaveWorker(QThread):
            succeeded = Signal(object)
            failed = Signal(object)

            def __init__(self, save_fn, env, data, parent=None):
                super().__init__(parent)
                self.save_fn = save_fn
                self.env = env
                self.data = data

            def run(self):
                try:
                    result = self.save_fn(self.env, self.data)
                except Exception as error:
                    self.failed.emit(error)
                else:
                    self.succeeded.emit(result)

        _WORKER_CLASS = SaveWorker
    return _WORKER_CLASS


class SettingsWindow:
    """Build and drive the settings window using PySide6 QtWidgets."""

    def __init__(self, paths, env, config, *, save_fn=None):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import (QComboBox, QFormLayout, QHBoxLayout,
                                       QLabel, QLineEdit, QPushButton,
                                       QSpinBox, QVBoxLayout, QWidget)

        self.paths = paths
        self.env = env
        self.config = config
        self.save_fn = save_fn or settings_core.save_settings
        self._busy = False
        self._worker = None
        self._status_parts = [("ready", {})]

        owner = self

        class SettingsWidget(QWidget):
            def closeEvent(self, event):
                if owner._busy:
                    event.ignore()
                else:
                    super().closeEvent(event)

        self.widget = SettingsWidget()
        self.widget.setWindowTitle(TEXTS[language(config, env)]["title"])
        self.widget.setMinimumWidth(460)
        root = QVBoxLayout(self.widget)
        form = QFormLayout()
        root.addLayout(form)

        self.scene = QComboBox()
        self.scene.addItems(list(SCENES))
        self.scene.setCurrentText(config["scene"])
        self.symbol = QComboBox()
        self.symbol.addItems(list(ASSETS))
        self.symbol.setCurrentText(config["symbol"])
        self.period = QComboBox()
        self.period.addItems(list(PERIODS))
        self.period.setCurrentText(config["period"])
        self.city = QLineEdit(config["city"])
        self.width = QSpinBox()
        self.width.setRange(320, 7680)
        self.width.setValue(config["width"])
        self.height = QSpinBox()
        self.height.setRange(320, 7680)
        self.height.setValue(config["height"])
        self.interval = QSpinBox()
        self.interval.setRange(1, 1440)
        self.interval.setValue(config["interval_minutes"])
        self.desktop = QComboBox()
        self.desktop.addItem("", "auto")
        for name in DESKTOPS[1:]:
            self.desktop.addItem(DESKTOP_NAMES[name], name)
        self.desktop.setCurrentIndex(max(0, self.desktop.findData(config["desktop"])))
        self.language = QComboBox()
        for value in LANGUAGES:
            self.language.addItem(value, value)
        self.language.setCurrentIndex(max(0, self.language.findData(config["language"])))

        self._fields = {
            "scene": self.scene, "symbol": self.symbol, "period": self.period,
            "city": self.city, "width": self.width, "height": self.height,
            "interval": self.interval, "desktop": self.desktop,
            "language": self.language,
        }
        self._labels = {}
        for key, widget in self._fields.items():
            label = QLabel()
            self._labels[key] = label
            form.addRow(label, widget)

        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        root.addWidget(self.status)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.save_button = QPushButton()
        self.close_button = QPushButton()
        buttons.addWidget(self.save_button)
        buttons.addWidget(self.close_button)
        root.addLayout(buttons)

        self.save_button.clicked.connect(self.save)
        self.close_button.clicked.connect(self.widget.close)
        self.language.currentIndexChanged.connect(self.retranslate)
        self.scene.currentTextChanged.connect(self._update_city_enabled)
        self._update_city_enabled()
        self.retranslate()

    @property
    def ui_language(self):
        config = dict(self.config, language=self.language.currentData())
        return language(config, self.env)

    def tr(self, key, **values):
        text = TEXTS[self.ui_language][key]
        return text.format(**values) if values else text

    def _error_text(self, text):
        text = str(text)
        if text.startswith("ServiceError: "):
            text = text[len("ServiceError: "):]
        prefix = "city not found in offline index: "
        if text.startswith(prefix):
            return self.tr("city_not_found", city=text[len(prefix):])
        if text in CLOCK_SKEW_HINTS.values():
            return self.tr("clock_skew")
        return text

    def _set_status(self, *parts):
        self._status_parts = list(parts)
        self._render_status()

    def _render_status(self):
        lines = []
        for key, values in self._status_parts:
            rendered = dict(values)
            if "error" in rendered:
                rendered["error"] = self._error_text(rendered["error"])
            lines.append(self.tr(key, **rendered))
        self.status.setText("\n".join(lines))

    def retranslate(self):
        texts = TEXTS[self.ui_language]
        self.widget.setWindowTitle(texts["title"])
        for key, label in self._labels.items():
            label.setText(texts[key])
        self.language.setItemText(self.language.findData("auto"), texts["language_auto"])
        self.language.setItemText(self.language.findData("ru"), texts["language_ru"])
        self.language.setItemText(self.language.findData("en"), texts["language_en"])
        self.desktop.setItemText(self.desktop.findData("auto"), texts["desktop_auto"])
        self.width.setSuffix(texts["px"])
        self.height.setSuffix(texts["px"])
        self.interval.setSuffix(texts["min"])
        self.save_button.setText(texts["save"])
        self.close_button.setText(texts["close"])
        self._render_status()

    def collect(self):
        scene = self.scene.currentText()
        return {
            "scene": scene,
            "symbol": self.symbol.currentText(),
            "period": self.period.currentText(),
            "city": self.city.text() if scene == "Landscape" else self.config["city"],
            "width": self.width.value(),
            "height": self.height.value(),
            "interval_minutes": self.interval.value(),
            "desktop": self.desktop.currentData(),
            "language": self.language.currentData(),
        }

    def _load_fields(self, config):
        self.scene.setCurrentText(config["scene"])
        self.symbol.setCurrentText(config["symbol"])
        self.period.setCurrentText(config["period"])
        self.city.setText(config["city"])
        self.width.setValue(config["width"])
        self.height.setValue(config["height"])
        self.interval.setValue(config["interval_minutes"])
        self.desktop.setCurrentIndex(max(0, self.desktop.findData(config["desktop"])))
        self.language.blockSignals(True)
        self.language.setCurrentIndex(max(0, self.language.findData(config["language"])))
        self.language.blockSignals(False)
        self._update_city_enabled()

    def _update_city_enabled(self, *_):
        enabled = not self._busy and self.scene.currentText() == "Landscape"
        self.city.setEnabled(enabled)
        self._labels["city"].setEnabled(enabled)

    def _set_fields_enabled(self, enabled):
        for widget in self._fields.values():
            widget.setEnabled(enabled)
        self.save_button.setEnabled(enabled)
        self.close_button.setEnabled(enabled)
        self._update_city_enabled()

    def _finish_busy(self):
        from PySide6.QtWidgets import QApplication
        if self._busy:
            QApplication.restoreOverrideCursor()
        self._busy = False
        self._set_fields_enabled(True)

    def save(self):
        if self._busy:
            return
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication

        data = self.collect()
        self._busy = True
        self._set_fields_enabled(False)
        self._set_status(("saving", {}))
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QApplication.processEvents()
        worker = _worker_class()(self.save_fn, self.env, data, self.widget)
        self._worker = worker
        worker.succeeded.connect(self._on_saved)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(self._on_worker_finished)
        worker.start()

    def _on_saved(self, result):
        self._finish_busy()
        self.config = result["config"]
        self._load_fields(self.config)
        self._show_result(result)

    def _on_failed(self, error):
        from PySide6.QtWidgets import QMessageBox
        self._finish_busy()
        self._set_status(("save_error", {"error": str(error)}))
        QMessageBox.warning(self.widget, self.tr("save_error_title"), self.status.text())

    def _on_worker_finished(self):
        worker = self._worker
        self._worker = None
        if worker is not None:
            worker.deleteLater()

    def _show_result(self, result):
        parts = []
        record = result.get("apply")
        if record is None:
            parts.append(("applied_no_apply", {}))
        elif record.get("status") == "ok":
            parts.append(("applied", {
                "scene": record.get("scene", self.config["scene"]),
                "symbol": record.get("symbol", self.config["symbol"]),
                "period": record.get("period", self.config["period"]),
                "width": self.config["width"],
                "height": self.config["height"],
                "render_ms": record.get("render_ms", "?"),
            }))
        elif record.get("status") == "skipped":
            parts.append(("apply_skipped", {}))
        else:
            error = record.get("error") or record.get("reason")
            if error:
                parts.append(("apply_failed", {"error": error}))
            else:
                parts.append(("apply_failed_generic", {}))
        if result.get("systemd", {}).get("error"):
            parts.append(("systemd_warning", {"error": result["systemd"]["error"]}))
        self._set_status(*parts)


def run_settings(env=None):
    env = os.environ if env is None else env
    from PySide6.QtWidgets import QApplication, QMessageBox

    paths = Paths.from_env(env)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("Coinpaper Lite")
    try:
        config = load(paths)
    except (ConfigError, OSError) as error:
        lang = language({"language": "auto"}, env)
        QMessageBox.critical(None, TEXTS[lang]["config_error_title"],
                             TEXTS[lang]["config_error"].format(error=error))
        return 1
    window = SettingsWindow(paths, env, config)
    window.widget.show()
    return app.exec()
