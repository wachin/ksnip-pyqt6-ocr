"""Entry point exposed to ksnip-pyqt6 through ``ksnip_py.ocr``.

Two optional engines share the plugin:

* **RapidOCR** is installed with ``pip install --target`` into a user folder
  (no virtual environment, the Debian system Python is not modified).
* **PaddleOCR** runs inside a private virtual environment under the user's
  data directory.

Both are exposed to the core through its generic **Script** backend, so the
core package never imports them and never runs pip itself.

The module deliberately keeps the discovery path lightweight: it does not
import PyQt6, PaddlePaddle, PaddleOCR, or PaddleX until the user opens the Model
Manager or starts an OCR operation.
"""

from __future__ import annotations

from pathlib import Path

from .rapidocr_manager import RapidOcrManager
from .venv_manager import VenvManager


class OcrPlugin:
    """Optional OCR engines and their managed-environment manager."""

    api_version = 1
    plugin_id = "ocr"
    plugin_name = "OCR"

    def __init__(
        self,
        venv_dir: str | Path | None = None,
        rapidocr_base_dir: str | Path | None = None,
    ) -> None:
        self.venv_manager = VenvManager(venv_dir)
        self.rapidocr_manager = RapidOcrManager(rapidocr_base_dir)

    def is_available(self) -> bool:
        """Return True when at least one managed engine is ready."""

        return self.rapidocr_manager.is_ready() or self.venv_manager.is_ready()

    def status_text(self) -> str:
        if self.rapidocr_manager.is_ready():
            return "The managed RapidOCR environment is ready."
        if self.venv_manager.is_ready():
            return "The managed PaddleOCR environment is ready."
        return "The managed OCR environment has not been installed yet."

    def open_model_manager(self, parent=None, settings=None) -> bool:
        """Open the Model Manager and configure the Script backend on success."""

        from .manager import ModelManagerDialog

        dialog = ModelManagerDialog(
            self.venv_manager,
            self.rapidocr_manager,
            parent,
            configure=self._configure_callback(settings),
        )
        dialog.exec()
        if settings is None:
            from PyQt6.QtCore import QSettings

            settings = QSettings()
        ready_launchers = set()
        if self.rapidocr_manager.is_ready():
            ready_launchers.add(str(self.rapidocr_manager.launcher))
        if self.venv_manager.is_ready():
            ready_launchers.add(str(self.venv_manager.launcher))
        current = str(settings.value("ocr/script_path", "") or "")
        if current not in ready_launchers:
            self.configure_script(settings)
        return self.is_available()

    def configure_script(self, settings=None) -> bool:
        """Point the core Script backend at the best ready launcher.

        RapidOCR is preferred; PaddleOCR is used when it is the only engine
        installed.
        """

        return self.configure_rapidocr(settings) or self.configure_paddle(settings)

    def configure_rapidocr(self, settings=None) -> bool:
        """Point the core Script backend at the managed RapidOCR launcher."""

        if not self.rapidocr_manager.is_ready():
            return False
        settings = self._settings(settings)
        try:
            self.rapidocr_manager.refresh_launcher()
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"Could not refresh the OCR launcher: {exc}") from exc
        self._point_script(settings, self.rapidocr_manager.launcher)
        return True

    def configure_paddle(self, settings=None) -> bool:
        """Point the core Script backend at the managed PaddleOCR launcher."""

        if not self.venv_manager.is_ready():
            return False
        settings = self._settings(settings)
        try:
            self.venv_manager.refresh_launcher()
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"Could not refresh the OCR launcher: {exc}") from exc
        self._point_script(settings, self.venv_manager.launcher)
        return True

    def _configure_callback(self, settings):
        def configure(engine: str) -> bool:
            if engine == "rapidocr":
                return self.configure_rapidocr(settings)
            return self.configure_paddle(settings)

        return configure

    @staticmethod
    def _settings(settings):
        if settings is None:
            from PyQt6.QtCore import QSettings

            settings = QSettings()
        return settings

    @staticmethod
    def _point_script(settings, launcher: Path) -> None:
        settings.setValue("ocr/backend", "script")
        settings.setValue("ocr/script_path", str(launcher))
        settings.setValue("ocr/structure_script_path", str(launcher))
        settings.sync()


#: Name used by ksnip-pyqt6-ocr 0.1.x; kept so old imports keep working.
PaddleOcrPlugin = OcrPlugin
