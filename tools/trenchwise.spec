# PyInstaller spec: one folder "TrenchWise" with the desktop app (TrenchWise.exe) and the
# command-line tool (TrenchWise-cli.exe). Build with tools/build_exe.ps1.
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent
ICON = str(ROOT / "trenchwise" / "assets" / "icon.ico")
datas = [(str(ROOT / "trenchwise" / "assets"), "trenchwise/assets")]
hidden = collect_submodules("skimage.filters") + collect_submodules("scipy.ndimage")
excludes = ["matplotlib", "IPython", "pytest", "PyQt5", "PySide6", "streamlit", "plotly", "notebook"]

gui_a = Analysis([str(ROOT / "TrenchWise.pyw")], pathex=[str(ROOT)], datas=datas, hiddenimports=hidden,
                 excludes=excludes)
cli_a = Analysis([str(ROOT / "tools" / "cli_entry.py")], pathex=[str(ROOT)], datas=datas, hiddenimports=hidden,
                 excludes=excludes)

gui_pyz = PYZ(gui_a.pure)
cli_pyz = PYZ(cli_a.pure)

gui_exe = EXE(gui_pyz, gui_a.scripts, [], exclude_binaries=True, name="TrenchWise", icon=ICON,
              console=False, upx=False)
cli_exe = EXE(cli_pyz, cli_a.scripts, [], exclude_binaries=True, name="TrenchWise-cli", icon=ICON,
              console=True, upx=False)

coll = COLLECT(gui_exe, gui_a.binaries, gui_a.datas, cli_exe, cli_a.binaries, cli_a.datas,
               upx=False, name="TrenchWise")
