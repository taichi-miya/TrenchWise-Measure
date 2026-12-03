"""python -m trenchwise → command-line interface"""
import multiprocessing
import sys

from trenchwise.cli import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
