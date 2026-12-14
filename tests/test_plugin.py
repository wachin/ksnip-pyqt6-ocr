from pathlib import Path
import os
import tempfile
import unittest

from ksnip_py_ocr.plugin import OcrPlugin, PaddleOcrPlugin
from ksnip_py_ocr.manager import _format_size
from ksnip_py_ocr.rapidocr_manager import RapidOcrManager
from ksnip_py_ocr.venv_manager import VenvManager


class _Settings:
    def __init__(self) -> None:
        self.values = {}
        self.synced = False

    def setValue(self, key, value) -> None:
        self.values[key] = value

    def sync(self) -> None:
        self.synced = True


def _make_paddle_environment(root: Path) -> VenvManager:
    manager = VenvManager(root / "ocr-venv")
    manager.python.parent.mkdir(parents=True)
    manager.python.touch()
    runner_source = Path(__file__).parents[1] / "ksnip_py_ocr" / "runner.py"
    manager.runner.write_text(
        runner_source.read_text(encoding="utf-8"), encoding="utf-8"
    )
    manager.launcher.touch()
    return manager


def _make_rapidocr_environment(root: Path) -> RapidOcrManager:
    manager = RapidOcrManager(root)
    (manager.deps_dir / "rapidocr").mkdir(parents=True)
    (manager.deps_dir / "onnxruntime").mkdir(parents=True)
    manager.runner.parent.mkdir(parents=True, exist_ok=True)
    manager.runner.touch()
    manager.launcher.touch()
    return manager


class PluginApiTest(unittest.TestCase):
    def test_api_identity(self) -> None:
        plugin = OcrPlugin()
        self.assertEqual(plugin.api_version, 1)
        self.assertEqual(plugin.plugin_id, "ocr")
        self.assertEqual(plugin.plugin_name, "OCR")
        # The 0.1.x class name keeps working.
        self.assertIs(PaddleOcrPlugin, OcrPlugin)

    def test_missing_environment_is_not_available(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plugin = OcrPlugin(root / "ocr-venv", root / "rapid")
            self.assertFalse(plugin.is_available())
            self.assertIn("not been installed", plugin.status_text())

    def test_configure_script_sets_text_and_structure_launchers(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paddle = _make_paddle_environment(root)
            plugin = OcrPlugin(paddle.venv_dir, root / "rapid")
            settings = _Settings()
            self.assertTrue(plugin.configure_script(settings))
            self.assertEqual(settings.values["ocr/backend"], "script")
            self.assertEqual(
                settings.values["ocr/script_path"], str(paddle.launcher)
            )
            self.assertEqual(
                settings.values["ocr/structure_script_path"],
                str(paddle.launcher),
            )
            self.assertTrue(settings.synced)
            self.assertTrue(paddle.launcher.exists())

    def test_configure_script_prefers_rapidocr(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _make_paddle_environment(root)
            rapid = _make_rapidocr_environment(root / "rapid")
            plugin = OcrPlugin(root / "ocr-venv", root / "rapid")
            settings = _Settings()
            self.assertTrue(plugin.configure_script(settings))
            self.assertEqual(settings.values["ocr/backend"], "script")
            self.assertEqual(settings.values["ocr/script_path"], str(rapid.launcher))
            self.assertEqual(
                settings.values["ocr/structure_script_path"], str(rapid.launcher)
            )

    def test_configure_rapidocr_alone(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rapid = _make_rapidocr_environment(root / "rapid")
            plugin = OcrPlugin(root / "ocr-venv", root / "rapid")
            settings = _Settings()
            self.assertTrue(plugin.configure_rapidocr(settings))
            self.assertEqual(settings.values["ocr/script_path"], str(rapid.launcher))

    def test_size_formatting(self) -> None:
        self.assertEqual(_format_size(None), "Not present")
        self.assertEqual(_format_size(0), "0 B")
        self.assertEqual(_format_size(1024), "1.0 KiB")
        self.assertEqual(_format_size(1024 * 1024), "1.0 MiB")

    def test_venv_manager_uses_the_requested_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            manager = VenvManager(Path(directory) / "ocr-venv")
            self.assertEqual(manager.venv_dir, Path(directory) / "ocr-venv")
            self.assertFalse(manager.is_ready())

    def test_rapidocr_manager_uses_the_requested_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            manager = RapidOcrManager(Path(directory) / "rapid")
            self.assertEqual(manager.base_dir, Path(directory) / "rapid")
            self.assertFalse(manager.is_ready())
            self.assertEqual(manager.deps_dir.name, "ocr-deps")
            self.assertEqual(manager.models_dir.name, "ocr-models")


if __name__ == "__main__":
    unittest.main()
