# TrenchWise Measure

**Automatic trench-width measurement for SEM top-view images.**
Drop in a folder of images: TrenchWise reads the scale bar, finds every trench, measures its width along its whole length with sub-pixel edges, and matches the same trenches between a *before* and an *after* image to give the change in width.

[日本語の説明はこちら（README.ja.md）](README.ja.md)

![Pre/post example: the same three trenches matched between two images](docs/images/example_pair.png)

It was written to measure how FIB-milled trenches close under ion irradiation (irradiation-induced viscous flow), but it works for any straight, dark, elongated trench, slit or groove in a grey-scale SEM image.

## What it does

| | |
|---|---|
| **No pre-processing** | No rotating, cropping or clicking. Trenches at any angle are found automatically; several per image are fine. |
| **Scale bar from the image** | The scale bar is located and its label (e.g. `5.00µm`, `50.0µm`) is read by OCR. Tick-type markers (e.g. Hitachi TM4000Plus: a row of dots) are measured from tick centre to tick centre. Readings that disagree are flagged instead of being used silently. |
| **Sub-pixel edges** | Widths are measured perpendicular to the trench axis every 0.1 µm, so tilted trenches are not over-estimated. |
| **You decide what counts** | All candidates are listed. Candidates lying inside another trench (e.g. a slit in a side wall) start unselected; one click switches any candidate on or off. |
| **Before / after matching** | Files named `…unirr…` / `…irrd…` are paired automatically; trenches are matched by their layout (rotation, shift and small scale changes allowed). Ambiguous or missing matches are marked, never guessed silently. |
| **Desktop app and command line** | A Windows desktop app (Japanese / English) and a command-line tool with JSON output for scripts and AI assistants. |

## Install

### Windows app (no Python needed)

1. Download `TrenchWise-<version>-win64.zip` from the [Releases](../../releases) page and unzip it anywhere.
2. Run `TrenchWise.exe`. Tesseract OCR is bundled.

The app is not code-signed, so Windows SmartScreen may warn the first time (“More info” → “Run anyway”).

### From source (Python 3.10+)

```bash
git clone https://github.com/taichi-miya/TrenchWise-Measure.git
cd TrenchWise-Measure
python -m venv .venv
.venv\Scripts\activate
pip install -e .
```

Install [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) for automatic scale reading (or set the environment variable `TESSERACT_CMD` to `tesseract.exe`). Without it, you enter the scale-bar length by hand.

Start the desktop app with `trenchwise-gui` (or `pythonw TrenchWise.pyw`). `pwsh -File tools\make_shortcut.ps1` puts a shortcut with the trench icon on your desktop.

## Desktop app

1. **📂 Open folder** with your SEM images (png / jpg / tif). Analysis runs in parallel; a few seconds for ten images.
2. Check the overlay: green boxes are used trenches, red ones need a look, grey ones are unused candidates. Wheel = zoom, drag = pan, double-click = fit.
3. **Trench table** — click the *Use* column to choose the real trenches. *Reset to automatic* restores the default choice.
4. **Scale** — the detected bar is drawn as a yellow line. Type how many µm it is and press *Apply*. If no bar was found, press *✏ Draw the bar* and drag along it on the image.
5. **Pre/post table** — double-click *Post trench* to reassign a match; select a row to see both images side by side. *Pair two images manually* for files that are not named `unirr` / `irrd`.
6. **💾 Save results** writes CSV files, overlays, an overview page (`index.html`) and a PDF report.

Language: menu *Language / 言語*.

## Command line

```bash
trenchwise examples --json                 # JSON to stdout, no files written
trenchwise path/to/images --out results    # CSV, overlays, index.html, PDF
python -m trenchwise --help                # same without installing
```

| Option | Meaning |
|---|---|
| `--json` | Print results as JSON (scale, all candidates with selection, widths, pre/post d). |
| `--out DIR` | Write `sections.csv`, `summary.csv`, `pairs.csv`, `results.json`, `overlays/`, `pairs/`, `index.html`, `report.pdf`. |
| `--select NAME:1,3` | Use only these trenches in image `NAME` (repeatable). Default: all non-nested candidates. |
| `--all-candidates` | Use every candidate, including nested ones. |
| `--bar-um 50` | Length of the detected scale bar in µm (for every image where a bar was found). |
| `--um-per-px 0.05` | Fixed µm/px for every image. |
| `--method midlevel\|otsu` | Edge definition (see below). Default `midlevel`. |
| `--lang ja\|en` | Language of `index.html`. |

Files, folders and `.zip` archives can be mixed.

## How the width is defined

A trench in an SEM top view is a dark core bordered by bright rims (edge effect). For each cross-section perpendicular to the trench axis:

- **Half-level edge (`midlevel`, default)** — the edge is where the intensity first crosses the level halfway between the dark core and the bright rim on that side, searching outward from the centre (linear interpolation, sub-pixel). It does not depend on a threshold setting.
- **Otsu threshold (`otsu`)** — the edge is where the intensity crosses the Otsu threshold of the area around the trench (plus an optional offset). Kept for comparison with threshold-based workflows.

Both widths are always written to the CSV. Statistics drop 5 % of the valid cross-sections at each end of the trench (rounded trench ends) and report mean ± SD. Cross-sections with no edge, low contrast relative to the noise, or widths far from their neighbours are flagged and excluded.

**Before/after:** `d = (w₁ − w₂) / 2` is the advance of each side wall, with `w₁` the width before and `w₂` after.

## Output columns

`sections.csv` (one row per cross-section): `image_name, s_um, width_um, width_px, x_px, y_px, left_x_px, left_y_px, right_x_px, right_y_px, quality_flag, um_per_px, bar_px, groove_roi, scale_roi, width_um_midlevel, width_um_otsu, width_px_midlevel, width_px_otsu, angle_deg, edge_method, contrast, groove_id, scale_source`
(`quality_flag`: 0 ok, 1 no edge, 2 outlier, 3 low contrast)

`summary.csv` (one row per used trench) and `pairs.csv` (`w1_um, w2_um, d_um, d_over_w1, warning`).

## Limitations

- Designed for straight, elongated, darker-than-surroundings trenches in grey-scale SEM top views. Curved features, particles and colour images are not supported yet.
- OCR of the scale label can fail on unusual fonts; the app then asks you for the bar length.
- Profiles where only one side wall is visible (strongly tilted views) make the “dark region” ambiguous; such trenches usually end up flagged for review.

## Development

```bash
pip install -e .[dev]
pytest                                  # synthetic-image tests
set TRENCHWISE_SAMPLE_DIR=...           # optional: also run tests on your own sample images
python tools/make_examples.py           # regenerate examples/
pwsh -File tools/build_exe.ps1          # build the Windows app (PyInstaller, bundles Tesseract)
```

## Citing

If you use TrenchWise Measure in published work, please cite it (see `CITATION.cff`).

## License

MIT — see `LICENSE`. The Windows app bundles [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) (Apache-2.0); its licence is included in the release.
