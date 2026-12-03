"""TrenchWise Measure (desktop) launcher. Run with pythonw to avoid a console window."""
import multiprocessing
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from trenchwise.gui import main
    main()
