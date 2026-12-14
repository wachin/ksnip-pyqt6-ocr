"""Standalone RapidOCR runner used inside the managed dependency folder.

The plugin copies this file next to the launcher it writes.  The launcher puts
the ``pip install --target`` folder on ``PYTHONPATH`` and points
``KSNIP_OCR_MODELS`` at the user's model folder, so this runner can import the
core's :mod:`ksnip_py.ocr_rapidocr` integration with the system Python that
owns the Debian package; no virtual environment or ``pip install`` into the
system interpreter is involved.

The core's Script backend calls the launcher with the image path and sets
``KSNIP_OCR_MODE`` (``markdown`` or ``html`` for the table backend),
``KSNIP_OCR_LANG`` and ``KSNIP_OCR_FORMULAS``.  The RapidOCR language family
and speed profile come from the ksnip-pyqt6 settings file, with
``KSNIP_OCR_FAMILY`` and ``KSNIP_OCR_SPEED`` as overrides.
"""

from __future__ import annotations

import configparser
import os
import sys
from pathlib import Path


def _settings_file() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base else Path.home() / ".config"
    return root / "ksnip" / "ksnip-pyqt6.conf"


def _read_settings() -> dict[str, str]:
    path = _settings_file()
    if not path.is_file():
        return {}
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read(path, encoding="utf-8")
    except (OSError, configparser.Error):
        return {}
    if not parser.has_section("ocr"):
        return {}
    return {key: value.strip().strip('"') for key, value in parser["ocr"].items()}


def _option(settings: dict[str, str], environment: str, key: str, default: str) -> str:
    value = os.environ.get(environment, "").strip()
    if value:
        return value
    return settings.get(key, default) or default


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if not arguments:
        print("usage: rapidocr_runner.py IMAGE", file=sys.stderr)
        return 2
    image_path = arguments[0]
    mode = os.environ.get("KSNIP_OCR_MODE", "").strip().lower()
    settings = _read_settings()
    family = _option(settings, "KSNIP_OCR_FAMILY", "rapidocr_language", "latin")
    speed = _option(settings, "KSNIP_OCR_SPEED", "rapidocr_speed", "balanced")

    try:
        from ksnip_py import ocr_rapidocr

        if mode in ("markdown", "html"):
            text = ocr_rapidocr.recognize_table(
                image_path, family=family, output=mode, profile=speed
            )
        else:
            text = ocr_rapidocr.recognize(image_path, family=family, profile=speed)
    except Exception as exc:  # noqa: BLE001 - reported to the core on stderr
        print(f"RapidOCR failed: {exc}", file=sys.stderr)
        return 1

    text = (text or "").strip()
    if not text:
        print("RapidOCR finished but returned no recognized text.", file=sys.stderr)
        return 1
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
