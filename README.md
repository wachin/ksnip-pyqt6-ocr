# ksnip-pyqt6-ocr

Optional OCR plugin with managed **RapidOCR** and **PaddleOCR** engines for
[ksnip-pyqt6](https://github.com/wachin/ksnip).

This repository is an **upstream/GitHub add-on**, not part of the core Debian
package. It is intended to keep the core application self-contained while
still offering a convenient way to install OCR engines for users who want them.

> **Project status:** active development. The plugin entry point, API,
> managed-environment installer, standalone OCR runner, core-side discovery,
> storage inspector, translations, and upstream `.deb` packaging are
> implemented.

## Why this repository exists

The core `ksnip-pyqt6` package must remain usable on Debian without downloading
or installing Python code at runtime. Debian main requires its packages to be
self-contained, and the Debian Python Policy expects applications to use the
system Python and Debian-packaged modules.

PaddlePaddle and PaddleOCR are not currently packaged in Debian 13. Installing
them from PyPI inside the core application would bypass `apt`/`dpkg`, would not
be reproducible, and would not be acceptable for Debian main.

The plugin approach separates those concerns:

- **Core `ksnip-pyqt6`**: no `pip` calls, no managed virtual environment and no
  runtime package downloads. It provides a generic external OCR **Script**
  backend and plugin discovery.
- **Plugin `ksnip-pyqt6-ocr`**: optional. It provides the Model Manager, installs
  RapidOCR into a user folder with `pip install --target` (no virtual
  environment, the Debian system Python is not modified), can create a private
  PaddleOCR virtual environment, and configures the core's Script backend to
  use a launcher from either engine.

The architecture and the Debian policy rationale are documented in:

- [OCR plugin architecture](https://github.com/wachin/ksnip/blob/master/docs/OCR_PLUGIN_ARCHITECTURE.md)

Read that document before changing the plugin/core boundary.

## What the plugin does

- Expose the optional Model Manager UI in ksnip-pyqt6.
- Install **RapidOCR** (the fast engine, recommended) with
  `pip install --target` into:

  ```text
  ${XDG_DATA_HOME:-$HOME/.local/share}/ksnip-pyqt6/ocr-deps/
  ```

  No virtual environment is created and the Debian system Python (PEP 668) is
  not modified. The generated launcher puts that folder on `PYTHONPATH` and
  points `KSNIP_OCR_MODELS` at the user's model folder.
- Download the pinned RapidOCR models (PP-OCRv6 detectors and recognisers and
  the SLANet+ table model) into:

  ```text
  ${XDG_DATA_HOME:-$HOME/.local/share}/ksnip-pyqt6/ocr-models/
  ```

  Every file is verified with its SHA-256 and nothing is downloaded until the
  user presses **Download OCR models**.
- Optionally create a private PaddleOCR environment under:

  ```text
  ${XDG_DATA_HOME:-$HOME/.local/share}/ksnip-pyqt6/ocr-venv/
  ```

- Install PaddlePaddle, PaddleOCR, PaddleX, and the pinned supporting
  dependencies into that environment after an explicit user action.
- Create a launcher such as:

  ```text
  $HOME/.local/share/ksnip-pyqt6/ocr-venv/bin/ksnip-ocr
  ```

- Configure the core application with:

  ```text
  ocr/backend                 = script
  ocr/script_path             = <managed launcher>
  ocr/structure_script_path   = <managed launcher>
  ```

- Run PP-StructureV3 for the core table/Markdown and HTML actions. The core
  passes `KSNIP_OCR_MODE=markdown` or `html`, plus the selected language and
  formula flag, to the same managed launcher.

- Keep Paddle models in Paddle's normal cache:

  ```text
  ~/.paddlex/official_models/
  ```

  The launcher does not need a model path; PaddleOCR reads that cache
  automatically.

## What the plugin will not do

- It will not bundle PaddlePaddle or PaddleOCR wheels.
- It will not make the core package depend on Paddle.
- It will not run during core startup or import Paddle at startup.
- It will not be submitted as part of the Debian main package.
- It will not install anything without an explicit user action.

## Package and entry-point names

```text
GitHub repository:   ksnip-pyqt6-ocr
Python distribution: ksnip-pyqt6-ocr
Python import:       ksnip_py_ocr
Entry-point group:   ksnip_py.ocr
Plugin class:        ksnip_py_ocr.plugin:OcrPlugin
```

The core discovers the plugin through Python package metadata:

```toml
[project.entry-points."ksnip_py.ocr"]
ocr = "ksnip_py_ocr.plugin:OcrPlugin"
```

If the plugin is not installed, the core starts normally and keeps the generic
Script backend available.

## Repository layout

```text
ksnip-pyqt6-ocr/
  LICENSE
  README.md
  pyproject.toml
  ksnip_py_ocr/
    __init__.py
    plugin.py
    manager.py
    venv_manager.py
    runner.py
    rapidocr_manager.py
    rapidocr_runner.py
  tests/
```

Current responsibilities:

- `plugin.py`: entry-point class and the stable plugin API.
- `manager.py`: Model Manager dialog and user-facing installation flow.
- `rapidocr_manager.py`: `pip install --target` folder, model downloader and
  launcher for RapidOCR (no virtual environment).
- `rapidocr_runner.py`: standalone RapidOCR runner executed by that launcher.
- `venv_manager.py`: create, verify, and remove the managed PaddleOCR
  environment.
- `runner.py`: small PaddleOCR entry point executed inside the managed
  environment.

## Plugin API

The initial API version is `1`:

```python
class OcrPlugin:
    api_version = 1
    plugin_id = "ocr"
    plugin_name = "OCR"

    def is_available(self) -> bool:
        ...

    def open_model_manager(self, parent, settings) -> bool:
        ...

    def configure_script(self, settings) -> bool:
        # Prefers RapidOCR when it is ready, otherwise PaddleOCR.
        ...

    def configure_rapidocr(self, settings) -> bool:
        ...

    def configure_paddle(self, settings) -> bool:
        ...
```

The core must be able to:

- discover the plugin;
- catch plugin import failures without crashing;
- hide or disable the Model Manager when the plugin is absent;
- continue using the Script backend independently of the plugin.

## Storage locations shown in the Model Manager

The Model Manager shows each directory that the OCR stack creates or reuses,
its current size, an **Open** button, and a description of what it contains.
The button uses the system file manager through Qt's `QDesktopServices`.

| Location | Purpose | Safe to delete? |
| --- | --- | --- |
| `${XDG_DATA_HOME:-$HOME/.local/share}/ksnip-pyqt6/ocr-deps` | RapidOCR, rapid-table and ONNX Runtime installed with `pip install --target`. The Debian system Python is not modified. | Use the Model Manager's **Remove RapidOCR** button. |
| `${XDG_DATA_HOME:-$HOME/.local/share}/ksnip-pyqt6/ocr-models` | Pinned RapidOCR models (PP-OCRv6 detectors/recognisers and the SLANet+ table model), downloaded with SHA-256 verification. | Models are data. Deleting them only causes a later download. |
| `${XDG_DATA_HOME:-$HOME/.local/share}/ksnip-pyqt6/ocr-venv` | Private Python environment with pip, PaddlePaddle, PaddleOCR, PaddleX, and the OCR launcher. | Use the Model Manager's **Remove environment** button. |
| `~/.paddlex/official_models` | Downloaded PaddleX model weights for text detection, recognition, and optional layout, table, and formula analysis. | Models are data. Deleting them only causes a later re-download. |
| `~/.paddleocr` | Legacy cache used by older PaddleOCR releases and some old pipelines. Current PaddleOCR 3.x/PaddleX uses `~/.paddlex/official_models`, so this folder is optional and normally absent. | It may be absent; remove it only when PaddleOCR is not running. |
| `${XDG_CACHE_HOME:-$HOME/.cache}/pip` | Downloaded Python wheels and source archives used by pip. | Safe to clear; it is not needed at runtime. |
| `.../ocr-venv/lib/pythonX.Y/site-packages` | Installed Python packages and their metadata inside the managed environment. | Do not delete individual files; use the Model Manager to remove the environment. |

Sizes are calculated in a background thread so opening the dialog does not
block the UI. A missing directory is shown as **Not present**.

### What the model weights are used for

The Model Manager describes the role of the current PaddleX cache:

- **Plain text OCR** uses PP-OCRv5/PP-OCRv6 detection and recognition weights.
- **Tables + Markdown/HTML** use PP-StructureV3. Its layout stage uses
  `PP-DocLayout_plus-L` and `PP-DocBlockLayout`; table classification uses
  `PP-LCNet_x1_0_table_cls`; table structure uses `SLANeXt_wired` and
  `SLANet_plus`; table-cell detection uses `RT-DETR-L_wired_table_cell_det`
  and `RT-DETR-L_wireless_table_cell_det`; text inside the layout uses
  `PP-OCRv5_mobile_det`/`PP-OCRv5_mobile_rec`. Markdown and HTML are two
  renderings of the same layout result.
- **Formula recognition** uses `PP-FormulaNet_plus-L`. It is downloaded only
  when the "Recognize mathematical formulas (LaTeX)" option is enabled.

Model names can change between PaddleOCR releases. Other weights may remain in
the cache from earlier versions; deleting a model only forces a later
re-download.

## Requirements

The plugin is intended for the same Python environment as
`ksnip-pyqt6` (for entry-point discovery) and for a separate managed
environment (for Paddle itself).

Host requirements:

- Python 3.11 or newer;
- PyQt6;
- `python3-venv` and `python3-pip` on Linux;
- network access during the explicit Paddle installation;
- enough disk space for the RapidOCR packages and models, and for
  PaddlePaddle, PaddleOCR, PaddleX and the Paddle models if you choose that
  engine;
- a compatible CPU/runtime for the wheels.

The pinned Paddle versions live in `ksnip_py_ocr/venv_manager.py`
(`PADDLE_PACKAGES`). Keep them compatible with the tested
PaddleOCR/PaddlePaddle versions used by the core project's OCR documentation.

## Development installation

The source workflow is:

```bash
git clone https://github.com/wachin/ksnip-pyqt6-ocr.git
cd ksnip-pyqt6-ocr
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip setuptools wheel
.venv/bin/python -m pip install -e .
```

Run the plugin tests with:

```bash
.venv/bin/python -m unittest discover -s tests -v
```

For entry-point discovery, the plugin must be installed in the same Python
environment as the core application, or in a separately packaged Python
environment visible to it.

## Translations

The plugin owns its Qt translation catalogs under
`ksnip_py_ocr/translations/`. They are separate from the core `ksnip_py`
catalogs.

The Model Manager is translated into all 41 locales supported by ksnip_py:
Arabic, Bulgarian, Bengali (Bangladesh), Catalan, Central Kurdish, Czech,
Danish, German, Greek, Spanish, Estonian, Basque, Persian, Finnish, French
(Canada), French, Galician, Hebrew, Croatian, Hungarian, Indonesian, Italian,
Japanese, Georgian, Korean, Dutch, Norwegian, Polish, Portuguese (Brazil),
Portuguese, Romanian, Russian, Sinhala, Slovenian, Albanian, Swedish, Tamil,
Turkish, Ukrainian, Simplified Chinese, and Traditional Chinese.

See [ksnip_py_ocr/translations/README.md](ksnip_py_ocr/translations/README.md)
for the catalog workflow.

### Reviewing `.ts` files with Qt Linguist

Install the Qt translation tools:

```bash
sudo apt install linguist-qt6 qt6-l10n-tools pyqt6-dev-tools
```

The packages provide:

- `linguist6`: Qt Linguist, the graphical `.ts` editor;
- `lrelease`: compiles `.ts` files into `.qm`;
- `pylupdate6`: extracts translatable strings from the Python sources.

Open a catalog for review:

```bash
linguist6 ksnip_py_ocr/translations/ksnip_py_ocr_es.ts
```

Review the source and translated columns, complete any unfinished entries, and
check that placeholders such as `%1` are preserved. Do not translate product
names or model identifiers such as `PaddleOCR`, `PaddlePaddle`, `PaddleX`,
`PP-OCRv5`, `PP-OCRv6`, `PP-StructureV3`, or `PP-FormulaNet_plus-L`.

After editing a `.ts`, compile it:

```bash
lrelease ksnip_py_ocr/translations/ksnip_py_ocr_es.ts \
  -qm ksnip_py_ocr/translations/ksnip_py_ocr_es.qm
```

To refresh the source strings from the current Python code:

```bash
pylupdate6 ksnip_py_ocr/*.py \
  -ts ksnip_py_ocr/translations/ksnip_py_ocr_es.ts
```

Then review the new or changed messages and compile the catalog again.

## Building the optional Debian package

The repository includes packaging for a standalone upstream `.deb`. It is
intended for GitHub Releases and installs the plugin into the system Python so
the core can discover its entry point:

```bash
cd ksnip-pyqt6-ocr
dpkg-buildpackage -b -us -uc
```

The resulting package is created next to the repository:

```text
../ksnip-pyqt6-ocr_0.1.2-1_all.deb
```

Install the matching core package first, then the plugin:

```bash
sudo apt install ../ksnip-pyqt6_0.2.2-4_all.deb
sudo apt install ../ksnip-pyqt6-ocr_0.1.2-1_all.deb
```

The plugin package declares `python3-pip`, `python3-venv`, PyQt6, and the core
application as dependencies. It still creates the Paddle environment at
runtime. It is not part of the Debian main archive.

The optional upstream `.deb` will be built separately from the core Debian
package and will depend on the matching `ksnip-pyqt6` version.

## Debian packaging

The core Debian package is the one intended for
[mentors.debian.net](https://mentors.debian.net/) and Debian main.

This plugin must not be added to the core Debian source package. In particular:

- do not add a Git submodule to the core source tree;
- do not make the Debian build fetch the plugin;
- do not make the Debian package create a virtual environment or run `pip`;
- do not make a Debian package depend on PyPI-installed Paddle code.

A Debian package that creates a venv and installs code from PyPI is not
acceptable, even in `contrib`. The core package should use only Debian
dependencies and the external Script backend.

The plugin can be distributed through GitHub Releases. A separate optional
package can be produced there, but it is not part of the Debian main upload.

## Relationship with the core

The core owns:

- plugin discovery;
- the generic Script backend;
- OCR settings (`ocr/backend`, `ocr/script_path`,
  `ocr/structure_script_path`);
- the OCR action that honors the configured backend.

The plugin owns:

- Model Manager;
- managed environment creation;
- Paddle installation;
- launcher creation;
- Paddle-specific diagnostics.

The core must never import `paddle`, `paddleocr`, or `paddlex` just because the
plugin is installed. Imports belong inside the plugin's installer or runner.

## Development roadmap

- [ ] Define the stable plugin API and discovery module in the core.
- [x] Add the entry-point skeleton in this repository.
- [x] Add the managed-environment installer and standalone OCR runner.
- [ ] Move the Model Manager and Paddle-specific code out of the core.
- [ ] Keep only the Script backend in the core.
- [ ] Implement managed environment creation and verification.
- [ ] Implement the PaddleOCR launcher and runner.
- [ ] Configure the core Script settings only after a successful installation.
- [ ] Add failure-isolation tests for a missing/broken plugin.
- [ ] Build the optional upstream `.deb`.
- [ ] Publish the first GitHub release.

## Testing expectations

The implementation must be tested in these states:

1. Core without the plugin: starts normally, no Paddle imports, Script backend
   available.
2. Plugin installed but Paddle environment absent: Model Manager opens and
   offers installation without breaking the core.
3. Managed environment installed: OCR runs through the launcher and returns
   text to the core.
4. Broken plugin: core starts and logs the plugin failure.
5. Plugin removed: core still starts and preserves any existing Script
   configuration.

## License

The plugin is licensed under the GNU General Public License, version 3 only
(`GPL-3.0-only`), matching the core project. See [LICENSE](LICENSE).

## Related links

- Core project: <https://github.com/wachin/ksnip>
- Core OCR architecture:
  <https://github.com/wachin/ksnip/blob/master/docs/OCR_PLUGIN_ARCHITECTURE.md>
- Debian Policy, main archive:
  <https://www.debian.org/doc/debian-policy/ch-archive.html#the-main-archive-area>
- Debian Python Policy:
  <https://www.debian.org/doc/packaging-manuals/python-policy/>
- PEP 668:
  <https://peps.python.org/pep-0668/>
