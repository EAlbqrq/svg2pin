# svg2pin

Turns an SVG into a 3D pin model (3MF or STL) with a floor, raised relief, and a round recess on the back for gluing the pin back.

## Download
Get `svg2pin.exe` from the [latest release](https://github.com/EAlbqrq/svg2pin/releases/latest) and run it; no install needed.
Requires WebView2 (included in Windows 11 and most Windows 10 installs). The app starts in Portuguese; switch to English in **Options** (gear button).

## Usage
1. **Open file**, or drag the `.svg` onto the left area.
2. Pick the **Floor / Relief / Ignore** tool and click (or click and drag) shapes in the **2D** view.
3. Adjust the heights, size and pin-back recess. Drag the red circle in 2D to move the recess; **Center** puts it back in the middle.
4. Check the result in the **3D** view (drag: orbit · right button: pan · wheel: zoom). The recess shows in red underneath the piece.
5. **Export as…** → 3MF (recommended, stores units in mm) or STL.

In the 2D view: mouse wheel = zoom; drag an empty area or use the right button = pan. The bar between the two panes can be dragged.

**Presets** store measurements (saved in `%APPDATA%\SVG para Pin\presets.json`).

**Options** (gear button): language (Português / English) and keyboard shortcuts, saved in `%APPDATA%\SVG para Pin\settings.json`.
Default shortcuts: `1` Floor · `2` Relief · `3` Ignore · `V` 2D/3D · `F` fit view · `C` center recess · `Ctrl+O` open · `Ctrl+S` export 3MF · `Ctrl+Shift+S` export STL.

Ignored shapes are drawn dashed and can be re-enabled by clicking inside them with the Floor or Relief tool.

## How the model is built
- The pin outline is the union of all non-ignored shapes.
- SVG drawing order matters: a "Floor" shape drawn on top of a "Relief" shape lowers that area.
- Text must be converted to paths (Inkscape: Path → Object to Path). Bitmap images are ignored.
- Strokes become filled areas with the stroke's width.
- Vectorization specks: tiny shapes open as Ignore, and loose pieces thinner than 0.3 mm are removed from the model (and don't count toward its size). A warning shows how many.

## Development
```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py --debug            # run without building (--debug opens DevTools)
.\.venv\Scripts\python.exe tests\test_core.py         # geometry
.\.venv\Scripts\python.exe tests\test_api.py          # Python bridge (3MF, presets, settings, language, specks)
.\.venv\Scripts\python.exe tests\test_ui.py <folder>  # opens the real window, simulates use, saves screenshots
.\.venv\Scripts\pyinstaller.exe --noconfirm --onefile --windowed --name svg2pin --add-data "ui;ui" --exclude-module trimesh --exclude-module matplotlib --exclude-module tkinter main.py
```
- `pin_core.py` — SVG reading and 3D generation (svgelements + shapely + manifold3d), STL/3MF export.
- `main.py` — window (pywebview), the `Api` class called from JavaScript, and settings.
- `i18n.py` / `ui/i18n.js` — PT/EN strings (Python side / interface).
- `ui/` — interface (HTML/CSS/JS). `ui/vendor/` — Three.js 0.170 (MIT license, in `three-LICENSE.txt`).
