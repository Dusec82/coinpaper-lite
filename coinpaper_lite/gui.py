"""Qt settings window for Coinpaper Lite (manual changes, no autorotation)."""
import os
import sys

from . import settings as settings_core
from .config import (ASSETS, ConfigError, DESKTOPS, LANGUAGES, PERIODS, Paths,
                     SCENES, language, load)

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
        "systemd_warning": "Timer update warning: {error}",
        "save_error_title": "Coinpaper Lite",
        "save_error": "Cannot save settings: {error}",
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
        "systemd_warning": "Предупреждение обновления таймера: {error}",
        "save_error_title": "Coinpaper Lite",
        "save_error": "Не удалось сохранить настройки: {error}",
    },
}

DESKTOP_NAMES = {
    "gnome": "GNOME",
    "cinnamon": "Cinnamon",
    "mate": "MATE",
    "xfce": "XFCE",
    "lxqt": "LXQt",
}


class SettingsWindow:
    """Build and drive the settings window using PySide6 QtWidgets."""

    def __init__(self, paths, env, config, *, save_fn=None):
        from PySide6.QtWidgets import (QComboBox, QFormLayout, QHBoxLayout,
                                       QLabel, QLineEdit, QPushButton,
                                       QSpinBox, QVBoxLayout, QWidget)

        self.paths = paths
        self.env = env
        self.config = config
        self.save_fn = save_fn or settings_core.save_settings
        self._texts = TEXTS[language(config, env)]

        self.widget = QWidget()
        self.widget.setWindowTitle(self._texts["title"])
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
        from PySide6.QtCore import Qt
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
        self.retranslate()

    @property
    def ui_language(self):
        config = dict(self.config, language=self.language.currentData())
        return language(config, self.env)

    def tr(self, key, **values):
        text = TEXTS[self.ui_language][key]
        return text.format(**values) if values else text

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
        self.status.setText(texts["ready"])

    def collect(self):
        return {
            "scene": self.scene.currentText(),
            "symbol": self.symbol.currentText(),
            "period": self.period.currentText(),
            "city": self.city.text(),
            "width": self.width.value(),
            "height": self.height.value(),
            "interval_minutes": self.interval.value(),
            "desktop": self.desktop.currentData(),
            "language": self.language.currentData(),
        }

    def save(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication, QMessageBox

        data = self.collect()
        self.save_button.setEnabled(False)
        self.status.setText(self.tr("saving"))
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QApplication.processEvents()
        try:
            result = self.save_fn(self.env, data)
        except (ConfigError, settings_core.SettingsError, OSError) as error:
            message = self.tr("save_error", error=error)
            self.status.setText(message)
            QMessageBox.warning(self.widget, self.tr("save_error_title"), message)
            return
        finally:
            QApplication.restoreOverrideCursor()
            self.save_button.setEnabled(True)
        self.config = result["config"]
        self.retranslate_after_save(result)

    def retranslate_after_save(self, result):
        record = result.get("apply")
        warnings = []
        if result.get("systemd", {}).get("error"):
            warnings.append(self.tr("systemd_warning", error=result["systemd"]["error"]))
        if record is None:
            message = self.tr("applied_no_apply")
        elif record.get("status") == "ok":
            message = self.tr(
                "applied", scene=record.get("scene", self.config["scene"]),
                symbol=record.get("symbol", self.config["symbol"]),
                period=record.get("period", self.config["period"]),
                width=self.config["width"], height=self.config["height"],
                render_ms=record.get("render_ms", "?"))
        else:
            message = self.tr("apply_failed",
                              error=record.get("error") or record.get("reason") or "apply failed")
        if warnings:
            message = message + "\n" + "\n".join(warnings)
        self.status.setText(message)


def run_settings(env=None):
    env = os.environ if env is None else env
    from PySide6.QtWidgets import QApplication

    paths = Paths.from_env(env)
    config = load(paths)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("Coinpaper Lite")
    window = SettingsWindow(paths, env, config)
    window.widget.show()
    return app.exec()
