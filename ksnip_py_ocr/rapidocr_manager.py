"""Manage the RapidOCR engine without a virtual environment or system pip.

Modern Debian marks its system Python as externally managed (PEP 668), so
``pip install`` into it is refused.  ``pip install --target DIR`` is the
supported way out: pip writes the wheels into a plain directory the user owns
and never touches the interpreter.  The launcher then puts that directory on
``PYTHONPATH`` for the runner, so the Debian-installed application can use the
engine through the core Script backend.

Nothing here runs on its own: the Model Manager calls :meth:`install` and
:meth:`download_models` only after an explicit user action.
"""

from __future__ import annotations

import hashlib
import os
import shlex
import shutil
import subprocess
import sys
import time
import urllib.request
from collections import deque
from collections.abc import Callable, Iterable
from pathlib import Path

ProgressCallback = Callable[[int], None]
StatusCallback = Callable[[str], None]

#: Keep in step with the versions the core's RapidOCR integration was tested with.
RAPIDOCR_PACKAGES = (
    "rapidocr==3.10.0",
    "rapid-table==3.0.2",
    "onnxruntime==1.32.0",
)
RAPIDOCR_VERSION = "3.10.0"


class RapidOcrError(RuntimeError):
    """Raised when the managed RapidOCR installation cannot be prepared."""


def _core():
    """Return the core's ``ocr_rapidocr`` module (the models and pinning live there)."""

    from ksnip_py import ocr_rapidocr

    return ocr_rapidocr


