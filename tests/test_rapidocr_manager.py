"""The managed RapidOCR folder: pip --target, models and the launcher."""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

from ksnip_py_ocr.rapidocr_manager import (
    RAPIDOCR_PACKAGES,
    RapidOcrManager,
    model_entries,
)


def test_model_entries_are_pinned() -> None:
    entries = model_entries()
    names = [name for name, _url, _sha in entries]
    assert "PP-OCRv6_det_medium.onnx" in names
    assert "PP-OCRv6_rec_medium.onnx" in names
    assert "RapidTable_slanet_plus.onnx" in names
    for _name, url, sha in entries:
        assert url.startswith("https://")
        assert len(sha) == 64


def test_is_ready_needs_the_packages_runner_and_launcher(tmp_path) -> None:
    manager = RapidOcrManager(tmp_path)
    assert not manager.is_ready()
    (manager.deps_dir / "rapidocr").mkdir(parents=True)
    assert not manager.is_ready()
    (manager.deps_dir / "onnxruntime").mkdir(parents=True)
    manager.runner.touch()
    assert not manager.is_ready()
    manager.launcher.touch()
    assert manager.is_ready()


def test_install_runs_pip_with_target(tmp_path, monkeypatch) -> None:
    manager = RapidOcrManager(tmp_path)
    calls: list[list[str]] = []

    def fake_run(command, status, failure_message, env=None):
        calls.append(list(command))
        if len(calls) == 1:
            # The real pip would create the folder; the launcher needs the package.
            (manager.deps_dir / "rapidocr").mkdir(parents=True, exist_ok=True)
            (manager.deps_dir / "onnxruntime").mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(manager, "_run", fake_run)
    manager.install(progress=lambda value: None, status=lambda text: None)

    pip_command = calls[0]
    assert pip_command[1:3] == ["-m", "pip"]
    assert "install" in pip_command
    assert "--target" in pip_command
    assert str(manager.deps_dir) in pip_command
    for package in RAPIDOCR_PACKAGES:
        assert package in pip_command
    # The import check uses the dependency folder on PYTHONPATH.
    assert calls[1][1:3] == ["-c", "import rapidocr, rapid_table, onnxruntime; print('RapidOCR imports OK')"]
    assert manager.runner.is_file()
    assert manager.launcher.is_file()


def test_launcher_points_to_the_dependency_and_model_folders(tmp_path) -> None:
    manager = RapidOcrManager(tmp_path)
    (manager.deps_dir / "rapidocr").mkdir(parents=True)
    (manager.deps_dir / "onnxruntime").mkdir(parents=True)
    manager._write_runner()
    manager._write_launcher()
    content = manager.launcher.read_text(encoding="utf-8")
    assert str(manager.deps_dir) in content
    assert str(manager.models_dir) in content
    assert str(manager.runner) in content
    assert "ksnip_py" not in content
    if os.name != "nt":
        assert "PYTHONPATH" in content
        assert "KSNIP_OCR_MODELS" in content
        assert "exec " in content


def test_download_verifies_checksum(tmp_path) -> None:
    manager = RapidOcrManager(tmp_path)
    source = tmp_path / "model.onnx"
    payload = b"model bytes"
    source.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    manager.models_dir.mkdir(parents=True)
    target = manager.models_dir / "model.onnx"
    manager._download(source.as_uri(), target, digest, None)
    assert target.read_bytes() == payload


def test_download_rejects_a_wrong_checksum(tmp_path) -> None:
    manager = RapidOcrManager(tmp_path)
    source = tmp_path / "model.onnx"
    source.write_bytes(b"model bytes")
    manager.models_dir.mkdir(parents=True)
    target = manager.models_dir / "model.onnx"
    try:
        manager._download(source.as_uri(), target, "0" * 64, None, attempts=1)
    except Exception as error:  # RapidOcrError
        assert "checksum mismatch" in str(error)
    else:
        raise AssertionError("a wrong checksum must fail")
    assert not target.is_file()


def test_the_runner_reads_the_core_settings_file(tmp_path, monkeypatch) -> None:
    import ksnip_py_ocr.rapidocr_runner as runner

    config = tmp_path / "config"
    (config / "ksnip").mkdir(parents=True)
    (config / "ksnip" / "ksnip-pyqt6.conf").write_text(
        "[ocr]\nrapidocr_language=korean\nrapidocr_speed=accurate\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.delenv("KSNIP_OCR_FAMILY", raising=False)
    monkeypatch.delenv("KSNIP_OCR_SPEED", raising=False)
    settings = runner._read_settings()
    assert settings["rapidocr_language"] == "korean"
    assert settings["rapidocr_speed"] == "accurate"
    assert runner._option(settings, "KSNIP_OCR_FAMILY", "rapidocr_language", "latin") == "korean"
    monkeypatch.setenv("KSNIP_OCR_FAMILY", "japanese")
    assert runner._option(settings, "KSNIP_OCR_FAMILY", "rapidocr_language", "latin") == "japanese"
