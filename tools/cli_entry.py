"""Entry point of the command-line exe (TrenchWise-cli.exe) built by PyInstaller."""
import multiprocessing
import sys

from trenchwise.cli import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