def model_entries() -> list[tuple[str, str, str]]:
    """Return ``(file name, URL, SHA-256)`` for every RapidOCR model file."""

    core = _core()
    entries: dict[str, tuple[str, str, str]] = {
        core.DETECTOR[0]: core.DETECTOR,
        core.TABLE_MODEL[0]: core.TABLE_MODEL,
    }
    for name, url, sha in core.MODELS.values():
        entries[name] = (name, url, sha)
    return [entries[key] for key in sorted(entries)]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class RapidOcrManager:
    """Own the ``pip --target`` dependency folder, the runner and its launcher."""

    def __init__(self, base_dir: str | Path | None = None) -> None:
        if base_dir is None:
            data_home = os.environ.get("XDG_DATA_HOME")
            base = Path(data_home) if data_home else Path.home() / ".local" / "share"
            base_dir = base / "ksnip-pyqt6"
        self.base_dir = Path(base_dir).expanduser()
        self.deps_dir = self.base_dir / "ocr-deps"
        self.models_dir = self.base_dir / "ocr-models"
        self.runner = self.base_dir / "ksnip_rapidocr_runner.py"
        if os.name == "nt":
            self.launcher = self.base_dir / "ksnip-ocr-rapid.cmd"
        else:
            self.launcher = self.base_dir / "ksnip-ocr-rapid"

    # ── state ────────────────────────────────────────────────────────
    def is_ready(self) -> bool:
        """Return True when the RapidOCR packages, runner and launcher exist."""

        return (
            (self.deps_dir / "rapidocr").is_dir()
            and (self.deps_dir / "onnxruntime").is_dir()
            and self.runner.is_file()
            and self.launcher.is_file()
        )

    def models_ready(self) -> bool:
        """Return True when every pinned model file is present and valid."""

        for name, _url, sha in model_entries():
            path = self.models_dir / name
            if not path.is_file() or _sha256(path) != sha:
                return False
        return True

    def missing_models(self) -> list[str]:
        """Return the model files that are still missing (or fail their checksum)."""

        missing: list[str] = []
        for name, _url, sha in model_entries():
            path = self.models_dir / name
            if not path.is_file() or _sha256(path) != sha:
                missing.append(name)
        return missing

    # ── actions (user-initiated) ─────────────────────────────────────
    def install(
        self,
        progress: ProgressCallback | None = None,
        status: StatusCallback | None = None,
    ) -> None:
        """Install RapidOCR with ``pip install --target`` and write the launcher.

        Requires network access and must be called only from an explicit user
        action.  The system Python is not modified.
        """

        self.base_dir.mkdir(parents=True, exist_ok=True)
        self._set_status(
            status,
            "Installing RapidOCR with pip --target (the system Python is not modified)...",
        )
        self._set_progress(progress, 10)
        self._run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--no-input",
                "--upgrade",
                "--target",
                str(self.deps_dir),
                *RAPIDOCR_PACKAGES,
            ],
            status,
            "Could not install RapidOCR with pip --target. "
            "Check the network connection and the Python version.",
        )

        self._set_status(status, "Verifying the RapidOCR imports...")
        self._set_progress(progress, 80)
        environment = os.environ.copy()
        self._prepend(environment, "PYTHONPATH", str(self.deps_dir))
        self._run(
            [
                sys.executable,
                "-c",
                "import rapidocr, rapid_table, onnxruntime; print('RapidOCR imports OK')",
            ],
            status,
            "RapidOCR was installed but cannot be imported from its folder.",
            env=environment,
        )

        self._set_status(status, "Writing the RapidOCR launcher...")
        self._set_progress(progress, 92)
        self._write_runner()
        self._write_launcher()
        self._set_progress(progress, 100)
        self._set_status(status, "RapidOCR environment ready.")

    def download_models(
        self,
        progress: ProgressCallback | None = None,
        status: StatusCallback | None = None,
    ) -> None:
        """Download and verify every pinned model file into the user folder."""

        self.models_dir.mkdir(parents=True, exist_ok=True)
        entries = model_entries()
        total = len(entries)
        for index, (name, url, sha) in enumerate(entries):
            target = self.models_dir / name
            self._set_status(status, f"Downloading {name} ({index + 1}/{total})...")
            if target.is_file() and _sha256(target) == sha:
                self._set_status(status, f"{name} is already present and verified.")
            else:
                self._download(url, target, sha, status)
                self._set_status(status, f"{name} downloaded and verified.")
            self._set_progress(progress, round((index + 1) * 100 / total))
        self._set_status(status, "RapidOCR models ready.")

    def remove(self) -> None:
        """Delete the installed packages and launcher; the models are kept."""

        for path in (self.deps_dir, self.runner, self.launcher):
            if path.is_dir():
                shutil.rmtree(path)
            elif path.exists():
                path.unlink()

    # ── files ────────────────────────────────────────────────────────
    def _write_runner(self) -> None:
        runner_source = Path(__file__).with_name("rapidocr_runner.py")
        if not runner_source.is_file():
            raise RapidOcrError(f"Packaged RapidOCR runner is missing: {runner_source}")
        shutil.copyfile(runner_source, self.runner)

    def _write_launcher(self) -> None:
        if os.name == "nt":
            launcher = (
                "@echo off\n"
                f'set "PYTHONPATH={self.deps_dir};%PYTHONPATH%"\n'
                f'set "KSNIP_OCR_MODELS={self.models_dir}"\n'
                f'"{sys.executable}" "{self.runner}" %*\n'
            )
        else:
            launcher = (
                "#!/bin/sh\n"
                f"export PYTHONPATH={shlex.quote(str(self.deps_dir))}"
                '${PYTHONPATH:+:$PYTHONPATH}\n'
                f"export KSNIP_OCR_MODELS={shlex.quote(str(self.models_dir))}\n"
                f"exec {shlex.quote(sys.executable)} {shlex.quote(str(self.runner))} \"$@\"\n"
            )
        self.launcher.write_text(launcher, encoding="utf-8")
        if os.name != "nt":
            self.launcher.chmod(0o755)

    def refresh_launcher(self) -> None:
        """Rewrite the runner and launcher without reinstalling the packages."""

        if not (self.deps_dir / "rapidocr").is_dir():
            raise RapidOcrError("The RapidOCR packages have not been installed yet.")
        self._write_runner()
        self._write_launcher()

    # ── helpers ──────────────────────────────────────────────────────
    def _download(
        self,
        url: str,
        target: Path,
        expected_sha: str,
        status: StatusCallback | None,
        attempts: int = 3,
    ) -> None:
        partial = target.with_suffix(target.suffix + ".part")
        last_error: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                request = urllib.request.Request(
                    url, headers={"User-Agent": f"ksnip-pyqt6/{RAPIDOCR_VERSION}"}
                )
                with urllib.request.urlopen(request, timeout=120) as response, partial.open(
                    "wb"
                ) as handle:
                    shutil.copyfileobj(response, handle, length=1024 * 1024)
                actual = _sha256(partial)
                if actual != expected_sha:
                    raise RapidOcrError(
                        f"checksum mismatch for {target.name}: {actual} != {expected_sha}"
                    )
                partial.replace(target)
                return
            except Exception as exc:  # noqa: BLE001 - retried below
                last_error = exc
                partial.unlink(missing_ok=True)
                if attempt < attempts:
                    time.sleep(3 * attempt)
        self._set_status(status, f"Could not download {target.name}: {last_error}")
        raise RapidOcrError(f"Could not download {url}: {last_error}")

    @staticmethod
    def _prepend(environment: dict[str, str], name: str, value: str) -> None:
        current = environment.get(name, "")
        environment[name] = f"{value}{os.pathsep}{current}" if current else value

    def _run(
        self,
        command: list[str],
        status: StatusCallback | None,
        failure_message: str,
        env: dict[str, str] | None = None,
    ) -> None:
        self._set_status(status, "$ " + " ".join(command))
        try:
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
            )
        except OSError as exc:
            raise RapidOcrError(f"{failure_message}\n{exc}") from exc

        tail: deque[str] = deque(maxlen=20)
        if process.stdout is not None:
            for line in process.stdout:
                line = line.rstrip()
                if line:
                    tail.append(line)
                    self._set_status(status, line)
        return_code = process.wait()
        if return_code != 0:
            details = "\n".join(tail)
            raise RapidOcrError(f"{failure_message}\n{details}".strip())

    @staticmethod
    def _set_progress(callback: ProgressCallback | None, value: int) -> None:
        if callback is not None:
            callback(value)

    @staticmethod
    def _set_status(callback: StatusCallback | None, value: str) -> None:
        if callback is not None:
            callback(value)


def model_urls() -> Iterable[tuple[str, str, str]]:
    """Compatibility wrapper so other modules can list the pinned models."""

    return iter(model_entries())
